"""What an unfinished run already has, so that it can go on where it stopped.

Revision ID: 0004_run_journal
Revises: 0003_workspaces
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_run_journal"
down_revision: str | None = "0003_workspaces"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_journal",
        sa.Column(
            "job_id",
            sa.String(32),
            sa.ForeignKey("research_jobs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("value", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_job_journal_created_at", "job_journal", ["created_at"])
    op.add_column(
        "research_jobs", sa.Column("resumes", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("research_jobs", "resumes")
    op.drop_table("job_journal")
