import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Numeric, String
from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from categories import CANONICAL_CATEGORIES, TransactionCategory
from db.base import Base


_CATEGORY_VALUES_SQL = ", ".join(f"'{value}'" for value in CANONICAL_CATEGORIES)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "extraction_id",
            "upi_id",
            name="uq_transactions_extraction_upi_id",
        ),
        CheckConstraint(
            "type IN ('credit', 'debit')",
            name="ck_transactions_type_valid",
        ),
        CheckConstraint(
            f"category IN ({_CATEGORY_VALUES_SQL})",
            name="ck_transactions_category_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("extraction_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, index=True
    )
    payee: Mapped[str] = mapped_column(String, nullable=False, index=True)
    type: Mapped[Literal["credit", "debit"]] = mapped_column(
        String(6), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
        default=TransactionCategory.other.value,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    upi_id: Mapped[str] = mapped_column(String, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768), nullable=True)
