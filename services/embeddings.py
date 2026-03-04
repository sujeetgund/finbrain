from datetime import datetime, timezone
from uuid import UUID

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from config import settings
from db.session import SessionLocal
from models.embedding_job import EmbeddingJob
from models.transaction import Transaction


def _get_embedder() -> GoogleGenerativeAIEmbeddings:
    if not settings.google_api_key:
        raise RuntimeError("GOOGLE_API_KEY is required for embedding generation")

    return GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.google_api_key,
        output_dimensionality=settings.embedding_dimension,
    )


def _embedding_text(transaction: Transaction) -> str:
    return (
        f"payee: {transaction.payee}\n"
        f"category: {transaction.category}\n"
        f"type: {transaction.type}\n"
        f"amount: {transaction.amount}\n"
        f"transaction_date: {transaction.transaction_date.isoformat()}\n"
        f"upi_id: {transaction.upi_id}"
    )


def _create_embedding(text: str) -> list[float]:
    embedding = _get_embedder().embed_query(text)
    if len(embedding) != settings.embedding_dimension:
        raise ValueError(
            f"Expected embedding dimension {settings.embedding_dimension}, got {len(embedding)}"
        )
    return embedding


def enqueue_embedding_jobs(db: Session, transaction_ids: list[UUID]) -> int:
    if not transaction_ids:
        return 0

    now = datetime.now(timezone.utc)
    payload = [
        {
            "transaction_id": transaction_id,
            "status": "pending",
            "attempts": 0,
            "last_error": None,
            "started_at": None,
            "completed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        for transaction_id in transaction_ids
    ]

    statement = insert(EmbeddingJob).values(payload)
    statement = statement.on_conflict_do_update(
        constraint="uq_embedding_jobs_transaction_id",
        set_={
            "status": "pending",
            "attempts": 0,
            "last_error": None,
            "started_at": None,
            "completed_at": None,
            "updated_at": now,
        },
    )
    db.execute(statement)
    return len(transaction_ids)


def process_embedding_jobs_once(
    db: Session, batch_size: int | None = None
) -> dict[str, int]:
    size = batch_size or settings.embedding_job_batch_size
    now = datetime.now(timezone.utc)

    jobs = (
        db.execute(
            select(EmbeddingJob)
            .where(EmbeddingJob.status == "pending")
            .order_by(EmbeddingJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(size)
        )
        .scalars()
        .all()
    )

    completed = 0
    failed = 0

    for job in jobs:
        try:
            job.status = "processing"
            job.started_at = now
            job.updated_at = now
            job.attempts += 1
            db.flush()

            transaction = db.get(Transaction, job.transaction_id)
            if transaction is None:
                raise ValueError("Transaction not found for embedding job")

            embedding = _create_embedding(_embedding_text(transaction))
            transaction.embedding = embedding

            job.status = "completed"
            job.last_error = None
            job.completed_at = datetime.now(timezone.utc)
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
            completed += 1
        except Exception as exc:
            db.rollback()
            failed += 1
            error_job = db.get(EmbeddingJob, job.id)
            if error_job is None:
                continue
            error_job.status = "failed"
            error_job.last_error = str(exc)[:1000]
            error_job.updated_at = datetime.now(timezone.utc)
            db.commit()

    return {
        "processed": len(jobs),
        "completed": completed,
        "failed": failed,
    }


def process_embedding_jobs_with_fresh_session() -> None:
    with SessionLocal() as db:
        process_embedding_jobs_once(db)
