"""add categories embeddings and jobs

Revision ID: 20260304_000003
Revises: 20260303_000002
Create Date: 2026-03-04 00:00:03

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20260304_000003"
down_revision: Union[str, Sequence[str], None] = "20260303_000002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CATEGORY_CHECK_SQL = (
    "category IN ("
    "'rent', 'groceries', 'entertainment', 'utilities', 'transportation', "
    "'food', 'shopping', 'healthcare', 'education', 'travel', 'salary', "
    "'transfer', 'investment', 'subscription', 'bills', 'top_up', "
    "'cash_withdrawal', 'recharge', 'insurance', 'taxes', 'other'"
    ")"
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.add_column(
        "transactions",
        sa.Column(
            "category", sa.String(length=40), nullable=False, server_default="other"
        ),
    )
    op.add_column(
        "transactions",
        sa.Column("embedding", Vector(768), nullable=True),
    )
    op.create_index("ix_transactions_category", "transactions", ["category"])
    op.create_check_constraint(
        "ck_transactions_category_valid",
        "transactions",
        _CATEGORY_CHECK_SQL,
    )
    op.alter_column("transactions", "category", server_default=None)

    op.create_table(
        "embedding_jobs",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column(
            "transaction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("transactions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="pending"
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_unique_constraint(
        "uq_embedding_jobs_transaction_id",
        "embedding_jobs",
        ["transaction_id"],
    )
    op.create_check_constraint(
        "ck_embedding_jobs_status_valid",
        "embedding_jobs",
        "status IN ('pending', 'processing', 'completed', 'failed')",
    )
    op.create_index("ix_embedding_jobs_status", "embedding_jobs", ["status"])
    op.create_index(
        "ix_embedding_jobs_transaction_id",
        "embedding_jobs",
        ["transaction_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_embedding_jobs_transaction_id", table_name="embedding_jobs")
    op.drop_index("ix_embedding_jobs_status", table_name="embedding_jobs")
    op.drop_constraint(
        "ck_embedding_jobs_status_valid",
        "embedding_jobs",
        type_="check",
    )
    op.drop_constraint(
        "uq_embedding_jobs_transaction_id",
        "embedding_jobs",
        type_="unique",
    )
    op.drop_table("embedding_jobs")

    op.drop_constraint(
        "ck_transactions_category_valid",
        "transactions",
        type_="check",
    )
    op.drop_index("ix_transactions_category", table_name="transactions")
    op.drop_column("transactions", "embedding")
    op.drop_column("transactions", "category")
