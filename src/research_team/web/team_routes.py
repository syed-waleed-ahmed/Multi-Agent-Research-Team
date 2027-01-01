"""HTTP routes for shaping a run before it starts.

* ``POST /plan``   — the questions a run would work on; the run can then be given them
* ``GET  /team``   — the team that the run form of the workspace starts with
* ``PUT  /team``   — save it

A run only does what its own request says. The saved team is a default for the form, and the
server never applies it on its own.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Request
from sqlalchemy.orm import Session

from ..exceptions import RateLimitExceededError, ResearchTeamError
from ..logging_config import get_logger
from ..progress import RunControl
from ..workflow import ResearchOptions
from . import repository as repo
from .routes import clean_instructions, clean_topic, route_errors
from .schemas import PlanRequest
from .settings import WebSettings
from .state import ApiError, OptionalWorkspace, RequiredWorkspace, get_state
from .team_schemas import PlanIO, TeamIO

log = get_logger("web.team")

router = APIRouter(
    prefix="/api/v1",
    tags=["team"],
    responses=route_errors({429: "Rate limit or quota exceeded"}),
)

#: A visitor waits for the plan, so this is much shorter than the limit of a run.
_PLAN_TIMEOUT_SECONDS = 45


def _check_quota(session: Session, client: str, settings: WebSettings, now: datetime) -> None:
    hour_ago, day_ago = now - timedelta(hours=1), now - timedelta(days=1)
    if repo.count_previews(session, hour_ago, client) >= settings.plans_per_ip_per_hour:
        raise ApiError(
            429,
            "hourly_plan_limit",
            f"You can look at {settings.plans_per_ip_per_hour} plans per hour. You can still "
            "start the run; the Planner then works without a preview.",
            retry_after=3600,
        )
    if repo.count_previews(session, day_ago) >= settings.plans_per_day:
        raise ApiError(
            429,
            "global_plan_limit",
            "This free instance has shown as many plans as it can today. You can still start "
            "the run; the Planner then works without a preview.",
            retry_after=3600,
        )


@router.post(
    "/plan",
    response_model=PlanIO,
    summary="The questions a run would work on",
    responses=route_errors({422: "Invalid request", 503: "No plan right now, or not configured"}),
)
def preview_plan(body: PlanRequest, request: Request, access: OptionalWorkspace) -> PlanIO:
    state = get_state(request)
    config = state.require_config()
    topic = clean_topic(body.topic, state.settings)
    options = ResearchOptions(
        depth=body.depth.value,
        instructions=clean_instructions(body.instructions, state.settings),
        team=(body.team or TeamIO()).to_engine(),
    )
    with state.jobs.create_lock, state.db.session() as session:
        now = repo.utcnow()
        _check_quota(session, access.client, state.settings, now)
        repo.add_preview(session, access.client, now)
    try:
        plan = state.planner(topic, config, options, control=RunControl(_PLAN_TIMEOUT_SECONDS))
    except ResearchTeamError as exc:
        log.warning("No plan: %s", exc)
        busy = isinstance(exc, RateLimitExceededError)
        raise ApiError(
            503,
            "rate_limited" if busy else "plan_failed",
            "The Planner gave no answer in time. Try again, or start the run without a preview.",
            retry_after=60,
        ) from exc
    return PlanIO.of(plan)


_WORKSPACE_ERRORS = {401: "No valid workspace key", 422: "Invalid parameter"}


@router.get(
    "/team",
    response_model=TeamIO,
    summary="The saved team of the workspace",
    responses=route_errors(_WORKSPACE_ERRORS),
)
def get_team(request: Request, access: RequiredWorkspace) -> TeamIO:
    with get_state(request).db.session() as session:
        workspace = access.find(session)
        return TeamIO(**(workspace.team or {})) if workspace else TeamIO()


@router.put(
    "/team",
    response_model=TeamIO,
    summary="Save the team of the workspace",
    responses=route_errors(_WORKSPACE_ERRORS),
)
def save_team(body: TeamIO, request: Request, access: RequiredWorkspace) -> TeamIO:
    state = get_state(request)
    with state.jobs.create_lock, state.db.session() as session:
        workspace = access.open(session, state.settings)
        workspace.team = None if body.is_standard else body.model_dump(mode="json")
    return body
