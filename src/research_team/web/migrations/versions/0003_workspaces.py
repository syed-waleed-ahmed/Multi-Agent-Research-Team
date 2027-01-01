"""Workspaces and projects, and what a run needs to belong to them.

Only adds: the previous version of the app keeps working on the new schema.

Revision ID: 0003_workspaces
Revises: 0002_job_heartbeat
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0003_workspaces"
down_revision: str | None = "0002_job_heartbeat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now_column(name: str) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("client_hash", sa.String(64), nullable=False),
        _now_column("created_at"),
        _now_column("last_seen_at"),
        sa.Column("team", sa.JSON(), nullable=True),
    )
    op.create_index("ix_workspaces_client_hash", "workspaces", ["client_hash"])
    op.create_index("ix_workspaces_last_seen_at", "workspaces", ["last_seen_at"])
    op.create_table(
        "projects",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(32),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("depth", sa.String(16), nullable=False),
        sa.Column("report_style", sa.String(32), nullable=False),
        sa.Column("model", sa.String(200), nullable=True),
        _now_column("created_at"),
        _now_column("updated_at"),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_projects_workspace_id", "projects", ["workspace_id"])

    # Written out, because Alembic adds a foreign key in a statement that SQLite does not
    # have, and its way around that copies the table: dropping the old one would then
    # delete the results and events of every run through their own foreign keys.
    op.execute(
        "ALTER TABLE research_jobs ADD COLUMN workspace_id VARCHAR(32) "
        "REFERENCES workspaces (id) ON DELETE CASCADE"
    )
    op.execute(
        "ALTER TABLE research_jobs ADD COLUMN project_id VARCHAR(32) "
        "REFERENCES projects (id) ON DELETE SET NULL"
    )
    op.add_column(
        "research_jobs",
        sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("research_jobs", sa.Column("copied_from", sa.String(32), nullable=True))
    for name in ("stats", "plan", "team"):
        op.add_column("research_jobs", sa.Column(name, sa.JSON(), nullable=True))
    op.create_index("ix_research_jobs_project_id", "research_jobs", ["project_id"])
    op.create_index(
        "ix_research_jobs_workspace_created", "research_jobs", ["workspace_id", "created_at"]
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        raise NotImplementedError(
            "SQLite cannot drop these columns without losing results. The previous version "
            "of the app also runs on this schema, so a downgrade is not needed."
        )
    op.drop_index("ix_research_jobs_workspace_created", table_name="research_jobs")
    op.drop_index("ix_research_jobs_project_id", table_name="research_jobs")
    for column in ("team", "plan", "stats", "copied_from", "pinned", "project_id", "workspace_id"):
        op.drop_column("research_jobs", column)
    op.drop_table("projects")
    op.drop_table("workspaces")
