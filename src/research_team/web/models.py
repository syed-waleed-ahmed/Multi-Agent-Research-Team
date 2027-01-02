"""SQLAlchemy ORM models.

* ``workspaces`` — who a run belongs to. The server knows a workspace only by the
  hash of its key.
* ``projects`` — a name, an objective and default options for a group of runs.
* ``run_sources`` — the pages of each run, for the source list of a workspace.
* ``plan_previews`` — when plans were shown, for the quota.
* ``job_journal`` — what an unfinished run already has, to go on where it stopped.
* ``research_jobs`` — one row per submitted research request, including its
  lifecycle status and per-stage progress (small, polled frequently).
* ``research_results`` — the (large) final output of a succeeded job, kept in a
  separate table so status polling never loads report bodies.
* ``job_events`` — an append-only log of real engine events, streamed to the
  browser over Server-Sent Events.

Schema changes go through Alembic migrations in ``migrations/versions``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    false,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: SHA-256 of the workspace key (the key itself is never stored).
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    #: Salted SHA-256 of the client IP that created it, to limit new workspaces.
    client_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    #: Day of the last use; a workspace that nobody opens for long is deleted.
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    #: The team that the run form of this workspace starts with (see ``TeamIO``).
    team: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: What a new run of this project starts with; the form shows them and they can be changed.
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    depth: Mapped[str] = mapped_column(String(16))
    report_style: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResearchJob(Base):
    __tablename__ = "research_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    topic: Mapped[str] = mapped_column(String(1000))
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    depth: Mapped[str] = mapped_column(String(16))
    report_style: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(200))

    #: SHA-256 of the normalised request, used for result caching / dedup.
    cache_key: Mapped[str] = mapped_column(String(64), index=True)
    #: SHA-256 of the owner token (the token itself is never stored).
    owner_token_hash: Mapped[str] = mapped_column(String(64))
    #: Salted SHA-256 of the client IP (the IP itself is never stored).
    client_hash: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)

    #: Who keeps this run; null for a run that was started without a workspace.
    workspace_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: A pinned run is kept until its workspace is deleted.
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    #: The run whose result this one repeats: an identical request that was answered recently.
    copied_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: A plan that was reviewed before the run, and what is different about its team.
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    team: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: The finished run that this one continues: its id, topic and last day.
    continues: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: The evidence of that run as it was when this one started, until this one has finished.
    #: It is large, so it is only loaded by the worker.
    kept: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, deferred=True)
    #: How often it went on after a failure or a restart of the server.
    resumes: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    #: Figures of a finished run, for lists and statistics (see ``jobs.run_stats``).
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    #: Per-stage progress: list of {stage, agent, status, started_at, ...}.
    stages: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Refreshed periodically by the worker executing the job (liveness signal).
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    __table_args__ = (
        Index("ix_research_jobs_client_created", "client_hash", "created_at"),
        Index("ix_research_jobs_created", "created_at"),
        Index("ix_research_jobs_workspace_created", "workspace_id", "created_at"),
    )


class ResearchResultRow(Base):
    __tablename__ = "research_results"

    job_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("research_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunSource(Base):
    """A page that a run read or tried to read, for the list of sources of a workspace."""

    __tablename__ = "run_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("research_jobs.id", ondelete="CASCADE"), index=True
    )
    #: The same for every way to write the address of this page (see ``normalize_url``).
    address: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    published: Mapped[str | None] = mapped_column(String(60), nullable=True)
    #: Its number in the report; null if it is not cited.
    number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Statements of the report that rest on it.
    statements: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    problem: Mapped[str] = mapped_column(String(200), server_default="", default="")


class PlanPreview(Base):
    """A plan that somebody looked at, kept for a day to count against the quota."""

    __tablename__ = "plan_previews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class JournalEntry(Base):
    """An answer that a run already has, so that it can go on where it stopped.

    The entries of a run are deleted when it succeeds.
    """

    __tablename__ = "job_journal"

    job_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("research_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    #: Compressed JSON: a page has up to 400,000 characters.
    value: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("research_jobs.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(32))
    stage: Mapped[str | None] = mapped_column(String(16), nullable=True)
    message: Mapped[str] = mapped_column(String(1000))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
