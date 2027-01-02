"""HTTP routes for the public API.

Endpoint map
------------
Unversioned infrastructure endpoints:

* ``GET  /api/health``        — liveness (process is up)
* ``GET  /api/health/ready``  — readiness (database, configuration, provider)

Versioned resource endpoints (``/api/v1``):

* ``GET  /meta``                       — public configuration for the UI
* ``GET  /usage``                      — the caller's remaining quota
* ``POST /research``                   — submit a research job (202)
* ``GET  /research/{id}``              — job details (+ result when finished)
* ``GET  /research/{id}/status``       — lightweight status for polling
* ``GET  /research/{id}/events``       — live progress (Server-Sent Events)
* ``GET  /research/{id}/log``          — the same events at once, as JSON
* ``GET  /research/{id}/result``       — final result (409 until it succeeds)
* ``POST /research/{id}/cancel``       — cancel (requires ``X-Owner-Token``)
* ``POST /research/{id}/resume``       — go on with a run that stopped (the same)
* ``GET  /research/{id}/download``     — Markdown, JSON or BibTeX download

Access model: job ids are unguessable (128-bit random), so a job URL acts as a
private share link. Cancelling additionally requires the owner token that was
returned (once) at creation, or the key of the workspace that the run belongs to;
only SHA-256 hashes of both are stored. What needs a workspace is in
:mod:`.workspace_routes` and :mod:`.insight_routes`; what shapes a run before it starts is
in :mod:`.team_routes`.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.types import Receive, Scope, Send

from .. import __version__
from ..bibtex import write_bibtex
from ..calls import HISTORY
from ..config import DEFAULT_GROQ_MODELS, AppConfig
from ..pipeline import LIMITS
from ..progress import AGENTS
from ..search import normalize_url
from ..text import sanitize_user_text
from . import repository as repo
from . import workspaces as store
from .db import Database
from .live import POLL_SECONDS, News
from .models import JobEvent, ResearchJob, ResearchResultRow
from .schemas import (
    AgentOut,
    ContinuedRun,
    Depth,
    DepthOut,
    ErrorResponse,
    EventOut,
    HealthOut,
    JobCreated,
    JobDetail,
    JobError,
    JobOptions,
    JobOut,
    JobStatus,
    LimitsOut,
    MetaOut,
    ModelOut,
    OwnRun,
    ReadinessCheck,
    ReadinessOut,
    ReportStyle,
    ResearchCreate,
    ResultOut,
    ServiceOut,
    StageOut,
    UsageOut,
)
from .settings import WebSettings
from .state import (
    ApiError,
    OptionalWorkspace,
    WebState,
    WorkspaceAccess,
    client_hash,
    get_state,
    sha256,
)
from .team_schemas import PlanIO, TeamIO

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")
_SSE_HEARTBEAT_SECONDS = 15.0
#: Largest id that fits the integer key of the event table.
_MAX_EVENT_ID = 2**31 - 1


# --------------------------------------------------------------------------- #
# Model helpers
# --------------------------------------------------------------------------- #
def available_models(config: AppConfig | None, settings: WebSettings) -> list[ModelOut]:
    """The models a visitor may choose (operator allowlist, else provider defaults)."""
    if config is None:
        return []
    provider = config.llm_provider
    default = config.model_for(provider)
    if settings.allowed_models:
        ids = list(settings.allowed_models)
    elif provider == "groq":
        ids = list(DEFAULT_GROQ_MODELS)
    else:
        ids = [default]
    if default not in ids:
        ids.insert(0, default)
    return [ModelOut(id=model, provider=provider, default=model == default) for model in ids]


def _continued(session: Session, job: ResearchJob, own: bool) -> ContinuedRun | None:
    """The run that this one continues. Its id opens it, so a shared report does not tell it."""
    if not job.continues:
        return None
    run_id, workspace_id = job.continues["id"], job.workspace_id if own else None
    there = workspace_id and store.find_run(session, workspace_id, run_id)
    return ContinuedRun(**{**job.continues, "id": run_id if there else None})


def job_out(
    session: Session, job: ResearchJob, *, cached: bool = False, own: bool = False
) -> dict[str, Any]:
    """A run for the API; ``own`` says that it is for whoever may manage it."""
    has_result = job.status == JobStatus.SUCCEEDED.value
    return {
        "id": job.id,
        "status": JobStatus(job.status),
        "topic": job.topic,
        "options": JobOptions(
            depth=Depth(job.depth),
            report_style=ReportStyle(job.report_style),
            model=job.model,
            instructions=job.instructions,
            plan=PlanIO(**job.plan) if job.plan else None,
            team=TeamIO(**job.team) if job.team else None,
        ),
        "stages": [StageOut(**stage) for stage in job.stages],
        "created_at": repo.as_utc(job.created_at),
        "started_at": repo.as_utc(job.started_at),
        "finished_at": repo.as_utc(job.finished_at),
        "queue_position": repo.queue_position(session, job),
        "error": (
            JobError(code=job.error_code, message=job.error_message or "")
            if job.error_code
            else None
        ),
        "cached": cached or job.copied_from is not None,
        "result_available": has_result,
        "resumable": repo.can_resume(job),
        "continues": _continued(session, job, own),
    }


def _result_out(job: ResearchJob, row: ResearchResultRow) -> ResultOut:
    return ResultOut(
        job_id=job.id, topic=job.topic, created_at=repo.utc(row.created_at), **row.payload
    )


def find_job(session: Session, job_id: str) -> ResearchJob:
    """The job, unless it does not exist or its visitor deleted it while it was at work."""
    job = repo.get_job(session, job_id) if _JOB_ID.match(job_id) else None
    if job is None or (not job.pinned and repo.utc(job.expires_at) <= repo.utcnow()):
        raise ApiError(404, "not_found", "Research job not found.")
    return job


def _load_job(
    state: WebState, job_id: str, *, own: bool = False
) -> tuple[ResearchJob, dict[str, Any]]:
    with state.db.session() as session:
        job = find_job(session, job_id)
        return job, job_out(session, job, own=own)


def _resume_after(after: int, last_event_id: str | None) -> int:
    """The event id a stream continues after; a ``Last-Event-ID`` that is no id is ignored."""
    if last_event_id and last_event_id.isdecimal() and len(last_event_id) <= 10:
        after = max(after, int(last_event_id))
    return min(after, _MAX_EVENT_ID)


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].rstrip("-") or "research"


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #
health_router = APIRouter(prefix="/api/health", tags=["health"])


@health_router.get("", response_model=HealthOut, summary="Liveness probe")
def health() -> HealthOut:
    return HealthOut(status="ok", version=__version__)


@health_router.get(
    "/ready",
    response_model=ReadinessOut,
    summary="Readiness probe",
    responses={503: {"model": ReadinessOut}},
)
def readiness(request: Request, response: Response) -> ReadinessOut:
    state = get_state(request)
    checks = [
        ReadinessCheck(
            name="database",
            ok=state.db.ping(),
            detail=f"{state.db.dialect} ({state.db.persistence})",
        ),
        ReadinessCheck(
            name="configuration",
            ok=state.config is not None,
            detail="ok" if state.config is not None else (state.config_error or "invalid"),
        ),
        ReadinessCheck(
            name="job_runner",
            ok=state.jobs.healthy,
            detail="running" if state.jobs.healthy else "stopped",
        ),
    ]
    if state.config is not None:
        models = available_models(state.config, state.settings)
        default_model = next((m.id for m in models if m.default), "")
        probe = state.provider_health.check(state.config, default_model)
        checks.append(ReadinessCheck(name=probe.name, ok=probe.ok, detail=probe.detail))
        searches = state.config.configured_search_providers
        checks.append(
            ReadinessCheck(
                name="search",
                ok=bool(searches),
                detail=f"configured: {', '.join(searches)} (not probed to save quota)",
            )
        )
    services = [
        ServiceOut(**{**asdict(known), "seconds_ago": int(known.seconds_ago)})
        for known in HISTORY.states()
    ]
    critical = {"database", "configuration", "job_runner"}
    if all(c.ok for c in checks if c.name in critical):
        well = all(c.ok for c in checks) and not any(s.failing for s in services)
        status = "ready" if well else "degraded"
    else:
        status = "unavailable"
        response.status_code = 503
    return ReadinessOut(status=status, version=__version__, checks=checks, services=services)


# --------------------------------------------------------------------------- #
# Research API
# --------------------------------------------------------------------------- #
def route_errors(descriptions: dict[int, str]) -> dict[int | str, dict[str, Any]]:
    """The error answers of a route for the OpenAPI document; all use one envelope."""
    return {
        status: {"model": ErrorResponse, "description": description}
        for status, description in descriptions.items()
    }


router = APIRouter(
    prefix="/api/v1",
    tags=["research"],
    responses=route_errors({429: "Rate limit or quota exceeded"}),
)

# FastAPI describes 422 with a schema of its own wherever a route has a parameter.
_JOB_ERRORS = {404: "Job not found", 422: "Invalid parameter"}


@router.get("/meta", response_model=MetaOut, summary="Public configuration for clients")
def meta(request: Request) -> MetaOut:
    state = get_state(request)
    settings = state.settings
    config = state.config
    return MetaOut(
        version=__version__,
        repository_url=settings.repository_url,
        agents=[
            AgentOut(
                stage=agent.stage.value, name=agent.name, task=agent.task, optional=agent.optional
            )
            for agent in AGENTS
        ],
        models=available_models(config, settings),
        search_providers=list(config.configured_search_providers) if config else [],
        depths=list(Depth),
        depth_limits=[
            DepthOut(
                id=Depth(name),
                questions=limits.questions,
                pages=limits.most_pages,
                papers=limits.papers if config and config.openalex_api_key else 0,
            )
            for name, limits in LIMITS.items()
        ],
        report_styles=list(ReportStyle),
        limits=LimitsOut(
            max_topic_chars=settings.max_topic_chars,
            max_instructions_chars=settings.max_instructions_chars,
            jobs_per_ip_per_hour=settings.jobs_per_ip_per_hour,
            jobs_per_ip_per_day=settings.jobs_per_ip_per_day,
            global_jobs_per_day=settings.global_jobs_per_day,
            plans_per_ip_per_hour=settings.plans_per_ip_per_hour,
            job_timeout_seconds=settings.job_timeout_seconds,
            max_concurrent_jobs=settings.max_concurrent_jobs,
        ),
        persistence=state.db.persistence,
        api_docs=settings.enable_api_docs,
    )


@router.get("/usage", response_model=UsageOut, summary="The caller's remaining quota")
def usage(request: Request) -> UsageOut:
    state = get_state(request)
    client = client_hash(request, state)
    now = repo.utcnow()
    day_ago = now - timedelta(days=1)
    with state.db.session() as session:
        return UsageOut(
            jobs_this_hour=repo.count_created(session, now - timedelta(hours=1), client),
            jobs_per_ip_per_hour=state.settings.jobs_per_ip_per_hour,
            jobs_today=repo.count_created(session, day_ago, client),
            jobs_per_ip_per_day=state.settings.jobs_per_ip_per_day,
            global_jobs_today=repo.count_created(session, day_ago),
            global_jobs_per_day=state.settings.global_jobs_per_day,
            active_jobs=repo.count_status(session, [JobStatus.RUNNING.value]),
            max_concurrent_jobs=state.settings.max_concurrent_jobs,
            queued_jobs=repo.count_status(session, [JobStatus.QUEUED.value]),
            max_queued_jobs=state.settings.max_queued_jobs,
        )


def clean_topic(given: str, settings: WebSettings) -> str:
    topic = sanitize_user_text(given, settings.max_topic_chars + 1)
    if len(topic) < 3:
        raise ApiError(422, "invalid_topic", "Please enter a topic of at least 3 characters.")
    if len(topic) > settings.max_topic_chars:
        raise ApiError(
            422,
            "topic_too_long",
            f"Topics are limited to {settings.max_topic_chars} characters.",
        )
    return topic


def clean_instructions(given: str | None, settings: WebSettings) -> str | None:
    instructions = sanitize_user_text(given, settings.max_instructions_chars + 1)
    if len(instructions) > settings.max_instructions_chars:
        raise ApiError(
            422,
            "instructions_too_long",
            f"Instructions are limited to {settings.max_instructions_chars} characters.",
        )
    return instructions or None


def _check_plan(plan: PlanIO, team: TeamIO | None, depth: Depth) -> None:
    """Refuse a plan that the run could only carry out in part."""
    most = LIMITS[depth.value].questions
    if len(plan.questions) > most:
        raise ApiError(
            422, "too_many_questions", f"A {depth.value} run works on up to {most} questions."
        )
    names = {researcher.name for researcher in team.researchers} if team else set()
    if any(question.asked_by and question.asked_by not in names for question in plan.questions):
        raise ApiError(
            422, "unknown_researcher", "A question belongs to a Researcher who is not in the team."
        )


def _validate_request(
    body: ResearchCreate, state: WebState, config: AppConfig, access: WorkspaceAccess
) -> dict[str, Any]:
    settings = state.settings
    topic = clean_topic(body.topic, settings)
    instructions = clean_instructions(body.instructions, settings)
    if body.plan:
        _check_plan(body.plan, body.team, body.depth)
    earlier = bool(body.continues or (body.team and body.team.memory))
    if earlier and not access.given:
        raise ApiError(
            401, "workspace_required", "Building on earlier runs needs the key of their workspace."
        )
    if body.continues and not body.plan:
        raise ApiError(422, "plan_required", "Please say which further questions to research.")
    plan = body.plan.model_dump(mode="json") if body.plan else None
    changed = body.team is not None and not body.team.is_standard
    team = body.team.model_dump(mode="json") if body.team and changed else None
    models = available_models(config, settings)
    model = body.model or next(m.id for m in models if m.default)
    if model not in {m.id for m in models}:
        raise ApiError(422, "invalid_model", "That model is not available on this server.")
    normalized = {
        # A report of an earlier version is not what this one would answer.
        "version": __version__,
        "topic": topic.lower(),
        "instructions": (instructions or "").lower(),
        "depth": body.depth.value,
        "report_style": body.report_style.value,
        "model": model,
        "plan": plan,
        "team": team,
    }
    if earlier:
        # It rests on runs of this workspace, so no other one may get a copy of it.
        normalized["earlier"] = {"workspace": access.key_hash, "continues": body.continues}
    return {
        "topic": topic,
        "instructions": instructions,
        "depth": body.depth.value,
        "report_style": body.report_style.value,
        "model": model,
        "plan": plan,
        "team": team,
        "cache_key": sha256(json.dumps(normalized, sort_keys=True)),
    }


def _run_to_continue(session: Session, workspace_id: str | None, run_id: str) -> dict[str, Any]:
    """What a new run takes over from a finished one of its workspace, as it is now."""
    run = store.find_run(session, workspace_id, run_id) if workspace_id else None
    if run is None:
        raise ApiError(404, "not_found", "There is no such run in your workspace.")
    if run.status in repo.ACTIVE_STATUSES:
        raise ApiError(409, "not_ready", "That run is still at work. Wait until it has finished.")
    row = repo.get_result(session, run.id)
    if row is None or run.finished_at is None:
        raise ApiError(409, "not_ready", f"That run {run.status}, so there is no report to go on.")
    evidence = row.payload.get("evidence")
    if not evidence:
        raise ApiError(
            409,
            "no_evidence",
            "That report is from before version 3, which did not keep what it rests on. "
            "Start a new run instead.",
        )
    day = repo.utc(run.finished_at).date().isoformat()
    return {
        "continues": {"id": run.id, "topic": run.topic, "finished_on": day},
        "kept": evidence,
    }


def _check_quotas(session: Session, client: str, settings: WebSettings, now: datetime) -> None:
    """Raise if one more job would exceed a quota or the queue, counted from the database."""
    hour_ago, day_ago = now - timedelta(hours=1), now - timedelta(days=1)
    if repo.count_created(session, hour_ago, client) >= settings.jobs_per_ip_per_hour:
        raise ApiError(
            429,
            "hourly_limit",
            f"You can start {settings.jobs_per_ip_per_hour} research runs per hour. "
            "Please try again later.",
            retry_after=3600,
        )
    if repo.count_created(session, day_ago, client) >= settings.jobs_per_ip_per_day:
        raise ApiError(
            429,
            "daily_limit",
            f"You have reached the daily limit of {settings.jobs_per_ip_per_day} research "
            "runs. This keeps the free service available for everyone.",
            retry_after=86400,
        )
    if repo.count_created(session, day_ago) >= settings.global_jobs_per_day:
        raise ApiError(
            429,
            "global_daily_limit",
            "This free instance has reached its daily research capacity. "
            "Please try again tomorrow, or self-host it with your own free API keys.",
            retry_after=3600,
        )
    _check_queue(session, settings)


def _check_queue(session: Session, settings: WebSettings) -> None:
    if repo.count_status(session, [JobStatus.QUEUED.value]) >= settings.max_queued_jobs:
        raise ApiError(
            503,
            "server_busy",
            "The research queue is full right now. Please try again in a few minutes.",
            retry_after=120,
        )


@router.post(
    "/research",
    status_code=202,
    response_model=JobCreated,
    summary="Submit a research job",
    responses={
        200: {"model": JobCreated, "description": "Existing or cached job returned"},
        **route_errors(
            {
                401: "The request needs the key of a workspace",
                404: "No such project or run in the workspace",
                409: "The run to continue has no findings (yet)",
                413: "Request body too large",
                422: "Invalid request",
                503: "Server busy or not configured",
            }
        ),
    },
)
def create_research(
    body: ResearchCreate,
    request: Request,
    response: Response,
    access: OptionalWorkspace,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JobCreated:
    state = get_state(request)
    config = state.require_config()
    settings = state.settings
    fields = _validate_request(body, state, config, access)
    client = access.client
    if body.project_id and not access.given:
        raise ApiError(401, "workspace_required", "A project needs the key of its workspace.")
    if idempotency_key is not None and not _IDEMPOTENCY_KEY.match(idempotency_key):
        raise ApiError(422, "invalid_idempotency_key", "Idempotency-Key has an invalid format.")
    now = repo.utcnow()

    with state.jobs.create_lock, state.db.session() as session:
        workspace = access.find(session)
        workspace_id = workspace.id if workspace else None
        if body.project_id and not (
            workspace and store.get_project(session, workspace.id, body.project_id)
        ):
            raise ApiError(404, "not_found", "Project not found.")
        # The same client retried the same request (network retry, double click).
        existing = (
            repo.find_idempotent(
                session, client, idempotency_key, now - timedelta(days=1), workspace_id
            )
            if idempotency_key
            else None
        ) or repo.find_active_duplicate(session, client, fields["cache_key"], workspace_id)
        if existing is not None:
            response.status_code = 200
            return JobCreated(**job_out(session, existing, own=True))

        if body.continues:
            fields |= _run_to_continue(session, workspace_id, body.continues)
        owner_token = secrets.token_urlsafe(24)
        own = {
            "id": secrets.token_hex(16),
            "owner_token_hash": sha256(owner_token),
            "client_hash": client,
            "idempotency_key": idempotency_key,
            "project_id": body.project_id,
            "expires_at": state.jobs.expires_at(in_workspace=access.given),
        }
        # An identical request was answered recently: reuse it, spend no quota.
        if settings.result_cache_ttl_hours > 0:
            cached = repo.find_cached(
                session, fields["cache_key"], now - timedelta(hours=settings.result_cache_ttl_hours)
            )
            if cached is not None:
                response.status_code = 200
                if not access.given or (workspace_id and cached.workspace_id == workspace_id):
                    return JobCreated(**job_out(session, cached, cached=True, own=access.given))
                # A workspace gets a copy that it can keep or delete.
                own["workspace_id"] = access.open(session, settings).id
                copy = store.copy_run(session, cached, **own)
                return JobCreated(**job_out(session, copy), owner_token=owner_token)

        _check_quotas(session, client, settings, now)
        if access.given:
            own["workspace_id"] = access.open(session, settings).id
        job = repo.create_job(session, **own, **fields)
        repo.add_event(session, job.id, "queued", None, "Research job queued", {})
        payload = job_out(session, job, own=True)

    state.jobs.submit(payload["id"])
    response.headers["Location"] = f"/api/v1/research/{payload['id']}"
    return JobCreated(**payload, owner_token=owner_token)


@router.get(
    "/research/{job_id}",
    response_model=JobDetail,
    summary="Job details, including the result once finished",
    responses=route_errors(_JOB_ERRORS),
)
def get_research(job_id: str, request: Request, access: OptionalWorkspace) -> JobDetail:
    with get_state(request).db.session() as session:
        job = find_job(session, job_id)
        row = repo.get_result(session, job_id) if job.status == JobStatus.SUCCEEDED.value else None
        own = access.may_manage(session, job, None)
        return JobDetail(
            **job_out(session, job, own=own),
            result=_result_out(job, row) if row else None,
            own=OwnRun(
                project_id=job.project_id,
                pinned=job.pinned,
                expires_at=None if job.pinned else repo.utc(job.expires_at),
            )
            if own
            else None,
        )


@router.get(
    "/research/{job_id}/status",
    response_model=JobOut,
    summary="Lightweight job status for polling",
    responses=route_errors(_JOB_ERRORS),
)
def get_status(job_id: str, request: Request, access: OptionalWorkspace) -> JobOut:
    with get_state(request).db.session() as session:
        job = find_job(session, job_id)
        return JobOut(**job_out(session, job, own=access.may_manage(session, job, None)))


@router.get(
    "/research/{job_id}/result",
    response_model=ResultOut,
    summary="Final result",
    responses=route_errors({**_JOB_ERRORS, 409: "Job has not succeeded (yet)"}),
)
def get_result(job_id: str, request: Request) -> ResultOut:
    state = get_state(request)
    job, out = _load_job(state, job_id)
    with state.db.session() as session:
        row = repo.get_result(session, job_id) if out["result_available"] else None
    if row is None:
        raise ApiError(409, "not_ready", f"The job is {job.status}; no result is available.")
    return _result_out(job, row)


@router.post(
    "/research/{job_id}/cancel",
    status_code=202,
    response_model=JobOut,
    summary="Cancel a queued or running job",
    responses=route_errors(
        {**_JOB_ERRORS, 403: "Missing/invalid owner token", 409: "Job already finished"}
    ),
)
def cancel_research(
    job_id: str,
    request: Request,
    access: OptionalWorkspace,
    owner_token: str | None = Header(default=None, alias="X-Owner-Token"),
) -> JobOut:
    state = get_state(request)
    with state.db.session() as session:
        job = find_job(session, job_id)
        if not access.may_manage(session, job, owner_token):
            raise ApiError(403, "forbidden", "Only the creator of this job can cancel it.")
    if JobStatus(job.status).is_terminal:
        raise ApiError(409, "already_finished", f"The job already {job.status}.")
    state.jobs.cancel(job_id)
    _, out = _load_job(state, job_id, own=True)
    return JobOut(**out)


@router.post(
    "/research/{job_id}/resume",
    status_code=202,
    response_model=JobOut,
    summary="Go on with a run that failed or was cancelled",
    responses=route_errors(
        {
            **_JOB_ERRORS,
            403: "Not the caller's run",
            409: "The run cannot go on",
            503: "Server busy or not configured",
        }
    ),
)
def resume_research(
    job_id: str,
    request: Request,
    access: OptionalWorkspace,
    owner_token: str | None = Header(default=None, alias="X-Owner-Token"),
) -> JobOut:
    state = get_state(request)
    state.require_config()
    with state.jobs.create_lock, state.db.session() as session:
        job = find_job(session, job_id)
        if not access.may_manage(session, job, owner_token):
            raise ApiError(403, "forbidden", "Only the creator of this run can resume it.")
        if not repo.can_resume(job):
            raise ApiError(409, "not_resumable", "This run cannot go on. Start a new one.")
        _check_queue(session, state.settings)
        repo.resume_job(session, job, "The run goes on where it stopped")
        out = JobOut(**job_out(session, job, own=True))
    state.jobs.submit(job_id)
    return out


@router.get(
    "/research/{job_id}/download",
    summary="Download the report (Markdown or JSON) or its sources (BibTeX)",
    responses=route_errors({**_JOB_ERRORS, 409: "Job has not succeeded (yet)"}),
)
def download(
    job_id: str,
    request: Request,
    format: str = Query("md", pattern="^(md|json|bib)$"),
) -> Response:
    result = get_result(job_id, request)
    name = f"research-{_slug(result.topic)}-{job_id[:8]}"
    if format == "bib":
        return Response(
            write_bibtex(_cited_pages(result), accessed=result.created_at.date().isoformat()),
            media_type="application/x-bibtex; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}.bib"'},
        )
    if format == "json":
        return Response(
            result.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{name}.json"'},
        )
    return Response(
        result.document_markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.md"'},
    )


def _cited_pages(result: ResultOut) -> list[dict[str, Any]]:
    """The pages that a report links to, in the order of their numbers."""
    if result.evidence is None:  # made before version 3
        cited = {normalize_url(url) for url in result.citation_check.matched}
        return [page.model_dump() for page in result.sources if normalize_url(page.url) in cited]
    numbered = [page for page in result.evidence.sources if page.number is not None]
    return [page.model_dump() for page in sorted(numbered, key=lambda page: page.number or 0)]


def _event_out(row: JobEvent) -> EventOut:
    return EventOut(
        id=row.id,
        type=row.type,
        stage=row.stage,
        message=row.message,
        data=row.data or {},
        timestamp=repo.utc(row.created_at),
    )


@router.get(
    "/research/{job_id}/log",
    response_model=list[EventOut],
    summary="Everything that happened in the run so far",
    responses=route_errors(_JOB_ERRORS),
)
def get_log(
    job_id: str,
    request: Request,
    after: int = Query(0, ge=0, le=_MAX_EVENT_ID, description="Only events with a larger id"),
) -> list[EventOut]:
    with get_state(request).db.session() as session:
        find_job(session, job_id)
        return [_event_out(row) for row in repo.list_events(session, job_id, after, limit=1000)]


def read_news(db: Database, job_id: str, after: int) -> News:
    """What a live stream shows next. A run that was deleted counts as over."""
    with db.session() as session:
        job = repo.get_job(session, job_id)
        rows = repo.list_events(session, job_id, after)
        status = job.status if job else JobStatus.FAILED.value
        return News([(row.id, _event_out(row).model_dump_json()) for row in rows], status)


class _CountedStream(StreamingResponse):
    """A stream that holds one of the visitor's places until the response is over.

    The place is given back here and not by the generator: if the visitor leaves before
    the first byte, the generator never starts, and neither would its ``finally``.
    """

    def __init__(
        self, content: AsyncIterator[str], *, headers: dict[str, str], on_close: Callable[[], None]
    ) -> None:
        super().__init__(content, media_type="text/event-stream", headers=headers)
        self._on_close = on_close

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._on_close()


@router.get(
    "/research/{job_id}/events",
    summary="Live progress stream (Server-Sent Events)",
    response_class=StreamingResponse,
    responses={
        **route_errors(_JOB_ERRORS),
        200: {"content": {"text/event-stream": {}}, "description": "SSE stream"},
    },
)
async def stream_events(
    job_id: str,
    request: Request,
    after: int = Query(0, ge=0, description="Only send events with a larger id"),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    state = get_state(request)
    await run_in_threadpool(_load_job, state, job_id)  # 404 for unknown jobs
    cursor = _resume_after(after, last_event_id)
    client = client_hash(request, state)
    if not state.streams.acquire(client):
        raise ApiError(429, "too_many_streams", "Too many open progress streams.", retry_after=30)

    async def generate() -> AsyncIterator[str]:
        nonlocal cursor
        deadline = time.monotonic() + state.settings.job_timeout_seconds + 300
        last_sent = time.monotonic()
        yield "retry: 3000\n\n"
        with state.live.follow(job_id, cursor):
            while time.monotonic() < deadline:
                if await request.is_disconnected():
                    break
                events, status = await state.live.news(job_id, cursor)
                for cursor, event in events:
                    yield f"id: {cursor}\ndata: {event}\n\n"
                    last_sent = time.monotonic()
                if not events and JobStatus(status).is_terminal:
                    yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
                    break
                if time.monotonic() - last_sent > _SSE_HEARTBEAT_SECONDS:
                    yield ": keep-alive\n\n"
                    last_sent = time.monotonic()
                await asyncio.sleep(POLL_SECONDS)

    return _CountedStream(
        generate(),
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        on_close=lambda: state.streams.release(client),
    )


__all__ = ["health_router", "router"]
