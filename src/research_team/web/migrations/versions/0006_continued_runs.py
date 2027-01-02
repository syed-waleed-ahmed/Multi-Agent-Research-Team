"""The earlier run that a run continues, and a copy of what it had found.

Revision ID: 0006_continued_runs
Revises: 0005_run_sources
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_continued_runs"
down_revision: str | None = "0005_run_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("research_jobs", sa.Column("continues", sa.JSON(), nullable=True))
    op.add_column("research_jobs", sa.Column("kept", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("research_jobs", "kept")
    op.drop_column("research_jobs", "continues")
