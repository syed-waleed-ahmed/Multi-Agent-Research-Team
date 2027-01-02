"""Data-access functions for research jobs, results, and events.

All functions take an open :class:`~sqlalchemy.orm.Session`; transaction scope
is owned by the caller (see :meth:`Database.session`). State transitions use
conditional ``UPDATE ... WHERE status = ...`` statements so concurrent workers
and API requests can never move a job backwards (e.g. resurrect a cancelled job).
"""

from __future__ import annotations

import zlib
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..progress import AGENTS
from .db import Database
from .models import (
    JobEvent,
    JournalEntry,
    PlanPreview,
    ResearchJob,
    ResearchResultRow,
    RunSource,
)
from .schemas import JobStatus, StageStatus

ACTIVE_STATUSES = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
#: The longest time over which a quota counts jobs.
QUOTA_WINDOW = timedelta(days=1)
INTERRUPTED_MESSAGE = "The server restarted while this job was running. Please retry."
#: How often one run may go on after it stopped, by itself or because somebody asked.
MAX_RESUMES = 3
#: Errors after which the same run can still succeed.
_RESUMABLE = frozenset(
    {
        "cancelled",
        "interrupted",
        "internal_error",
        "provider_unavailable",
        "rate_limited",
        "timeout",
        "workflow_error",
    }
)
#: After this time a stopped run starts over instead of going on.
JOURNAL_KEEP = timedelta(days=3)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes; everything is stored in UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """Like :func:`utc`, for columns that can be NULL."""
    return None if value is None else utc(value)


def new_stages(earlier: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """The agents before they start; a run that goes on keeps how long each has worked."""
    before = {stage["stage"]: stage.get("seconds_before", 0.0) for stage in earlier}
    return [
        {
            "stage": agent.stage.value,
            "agent": agent.name,
            "status": StageStatus.PENDING.value,
            "started_at": None,
            "finished_at": None,
            "attempts": 0,
            "searches": 0,
            "pages": 0,
            "llm_calls": 0,
            "tokens": 0,
            "usage": [],
            "seconds_before": before.get(agent.stage.value, 0.0),
        }
        for agent in AGENTS
    ]


# --------------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------------- #
def create_job(session: Session, **fields: Any) -> ResearchJob:
    job = ResearchJob(
        status=JobStatus.QUEUED.value,
        stages=new_stages(),
        created_at=utcnow(),
        **fields,
    )
    session.add(job)
    session.flush()
    return job


def get_job(session: Session, job_id: str) -> ResearchJob | None:
    return session.get(ResearchJob, job_id)


def find_idempotent(
    session: Session, client_hash: str, key: str, since: datetime, workspace_id: str | None = None
) -> ResearchJob | None:
    return session.scalars(
        select(ResearchJob)
        .where(
            ResearchJob.client_hash == client_hash,
            ResearchJob.idempotency_key == key,
            ResearchJob.workspace_id == workspace_id,
            ResearchJob.created_at >= since,
        )
        .order_by(ResearchJob.created_at.desc())
        .limit(1)
    ).first()


def find_active_duplicate(
    session: Session, client_hash: str, cache_key: str, workspace_id: str | None = None
) -> ResearchJob | None:
    return session.scalars(
        select(ResearchJob)
        .where(
            ResearchJob.client_hash == client_hash,
            ResearchJob.cache_key == cache_key,
            ResearchJob.workspace_id == workspace_id,
            ResearchJob.expires_at > utcnow(),
            ResearchJob.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    ).first()


def find_cached(session: Session, cache_key: str, since: datetime) -> ResearchJob | None:
    """Most recent succeeded job with the same normalised request."""
    return session.scalars(
        select(ResearchJob)
        .join(ResearchResultRow, ResearchResultRow.job_id == ResearchJob.id)
        .where(
            ResearchJob.cache_key == cache_key,
            ResearchJob.status == JobStatus.SUCCEEDED.value,
            ResearchJob.created_at >= since,
            # A copy is younger than its content.
            ResearchJob.copied_from.is_(None),
        )
        .order_by(ResearchJob.created_at.desc())
        .limit(1)
    ).first()


def count_created(session: Session, since: datetime, client_hash: str | None = None) -> int:
    """Runs that were started since; a copy of an earlier answer cost no quota."""
    query = (
        select(func.count())
        .select_from(ResearchJob)
        .where(ResearchJob.created_at >= since, ResearchJob.copied_from.is_(None))
    )
    if client_hash is not None:
        query = query.where(ResearchJob.client_hash == client_hash)
    return int(session.scalar(query) or 0)


def count_status(session: Session, statuses: Iterable[str]) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ResearchJob)
            .where(ResearchJob.status.in_(list(statuses)))
        )
        or 0
    )


def queue_position(session: Session, job: ResearchJob) -> int | None:
    if job.status != JobStatus.QUEUED.value:
        return None
    ahead = session.scalar(
        select(func.count())
        .select_from(ResearchJob)
        .where(
            ResearchJob.status == JobStatus.QUEUED.value,
            ResearchJob.created_at < job.created_at,
        )
    )
    return int(ahead or 0) + 1


def mark_running(session: Session, job_id: str) -> bool:
    """Atomically move ``queued`` -> ``running``. False if it was cancelled meanwhile."""
    earlier = session.scalar(select(ResearchJob.stages).where(ResearchJob.id == job_id))
    result = session.execute(
        update(ResearchJob)
        .where(ResearchJob.id == job_id, ResearchJob.status == JobStatus.QUEUED.value)
        .values(
            status=JobStatus.RUNNING.value,
            # A job that waited through an update may still list the agents of the old version.
            stages=new_stages(earlier or ()),
            started_at=utcnow(),
            heartbeat_at=utcnow(),
        )
    )
    return bool(getattr(result, "rowcount", 0))


def cancel_if_queued(session: Session, job_id: str) -> bool:
    result = session.execute(
        update(ResearchJob)
        .where(ResearchJob.id == job_id, ResearchJob.status == JobStatus.QUEUED.value)
        .values(
            status=JobStatus.CANCELLED.value,
            finished_at=utcnow(),
            error_code="cancelled",
            error_message="Cancelled before it started.",
        )
    )
    return bool(getattr(result, "rowcount", 0))


def finish_job(
    session: Session,
    job_id: str,
    status: JobStatus,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
    stats: dict[str, Any] | None = None,
    resumes: int | None = None,
) -> bool:
    """End a running job. Its running stage ends too, so the UI never shows one as active.

    ``resumes`` is the number the worker started with. If it is out of date, the job was
    taken from this worker as dead and another one is at it: then nothing happens.
    """
    job = session.get(ResearchJob, job_id)
    if job is None or job.status != JobStatus.RUNNING.value:
        return False
    if resumes is not None and job.resumes != resumes:
        return False
    job.status = status.value
    job.finished_at = utcnow()
    job.stats = stats
    job.error_code = error_code
    job.error_message = (error_message or "")[:1000] or None
    if job.continues and not can_resume(job):
        job.kept = None  # what this run took over is in its own evidence now
    if status is not JobStatus.SUCCEEDED:
        terminal = (
            StageStatus.CANCELLED.value
            if status is JobStatus.CANCELLED
            else StageStatus.FAILED.value
        )
        job.stages = [
            {**s, "status": terminal, "finished_at": s["finished_at"] or utcnow().isoformat()}
            if s["status"] == StageStatus.RUNNING.value
            else s
            for s in job.stages
        ]
    return True


def update_stage(session: Session, job_id: str, stage: str, **changes: Any) -> None:
    """Merge ``changes`` into one stage entry (increments via ``+name`` keys)."""
    job = session.get(ResearchJob, job_id)
    if job is None:
        return
    stages: list[dict[str, Any]] = []
    for entry in job.stages:
        if entry["stage"] == stage:
            entry = dict(entry)
            for key, value in changes.items():
                if key.startswith("+"):
                    name = key[1:]
                    entry[name] = int(entry.get(name, 0)) + int(value)
                elif key == "usage":
                    entry[key] = _add_usage(entry.get(key) or [], value)
                elif key == "started_at" and entry.get("started_at"):
                    continue  # keep the first start time across fallback attempts
                else:
                    entry[key] = value
        stages.append(entry)
    job.stages = stages  # reassign so SQLAlchemy detects the JSON change


def _add_usage(known: list[dict[str, Any]], more: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add up two lists of figures by model; an agent that goes on later has both."""
    models = {usage["model"]: dict(usage) for usage in known}
    for usage in more:
        total = models.setdefault(usage["model"], {"model": usage["model"]})
        for name, value in usage.items():
            if name != "model":
                total[name] = total.get(name, 0) + value
    return list(models.values())


def can_resume(job: ResearchJob) -> bool:
    """Whether a run that stopped can go on."""
    return (
        job.status in (JobStatus.FAILED.value, JobStatus.CANCELLED.value)
        and job.error_code in _RESUMABLE
        and job.resumes < MAX_RESUMES
    )


def resume_job(session: Session, job: ResearchJob, message: str) -> None:
    """Put a stopped run back into the queue; its journal lets it go on where it was."""
    job.status = JobStatus.QUEUED.value
    job.resumes += 1
    worked = [
        {**stage, "seconds_before": stage.get("seconds_before", 0.0) + _worked(stage, job)}
        for stage in job.stages
    ]
    job.stages = new_stages(worked)
    job.started_at = job.finished_at = job.heartbeat_at = None
    job.error_code = job.error_message = None
    add_event(session, job.id, "resumed", None, message, {"resumes": job.resumes})


def _worked(stage: Mapping[str, Any], job: ResearchJob) -> float:
    """How many seconds an agent worked in the part of a run that has just ended."""
    if not stage.get("started_at"):
        return 0.0
    if stage.get("finished_at"):
        end = datetime.fromisoformat(stage["finished_at"])
    elif job.heartbeat_at:  # the server stopped while the agent was at work
        end = utc(job.heartbeat_at)
    else:
        return 0.0
    return max(0.0, (end - datetime.fromisoformat(stage["started_at"])).total_seconds())


def resume_or_fail(session: Session, job: ResearchJob) -> bool:
    """After an interruption: let the run go on, or end it if that was tried too often."""
    if job.resumes < MAX_RESUMES and utc(job.expires_at) > utcnow():
        resume_job(session, job, "The server restarted; the run goes on where it stopped")
        return True
    add_event(session, job.id, "run_failed", None, INTERRUPTED_MESSAGE, {"code": "interrupted"})
    finish_job(
        session,
        job.id,
        JobStatus.FAILED,
        error_code="interrupted",
        error_message=INTERRUPTED_MESSAGE,
    )
    return False


def touch_heartbeats(session: Session, job_ids: Sequence[str]) -> None:
    """Record that this process is still executing ``job_ids``."""
    if not job_ids:
        return
    session.execute(
        update(ResearchJob)
        .where(ResearchJob.id.in_(list(job_ids)), ResearchJob.status == JobStatus.RUNNING.value)
        .values(heartbeat_at=utcnow())
    )


def recover_interrupted(session: Session, stale_before: datetime | None = None) -> list[str]:
    """Queue orphaned running jobs again; return queued job ids in creation order.

    A running job is orphaned when its worker stopped heartbeating: its
    heartbeat is missing or older than ``stale_before``. Jobs another live
    instance is still executing (fresh heartbeat, e.g. during a zero-downtime
    deploy) are left alone.
    """
    orphaned = select(ResearchJob).where(ResearchJob.status == JobStatus.RUNNING.value)
    if stale_before is not None:
        orphaned = orphaned.where(
            (ResearchJob.heartbeat_at.is_(None)) | (ResearchJob.heartbeat_at < stale_before)
        )
    # The row lock keeps two instances from recording the same end twice.
    for job in session.scalars(orphaned.with_for_update(skip_locked=True)).all():
        resume_or_fail(session, job)
    session.flush()
    return list(
        session.scalars(
            select(ResearchJob.id)
            .where(ResearchJob.status == JobStatus.QUEUED.value)
            .order_by(ResearchJob.created_at)
        )
    )


def delete_expired(session: Session, now: datetime | None = None) -> int:
    """Delete what expired, finished jobs hold; returns how many there were."""
    now = now or utcnow()
    expired_ids = list(
        session.scalars(
            select(ResearchJob.id).where(
                ResearchJob.expires_at < now,
                ResearchJob.status.notin_(ACTIVE_STATUSES),
                ResearchJob.pinned.is_(False),
                (ResearchJob.topic != "") | (ResearchJob.created_at < now - QUOTA_WINDOW),
            )
        )
    )
    delete_jobs(session, expired_ids, now)
    return len(expired_ids)


def delete_jobs(session: Session, job_ids: Sequence[str], now: datetime | None = None) -> None:
    """Delete finished jobs with their results and events.

    The quotas count the jobs of the last day. A younger job therefore leaves an empty row
    behind until that day is over; without it, deleting a run would give back its quota.
    """
    if not job_ids:
        return
    now = now or utcnow()
    # Explicit child deletes keep this correct even where FK cascades are off.
    session.execute(delete(JobEvent).where(JobEvent.job_id.in_(job_ids)))
    session.execute(delete(JournalEntry).where(JournalEntry.job_id.in_(job_ids)))
    session.execute(delete(RunSource).where(RunSource.job_id.in_(job_ids)))
    session.execute(delete(ResearchResultRow).where(ResearchResultRow.job_id.in_(job_ids)))
    chosen = ResearchJob.id.in_(job_ids)
    # Evaluating this in Python would compare SQLite's naive times with an aware one.
    session.execute(
        delete(ResearchJob).where(chosen, ResearchJob.created_at < now - QUOTA_WINDOW),
        execution_options={"synchronize_session": "fetch"},
    )
    session.execute(
        update(ResearchJob)
        .where(chosen)
        .values(
            topic="",
            instructions=None,
            cache_key="",
            idempotency_key=None,
            workspace_id=None,
            project_id=None,
            pinned=False,
            stages=[],
            stats=None,
            plan=None,
            team=None,
            continues=None,
            kept=None,
            expires_at=now,
        )
    )


# --------------------------------------------------------------------------- #
# Events and results
# --------------------------------------------------------------------------- #
def add_event(
    session: Session,
    job_id: str,
    type_: str,
    stage: str | None,
    message: str,
    data: dict[str, Any] | None = None,
) -> int:
    event = JobEvent(
        job_id=job_id,
        type=type_,
        stage=stage,
        message=message[:1000],
        data=data or {},
        created_at=utcnow(),
    )
    session.add(event)
    session.flush()
    return int(event.id)


def list_events(
    session: Session, job_id: str, after_id: int = 0, limit: int | None = None
) -> Sequence[JobEvent]:
    return session.scalars(
        select(JobEvent)
        .where(JobEvent.job_id == job_id, JobEvent.id > after_id)
        .order_by(JobEvent.id)
        .limit(limit)
    ).all()


def count_previews(session: Session, since: datetime, client_hash: str | None = None) -> int:
    """Plans that were shown since then, by one visitor or by all."""
    query = select(func.count()).select_from(PlanPreview).where(PlanPreview.created_at >= since)
    if client_hash is not None:
        query = query.where(PlanPreview.client_hash == client_hash)
    return int(session.scalar(query) or 0)


def add_preview(session: Session, client_hash: str, now: datetime) -> None:
    session.execute(delete(PlanPreview).where(PlanPreview.created_at < now - QUOTA_WINDOW))
    session.add(PlanPreview(client_hash=client_hash, created_at=now))


def delete_old_journals(session: Session) -> None:
    """Delete what stopped runs have kept, once nobody has continued them for a while."""
    session.execute(
        delete(JournalEntry).where(JournalEntry.created_at < utcnow() - JOURNAL_KEEP),
        execution_options={"synchronize_session": False},
    )


def save_result(session: Session, job_id: str, payload: dict[str, Any]) -> None:
    session.merge(ResearchResultRow(job_id=job_id, payload=payload, created_at=utcnow()))


def get_result(session: Session, job_id: str) -> ResearchResultRow | None:
    return session.get(ResearchResultRow, job_id)


class DatabaseJournal:
    """Keeps the journal of one run (see :mod:`research_team.journal`)."""

    def __init__(self, db: Database, job_id: str) -> None:
        self._db = db
        self._job_id = job_id

    def load(self) -> dict[str, str]:
        with self._db.session() as session:
            rows = session.execute(
                select(JournalEntry.key, JournalEntry.value).where(
                    JournalEntry.job_id == self._job_id
                )
            )
            return {key: zlib.decompress(value).decode("utf-8") for key, value in rows}

    def save(self, key: str, value: str) -> None:
        entry = JournalEntry(
            job_id=self._job_id,
            key=key,
            value=zlib.compress(value.encode("utf-8", "replace")),
            created_at=utcnow(),
        )
        with self._db.session() as session:
            session.merge(entry)

    def forget(self, prefix: str) -> None:
        with self._db.session() as session:
            session.execute(
                delete(JournalEntry).where(
                    JournalEntry.job_id == self._job_id,
                    JournalEntry.key.startswith(prefix, autoescape=True),
                )
            )

    def clear(self) -> None:
        self.forget("")
