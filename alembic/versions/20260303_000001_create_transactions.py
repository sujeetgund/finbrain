"""create transactions table

Revision ID: 20260303_000001
Revises:
Create Date: 2026-03-03 00:00:01

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20260303_000001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transactions",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("transaction_date", sa.DateTime(), nullable=False),
        sa.Column("payee", sa.String(), nullable=False),
        sa.Column("type", sa.String(length=6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("upi_id", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_transactions_transaction_date", "transactions", ["transaction_date"]
    )
    op.create_index("ix_transactions_payee", "transactions", ["payee"])
    op.create_index("ix_transactions_type", "transactions", ["type"])
    op.create_index("ix_transactions_upi_id", "transactions", ["upi_id"])


def downgrade() -> None:
    op.drop_index("ix_transactions_upi_id", table_name="transactions")
    op.drop_index("ix_transactions_type", table_name="transactions")
    op.drop_index("ix_transactions_payee", table_name="transactions")
    op.drop_index("ix_transactions_transaction_date", table_name="transactions")
    op.drop_table("transactions")
