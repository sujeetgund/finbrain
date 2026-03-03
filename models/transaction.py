import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import DateTime, Numeric, String
from sqlalchemy import CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('credit', 'debit')",
            name="ck_transactions_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, index=True
    )
    payee: Mapped[str] = mapped_column(String, nullable=False, index=True)
    type: Mapped[Literal["credit", "debit"]] = mapped_column(
        String(6), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    upi_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
