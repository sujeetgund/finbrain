"""add transaction constraints

Revision ID: 20260303_000002
Revises: 20260303_000001
Create Date: 2026-03-03 00:00:02

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20260303_000002"
down_revision: Union[str, Sequence[str], None] = "20260303_000001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_transactions_upi_id", table_name="transactions")
    op.create_unique_constraint(
        "uq_transactions_upi_id",
        "transactions",
        ["upi_id"],
    )
    op.create_check_constraint(
        "ck_transactions_type_valid",
        "transactions",
        "type IN ('credit', 'debit')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_transactions_type_valid",
        "transactions",
        type_="check",
    )
    op.drop_constraint(
        "uq_transactions_upi_id",
        "transactions",
        type_="unique",
    )
    op.create_index("ix_transactions_upi_id", "transactions", ["upi_id"])
