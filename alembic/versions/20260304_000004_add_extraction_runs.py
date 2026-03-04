"""add extraction runs

Revision ID: 20260304_000004
Revises: 20260304_000003
Create Date: 2026-03-04 00:00:04

"""

import uuid
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20260304_000004"
down_revision: Union[str, Sequence[str], None] = "20260304_000003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "extraction_runs",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.add_column(
        "transactions",
        sa.Column("extraction_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    bootstrap_extraction_id = uuid.uuid4()
    extraction_runs_table = sa.table(
        "extraction_runs",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        extraction_runs_table,
        [
            {
                "id": bootstrap_extraction_id,
                "created_at": datetime.now(timezone.utc),
            }
        ],
    )

    op.execute(
        sa.text(
            "UPDATE transactions SET extraction_id = :extraction_id WHERE extraction_id IS NULL"
        ).bindparams(extraction_id=bootstrap_extraction_id)
    )

    op.alter_column("transactions", "extraction_id", nullable=False)
    op.create_index("ix_transactions_extraction_id", "transactions", ["extraction_id"])
    op.create_foreign_key(
        "fk_transactions_extraction_id_extraction_runs",
        "transactions",
        "extraction_runs",
        ["extraction_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("uq_transactions_upi_id", "transactions", type_="unique")
    op.create_unique_constraint(
        "uq_transactions_extraction_upi_id",
        "transactions",
        ["extraction_id", "upi_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_transactions_extraction_upi_id",
        "transactions",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_transactions_upi_id",
        "transactions",
        ["upi_id"],
    )

    op.drop_constraint(
        "fk_transactions_extraction_id_extraction_runs",
        "transactions",
        type_="foreignkey",
    )
    op.drop_index("ix_transactions_extraction_id", table_name="transactions")
    op.drop_column("transactions", "extraction_id")

    op.drop_table("extraction_runs")
