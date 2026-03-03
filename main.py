from fastapi import FastAPI, File, HTTPException, UploadFile, status

from extract_gpay import parse_transactions_from_file, verify
from schemas import (
    ErrorResponseModel,
    ExtractResponseModel,
    ExtractionPayloadModel,
    TransactionModel,
    TransactionPeriodModel,
    VerificationModel,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/octet-stream"}

app = FastAPI(
    title="finbrain",
    description="Extract transaction data from Google Pay statement PDFs.",
    version="0.1.0",
)


def _get_upload_size(file_obj) -> int:
    current_position = file_obj.tell()
    file_obj.seek(0, 2)
    size = file_obj.tell()
    file_obj.seek(current_position)
    return size


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "project": "finbrain"}


@app.post(
    "/extract",
    response_model=ExtractResponseModel,
    responses={
        400: {"model": ErrorResponseModel},
        413: {"model": ErrorResponseModel},
        422: {"model": ErrorResponseModel},
        500: {"model": ErrorResponseModel},
    },
)
def extract_gpay_statement(
    statement: UploadFile = File(..., description="Google Pay statement PDF file"),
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

    return ExtractResponseModel(
        project="finbrain",
        warnings=top_level_warnings,
        data=payload,
        verification=verification,
    )
