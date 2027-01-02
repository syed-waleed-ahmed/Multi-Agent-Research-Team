"""Data access for workspaces, their projects and the runs they keep.

Like :mod:`.repository`, every function takes an open session and leaves the transaction
to its caller. Whoever calls one of these has already been matched to a workspace; each
query is still limited to that workspace, so an id from elsewhere finds nothing.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Integer, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..earlier import KnownFinding, reusable_findings
from .models import JobEvent, Project, ResearchJob, ResearchResultRow, RunSource, Workspace
from .repository import ACTIVE_STATUSES, delete_jobs, utc, utcnow
from .schemas import JobStatus

_ID = re.compile(r"[0-9a-f]{32}")
#: How often the last use of a workspace is written down.
_SEEN_EVERY = timedelta(days=1)
#: Finished runs whose findings a new one is offered at most, the newest ones.
_REMEMBERED_RUNS = 50


# --------------------------------------------------------------------------- #
# Workspaces
# --------------------------------------------------------------------------- #
def find_workspace(session: Session, key_hash: str) -> Workspace | None:
    workspace = session.scalars(select(Workspace).where(Workspace.key_hash == key_hash)).first()
    if workspace is not None and utcnow() - utc(workspace.last_seen_at) > _SEEN_EVERY:
        workspace.last_seen_at = utcnow()
    return workspace


def create_workspace(session: Session, key_hash: str, client_hash: str) -> Workspace:
    now = utcnow()
    workspace = Workspace(
        id=secrets.token_hex(16),
        key_hash=key_hash,
        client_hash=client_hash,
        created_at=now,
        last_seen_at=now,
    )
    try:
        with session.begin_nested():
            session.add(workspace)
    except IntegrityError:  # another request with the same key was faster
        return session.scalars(select(Workspace).where(Workspace.key_hash == key_hash)).one()
    return workspace


def count_new_workspaces(session: Session, client_hash: str, since: datetime) -> int:
    return _count(
        session, Workspace, Workspace.client_hash == client_hash, Workspace.created_at >= since
    )


def _count(session: Session, model: type[Any], *conditions: ColumnElement[bool]) -> int:
    return int(session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def delete_workspace(session: Session, workspace_id: str) -> list[str]:
    """Delete a workspace with its projects and runs; returns the runs that have to be stopped.

    A run that is still at work cannot lose its row under the worker. It is taken out of the
    workspace, hidden at once (see :func:`delete_runs`) and deleted when it has stopped.
    """
    runs = session.scalars(select(ResearchJob).where(ResearchJob.workspace_id == workspace_id))
    active = delete_runs(session, runs.all())
    session.execute(delete(Project).where(Project.workspace_id == workspace_id))
    session.execute(delete(Workspace).where(Workspace.id == workspace_id))
    return active


def delete_idle_workspaces(session: Session, unused_since: datetime) -> int:
    """Delete workspaces that nobody has opened since; returns how many."""
    idle = session.scalars(
        select(Workspace.id).where(Workspace.last_seen_at < unused_since).limit(100)
    ).all()
    for workspace_id in idle:
        delete_workspace(session, workspace_id)
    return len(idle)


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
def count_projects(session: Session, workspace_id: str) -> int:
    return _count(session, Project, Project.workspace_id == workspace_id)


def create_project(session: Session, workspace_id: str, **fields: Any) -> Project:
    now = utcnow()
    project = Project(
        id=secrets.token_hex(16),
        workspace_id=workspace_id,
        created_at=now,
        updated_at=now,
        **fields,
    )
    session.add(project)
    session.flush()
    return project


def get_project(session: Session, workspace_id: str, project_id: str) -> Project | None:
    if not _ID.fullmatch(project_id):  # it comes from the caller, and may hold anything
        return None
    return session.scalars(
        select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    ).first()


@dataclass(frozen=True)
class ProjectActivity:
    """The runs of a project, in numbers."""

    runs: int = 0
    active: int = 0
    last_run_at: datetime | None = None


def _activity(session: Session, *conditions: ColumnElement[bool]) -> dict[str, ProjectActivity]:
    active = func.sum(ResearchJob.status.in_(ACTIVE_STATUSES).cast(Integer))
    rows = session.execute(
        select(ResearchJob.project_id, func.count(), active, func.max(ResearchJob.created_at))
        .where(ResearchJob.project_id.is_not(None), *conditions)
        .group_by(ResearchJob.project_id)
    )
    return {
        str(project_id): ProjectActivity(int(runs), int(busy or 0), utc(last))
        for project_id, runs, busy, last in rows
    }


def project_activity(session: Session, workspace_id: str, project_id: str) -> ProjectActivity:
    found = _activity(
        session, ResearchJob.workspace_id == workspace_id, ResearchJob.project_id == project_id
    )
    return found.get(project_id, ProjectActivity())


def list_projects(session: Session, workspace_id: str) -> list[tuple[Project, ProjectActivity]]:
    """All projects, the one that was changed or used last first."""
    activity = _activity(session, ResearchJob.workspace_id == workspace_id)
    projects = session.scalars(select(Project).where(Project.workspace_id == workspace_id))
    found = [(project, activity.get(project.id, ProjectActivity())) for project in projects]

    def last_use(entry: tuple[Project, ProjectActivity]) -> datetime:
        project, runs = entry
        return max(utc(project.updated_at), runs.last_run_at or utc(project.updated_at))

    return sorted(found, key=last_use, reverse=True)


def delete_project(
    session: Session, workspace_id: str, project_id: str, *, with_runs: bool
) -> list[str]:
    """Delete a project. Its runs stay without a project, or go with it (see delete_runs)."""
    of_project = (ResearchJob.workspace_id == workspace_id, ResearchJob.project_id == project_id)
    active: list[str] = []
    if with_runs:
        active = delete_runs(session, session.scalars(select(ResearchJob).where(*of_project)).all())
    else:
        session.execute(update(ResearchJob).where(*of_project).values(project_id=None))
    session.execute(
        delete(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    )
    return active


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RunFilter:
    """What a list of runs is limited to."""

    search: str = ""
    statuses: Collection[str] = ()
    #: An id; an empty text means the runs without a project.
    project_id: str | None = None
    pinned: bool | None = None

    def conditions(self, workspace_id: str) -> list[ColumnElement[bool]]:
        found: list[ColumnElement[bool]] = [ResearchJob.workspace_id == workspace_id]
        if self.search:
            found.append(ResearchJob.topic.icontains(self.search, autoescape=True))
        if self.statuses:
            found.append(ResearchJob.status.in_(list(self.statuses)))
        if self.project_id is not None:
            found.append(
                ResearchJob.project_id == self.project_id
                if self.project_id
                else ResearchJob.project_id.is_(None)
            )
        if self.pinned is not None:
            found.append(ResearchJob.pinned.is_(self.pinned))
        return found


def list_runs(
    session: Session, workspace_id: str, wanted: RunFilter, *, after: str | None, limit: int
) -> tuple[Sequence[ResearchJob], int]:
    """Runs that match, the newest first, and how many there are in total.

    ``after`` is the last run of the page before. Counting pages by number instead would
    skip or repeat a run whenever a new one starts in between.
    """
    conditions = wanted.conditions(workspace_id)
    total = _count(session, ResearchJob, *conditions)
    if after:
        last = session.get(ResearchJob, after)
        if last is None or last.workspace_id != workspace_id:
            return [], total
        created, at = ResearchJob.created_at, last.created_at
        conditions.append((created < at) | ((created == at) & (ResearchJob.id < last.id)))
    runs = session.scalars(
        select(ResearchJob)
        .where(*conditions)
        .order_by(ResearchJob.created_at.desc(), ResearchJob.id.desc())
        .limit(limit)
    ).all()
    return runs, total


def count_runs(session: Session, workspace_id: str) -> dict[str, int]:
    """The runs of a workspace by status."""
    rows = session.execute(
        select(ResearchJob.status, func.count())
        .where(ResearchJob.workspace_id == workspace_id)
        .group_by(ResearchJob.status)
    )
    return {status: int(count) for status, count in rows}


def count_pinned(session: Session, workspace_id: str) -> int:
    return _count(
        session,
        ResearchJob,
        ResearchJob.workspace_id == workspace_id,
        ResearchJob.pinned.is_(True),
    )


def claim_runs(
    session: Session, workspace_id: str, tokens: dict[str, str], expires_at: datetime
) -> list[str]:
    """Move runs that were started without a workspace into one; returns their ids.

    ``tokens`` has the hash of the owner token for each id, which proves who started it.
    """
    claimed = []
    jobs = session.scalars(
        select(ResearchJob).where(
            ResearchJob.id.in_([job_id for job_id in tokens if _ID.fullmatch(job_id)]),
            ResearchJob.workspace_id.is_(None),
        )
    )
    for job in jobs:
        if secrets.compare_digest(tokens[job.id], job.owner_token_hash):
            job.workspace_id = workspace_id
            job.expires_at = expires_at
            claimed.append(job.id)
    return claimed


def copy_run(session: Session, source: ResearchJob, **fields: Any) -> ResearchJob:
    """A run of its own with the result of ``source``, for a request that was just answered."""
    copied = (
        "status topic instructions depth report_style model plan team continues cache_key "
        "stages stats started_at finished_at"
    ).split()
    job = ResearchJob(
        **{name: getattr(source, name) for name in copied},
        created_at=utcnow(),
        copied_from=source.id,
        **fields,
    )
    session.add(job)
    session.flush()
    result = session.get(ResearchResultRow, source.id)
    if result is not None:
        session.add(ResearchResultRow(job_id=job.id, payload=result.payload))
    pages = select(RunSource).where(RunSource.job_id == source.id).order_by(RunSource.id)
    for page in session.scalars(pages).all():
        names = "address url title kind published number statements problem".split()
        session.add(RunSource(job_id=job.id, **{name: getattr(page, name) for name in names}))
    events = select(JobEvent).where(JobEvent.job_id == source.id).order_by(JobEvent.id)
    for event in session.scalars(events).all():
        session.add(
            JobEvent(
                job_id=job.id,
                type=event.type,
                stage=event.stage,
                message=event.message,
                data=event.data,
                created_at=event.created_at,
            )
        )
    session.flush()
    return job


def _is_open() -> ColumnElement[bool]:
    """What an expired run is not: it is hidden before the janitor deletes it."""
    return ResearchJob.pinned.is_(True) | (ResearchJob.expires_at > utcnow())


def find_run(session: Session, workspace_id: str, job_id: str) -> ResearchJob | None:
    """A run of the workspace that can be opened."""
    if not _ID.fullmatch(job_id):  # it comes from the caller, and may hold anything
        return None
    return session.scalars(
        select(ResearchJob).where(
            ResearchJob.id == job_id, ResearchJob.workspace_id == workspace_id, _is_open()
        )
    ).first()


def known_findings(session: Session, workspace_id: str, since: datetime) -> list[KnownFinding]:
    """What the finished runs of a workspace found since then, the newest run first."""
    evidence = ResearchResultRow.payload["evidence"]
    runs = session.execute(
        select(ResearchJob.finished_at, evidence)
        .join(ResearchResultRow, ResearchResultRow.job_id == ResearchJob.id)
        .where(
            ResearchJob.workspace_id == workspace_id,
            ResearchJob.status == JobStatus.SUCCEEDED.value,
            ResearchJob.finished_at >= since,
            _is_open(),
        )
        .order_by(ResearchJob.finished_at.desc(), ResearchJob.id)
        .limit(_REMEMBERED_RUNS)
    )
    day = since.date().isoformat()
    return [
        finding
        for finished_at, found in runs
        if found and finished_at  # a run from before version 3 has no evidence
        for finding in reusable_findings(found, utc(finished_at).date().isoformat(), since=day)
    ]


def delete_runs(session: Session, jobs: Sequence[ResearchJob]) -> list[str]:
    """Delete runs; returns the ids of those that are still at work and have to be stopped.

    An active run only loses its owner and expires now: it can no longer be opened, and the
    job runner deletes it once its worker has let go of it.
    """
    active = [job for job in jobs if job.status in ACTIVE_STATUSES]
    for job in active:
        job.workspace_id = job.project_id = None
        job.pinned = False
        job.expires_at = utcnow()
    session.flush()
    delete_jobs(session, [job.id for job in jobs if job not in active])
    return [job.id for job in active]
