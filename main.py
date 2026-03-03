from datetime import datetime
from decimal import Decimal
import re
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from extract_gpay import parse_transactions_from_file, verify
from db.session import get_db
from models.transaction import Transaction as TransactionEntity
from schemas import (
    ErrorResponseModel,
    ExtractResponseModel,
    ExtractionPayloadModel,
    StoredTransactionModel,
    TransactionModel,
    TransactionPeriodModel,
    VerificationModel,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/octet-stream"}
DUPLICATE_UPI_REGEX = re.compile(r"Key \(upi_id\)=\((?P<upi_id>[^)]+)\) already exists")

app = FastAPI(
    title="finbrain",
    description="Extract transaction data from Google Pay statement PDFs.",
    version="0.1.0",
)


def _parse_statement_datetime(value: str) -> datetime:
    formats = ["%d %b, %Y %I:%M %p", "%d %b, %Y"]
    for format_str in formats:
        try:
            return datetime.strptime(value, format_str)
        except ValueError:
            continue

    raise ValueError(f"Unsupported transaction date format: {value}")


def _get_upload_size(file_obj) -> int:
    current_position = file_obj.tell()
    file_obj.seek(0, 2)
    size = file_obj.tell()
    file_obj.seek(current_position)
    return size


def _extract_duplicate_upi_id(error_detail: str | None) -> str | None:
    if not error_detail:
        return None

    match = DUPLICATE_UPI_REGEX.search(error_detail)
    if not match:
        return None

    return match.group("upi_id")


def _raise_persistence_http_error(exc: SQLAlchemyError) -> None:
    if isinstance(exc, IntegrityError):
        origin = exc.orig
        diagnostic = getattr(origin, "diag", None)
        constraint_name = getattr(diagnostic, "constraint_name", None)
        message_detail = getattr(diagnostic, "message_detail", None)

        if constraint_name == "uq_transactions_upi_id":
            duplicate_upi_id = _extract_duplicate_upi_id(message_detail)
            if duplicate_upi_id:
                detail = f"Duplicate transaction detected: upi_id '{duplicate_upi_id}' already exists"
            else:
                detail = "Duplicate transaction detected: upi_id already exists"

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            ) from exc

        if constraint_name == "ck_transactions_type_valid":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid transaction type. Allowed values are 'credit' and 'debit'",
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transaction persistence failed due to a database integrity constraint",
        ) from exc

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Failed to persist transactions",
    ) from exc


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "project": "finbrain"}


@app.post(
    "/extract",
    response_model=ExtractResponseModel,
    responses={
        400: {"model": ErrorResponseModel},
        409: {"model": ErrorResponseModel},
        413: {"model": ErrorResponseModel},
        422: {"model": ErrorResponseModel},
        500: {"model": ErrorResponseModel},
    },
)
def extract_gpay_statement(
    statement: UploadFile = File(..., description="Google Pay statement PDF file"),
    db: Session = Depends(get_db),
) -> ExtractResponseModel:
    filename = statement.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are accepted",
        )

    if statement.content_type and statement.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid content type. Expected application/pdf",
        )

    try:
        size = _get_upload_size(statement.file)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to read uploaded file: {exc}",
        ) from exc

    if size > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large. Maximum supported size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
        )

    try:
        statement.file.seek(0)
        transactions, period = parse_transactions_from_file(statement.file)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to parse statement PDF: {exc}",
        ) from exc

    verification_result = verify(transactions, period)

    rows_to_insert: list[dict] = []
    for transaction in transactions:
        try:
            transaction_date = _parse_statement_datetime(transaction.date)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        rows_to_insert.append(
            {
                "id": uuid4(),
                "transaction_date": transaction_date,
                "payee": transaction.payee,
                "type": transaction.type,
                "amount": Decimal(str(transaction.amount)),
                "upi_id": transaction.upiTransactionId,
            }
        )

    inserted_count = 0
    skipped_count = 0
    try:
        if rows_to_insert:
            insert_statement = insert(TransactionEntity).values(rows_to_insert)
            insert_statement = insert_statement.on_conflict_do_nothing(
                index_elements=[TransactionEntity.upi_id]
            )
            insert_statement = insert_statement.returning(TransactionEntity.upi_id)
            result = db.execute(insert_statement)
            inserted_count = len(result.scalars().all())
            skipped_count = len(rows_to_insert) - inserted_count
            db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        _raise_persistence_http_error(exc)

    payload = ExtractionPayloadModel(
        transactionPeriod=(
            TransactionPeriodModel(
                start=period.start,
                end=period.end,
                totalSent=period.totalSent,
                totalReceived=period.totalReceived,
            )
            if period
            else None
        ),
        totalTransactions=len(transactions),
        transactions=[
            TransactionModel(
                date=t.date,
                payee=t.payee,
                type=t.type,
                amount=t.amount,
                upiTransactionId=t.upiTransactionId,
            )
            for t in transactions
        ],
    )

    verification = VerificationModel(
        ok=verification_result.ok,
        passed=verification_result.passed,
        failed=verification_result.failed,
        warnings=verification_result.warnings,
    )

    top_level_warnings = [*verification_result.failed, *verification_result.warnings]
    if skipped_count:
        top_level_warnings.append(
            f"Skipped {skipped_count} duplicate transaction(s) based on existing upi_id"
        )

    return ExtractResponseModel(
        project="finbrain",
        warnings=top_level_warnings,
        data=payload,
        verification=verification,
    )


@app.get(
    "/transactions",
    response_model=list[StoredTransactionModel],
    responses={500: {"model": ErrorResponseModel}},
)
def get_transactions(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    payees: list[str] | None = Query(default=None),
    transaction_type: Literal["credit", "debit"] | None = Query(
        default=None,
        alias="type",
    ),
    db: Session = Depends(get_db),
) -> list[StoredTransactionModel]:
    query = select(TransactionEntity)

    if start_date:
        query = query.where(TransactionEntity.transaction_date >= start_date)
    if end_date:
        query = query.where(TransactionEntity.transaction_date <= end_date)
    if payees:
        query = query.where(TransactionEntity.payee.in_(payees))
    if transaction_type:
        query = query.where(TransactionEntity.type == transaction_type)

    query = query.order_by(
        TransactionEntity.transaction_date.desc(), TransactionEntity.id.desc()
    )

    try:
        rows = db.execute(query).scalars().all()
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read transactions: {exc}",
        ) from exc

    return [
        StoredTransactionModel(
            id=row.id,
            transaction_date=row.transaction_date,
            payee=row.payee,
            type=row.type,
            amount=row.amount,
            upi_id=row.upi_id,
        )
        for row in rows
    ]
