"""The pages of each run for the source list of a workspace, and a count of shown plans.

Revision ID: 0005_run_sources
Revises: 0004_run_journal
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_run_sources"
down_revision: str | None = "0004_run_journal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "run_sources",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "job_id",
            sa.String(32),
            sa.ForeignKey("research_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("kind", sa.String(20), nullable=True),
        sa.Column("published", sa.String(60), nullable=True),
        sa.Column("number", sa.Integer(), nullable=True),
        sa.Column("statements", sa.Integer(), server_default="0", nullable=False),
        sa.Column("problem", sa.String(200), server_default="", nullable=False),
    )
    op.create_index("ix_run_sources_job_id", "run_sources", ["job_id"])
    op.create_table(
        "plan_previews",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("client_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_plan_previews_created_at", "plan_previews", ["created_at"])


def downgrade() -> None:
    op.drop_table("plan_previews")
    op.drop_table("run_sources")
