"""HTTP routes for a workspace, its projects and the runs it keeps.

All of them need ``X-Workspace-Key`` (see :mod:`.state`):

* ``GET    /workspace``         — what it holds, and the limits that apply
* ``DELETE /workspace``         — delete it with everything in it
* ``POST   /workspace/claim``   — take over runs that were started without one
* ``GET    /research``          — its runs, searched and filtered
* ``PATCH  /research/{id}``     — pin a run or move it to a project
* ``DELETE /research/{id}``     — delete a run (its owner token works too)
* ``GET    /projects``, ``POST /projects``
* ``PATCH  /projects/{id}``, ``DELETE /projects/{id}``
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response
from sqlalchemy.orm import Session

from ..text import sanitize_user_text
from . import repository as repo
from . import workspaces as store
from .models import Project, ResearchJob, Workspace
from .routes import available_models, find_job, job_out, route_errors
from .schemas import (
    ClaimOut,
    Depth,
    JobStatus,
    ProjectChange,
    ProjectIn,
    ProjectOut,
    ReportStyle,
    RunChange,
    RunClaim,
    RunList,
    RunOut,
    RunStats,
    WorkspaceOut,
)
from .state import (
    ApiError,
    OptionalWorkspace,
    RequiredWorkspace,
    WebState,
    WorkspaceAccess,
    get_state,
    sha256,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["workspace"],
    # FastAPI describes 422 with a schema of its own wherever a route has a parameter.
    responses=route_errors(
        {
            401: "No valid workspace key",
            422: "Invalid parameter",
            429: "Rate limit or quota exceeded",
        }
    ),
)

_NO_PROJECT = ApiError(404, "not_found", "Project not found.")
_NO_RUN = ApiError(404, "not_found", "Research job not found.")


def _existing(session: Session, access: WorkspaceAccess, missing: ApiError) -> Workspace:
    """The caller's workspace for a request about something in it."""
    workspace = access.find(session)
    if workspace is None:
        raise missing
    return workspace


def _stop(state: WebState, job_ids: list[str]) -> None:
    """End deleted runs that are still at work, and remove those that had not started."""
    for job_id in job_ids:
        state.jobs.cancel(job_id)
    if job_ids:
        state.jobs.cleanup()


# --------------------------------------------------------------------------- #
# Workspace
# --------------------------------------------------------------------------- #
@router.get("/workspace", response_model=WorkspaceOut, summary="What the workspace holds")
def get_workspace(request: Request, access: RequiredWorkspace) -> WorkspaceOut:
    settings = get_state(request).settings
    out = WorkspaceOut(
        exists=False,
        max_projects=settings.max_projects,
        max_pinned_runs=settings.max_pinned_runs,
        run_retention_days=settings.workspace_retention_days,
        idle_days=settings.workspace_idle_days,
    )
    with get_state(request).db.session() as session:
        workspace = access.find(session)
        if workspace is not None:
            out.exists = True
            out.created_at = repo.utc(workspace.created_at)
            out.projects = store.count_projects(session, workspace.id)
            out.runs = store.count_runs(session, workspace.id)
            out.pinned_runs = store.count_pinned(session, workspace.id)
    return out


@router.delete("/workspace", status_code=204, summary="Delete the workspace and all it holds")
def delete_workspace(request: Request, access: RequiredWorkspace) -> Response:
    state = get_state(request)
    with state.jobs.create_lock, state.db.session() as session:
        workspace = access.find(session)
        active = store.delete_workspace(session, workspace.id) if workspace else []
    _stop(state, active)
    return Response(status_code=204)


@router.post(
    "/workspace/claim",
    response_model=ClaimOut,
    summary="Take over runs that were started without a workspace",
)
def claim_runs(body: RunClaim, request: Request, access: RequiredWorkspace) -> ClaimOut:
    state = get_state(request)
    tokens = {run.id: sha256(run.owner_token) for run in body.runs}
    if not tokens:
        return ClaimOut(claimed=[])
    with state.jobs.create_lock, state.db.session() as session:
        workspace = access.open(session, state.settings)
        expires_at = state.jobs.expires_at(in_workspace=True)
        return ClaimOut(claimed=store.claim_runs(session, workspace.id, tokens, expires_at))


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
def _run_out(session: Session, job: ResearchJob) -> RunOut:
    return RunOut(
        **job_out(session, job, own=True),
        project_id=job.project_id,
        pinned=job.pinned,
        expires_at=None if job.pinned else repo.utc(job.expires_at),
        stats=RunStats(**job.stats) if job.stats else None,
    )


@router.get("/research", response_model=RunList, summary="The runs of the workspace")
def list_runs(
    request: Request,
    access: RequiredWorkspace,
    q: Annotated[str, Query(max_length=200, description="Text in the topic")] = "",
    status: Annotated[list[JobStatus] | None, Query(description="Repeat it for several")] = None,
    project: Annotated[
        str | None, Query(max_length=32, description="Id of a project, or `none`")
    ] = None,
    pinned: bool | None = None,
    after: Annotated[str | None, Query(max_length=32, description="`next` of a page")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> RunList:
    wanted = store.RunFilter(
        search=q.strip(),
        statuses=[item.value for item in status or ()],
        project_id="" if project == "none" else project,
        pinned=pinned,
    )
    with get_state(request).db.session() as session:
        workspace = access.find(session)
        if workspace is None:
            return RunList(runs=[], total=0, next=None)
        # One more than asked for shows whether there is another page.
        jobs, total = store.list_runs(session, workspace.id, wanted, after=after, limit=limit + 1)
        return RunList(
            runs=[_run_out(session, job) for job in jobs[:limit]],
            total=total,
            next=jobs[limit - 1].id if len(jobs) > limit else None,
        )


@router.patch(
    "/research/{job_id}",
    response_model=RunOut,
    summary="Pin a run or move it to a project",
    responses=route_errors({404: "Job not found", 409: "Too many pinned runs"}),
)
def change_run(job_id: str, body: RunChange, request: Request, access: RequiredWorkspace) -> RunOut:
    state = get_state(request)
    with state.db.session() as session:
        workspace = _existing(session, access, _NO_RUN)
        job = find_job(session, job_id)
        if job.workspace_id != workspace.id:
            raise _NO_RUN
        if "project_id" in body.model_fields_set:
            if body.project_id and not store.get_project(session, workspace.id, body.project_id):
                raise _NO_PROJECT
            job.project_id = body.project_id or None
        if body.pinned is not None and body.pinned != job.pinned:
            pinned = store.count_pinned(session, workspace.id)
            if body.pinned and pinned >= state.settings.max_pinned_runs:
                raise ApiError(
                    409,
                    "too_many_pinned",
                    f"A workspace can keep {state.settings.max_pinned_runs} pinned runs. "
                    "Unpin one first.",
                )
            job.pinned = body.pinned
            if not body.pinned:
                job.expires_at = state.jobs.expires_at(in_workspace=True)
        session.flush()
        return _run_out(session, job)


@router.delete(
    "/research/{job_id}",
    status_code=204,
    summary="Delete a run with its report and events",
    responses=route_errors({403: "Not the caller's run", 404: "Job not found"}),
)
def delete_run(
    job_id: str,
    request: Request,
    access: OptionalWorkspace,
    owner_token: Annotated[str | None, Header(alias="X-Owner-Token")] = None,
) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        job = find_job(session, job_id)
        if not access.may_manage(session, job, owner_token):
            raise ApiError(403, "forbidden", "Only the creator of this run can delete it.")
        active = store.delete_runs(session, [job])
    _stop(state, active)
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
def _project_out(project: Project, activity: store.ProjectActivity) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        objective=project.objective,
        instructions=project.instructions,
        depth=Depth(project.depth),
        report_style=ReportStyle(project.report_style),
        model=project.model,
        created_at=repo.utc(project.created_at),
        updated_at=repo.utc(project.updated_at),
        archived=project.archived_at is not None,
        runs=activity.runs,
        active_runs=activity.active,
        last_run_at=activity.last_run_at,
    )


def _project_fields(body: ProjectIn | ProjectChange, state: WebState) -> dict[str, Any]:
    """The fields that were sent, cleaned and checked."""
    settings = state.settings
    sent = body.model_dump(mode="json", exclude_unset=isinstance(body, ProjectChange))
    sent.pop("archived", None)
    for name in ("name", "objective", "instructions"):
        if name in sent:
            sent[name] = sanitize_user_text(sent[name], settings.max_request_bytes) or None
    if "name" in sent and not sent["name"]:
        raise ApiError(422, "invalid_name", "Please give the project a name.")
    longest = settings.max_instructions_chars
    if len(sent.get("instructions") or "") > longest:
        raise ApiError(
            422, "instructions_too_long", f"Instructions are limited to {longest} characters."
        )
    for name in ("depth", "report_style"):
        if name in sent and sent[name] is None:
            del sent[name]
    model = sent.get("model")
    if model and model not in {item.id for item in available_models(state.config, settings)}:
        raise ApiError(422, "invalid_model", "That model is not available on this server.")
    return sent


@router.get("/projects", response_model=list[ProjectOut], summary="The projects of the workspace")
def list_projects(request: Request, access: RequiredWorkspace) -> list[ProjectOut]:
    with get_state(request).db.session() as session:
        workspace = access.find(session)
        if workspace is None:
            return []
        return [_project_out(*found) for found in store.list_projects(session, workspace.id)]


@router.post(
    "/projects",
    status_code=201,
    response_model=ProjectOut,
    summary="Create a project",
    responses=route_errors({409: "Too many projects", 422: "Invalid project"}),
)
def create_project(body: ProjectIn, request: Request, access: RequiredWorkspace) -> ProjectOut:
    state = get_state(request)
    fields = _project_fields(body, state)
    with state.jobs.create_lock, state.db.session() as session:
        workspace = access.open(session, state.settings)
        if store.count_projects(session, workspace.id) >= state.settings.max_projects:
            raise ApiError(
                409,
                "too_many_projects",
                f"A workspace can hold {state.settings.max_projects} projects. Delete one first.",
            )
        project = store.create_project(session, workspace.id, **fields)
        return _project_out(project, store.ProjectActivity())


@router.patch(
    "/projects/{project_id}",
    response_model=ProjectOut,
    summary="Change or archive a project",
    responses=route_errors({404: "Project not found", 422: "Invalid project"}),
)
def change_project(
    project_id: str, body: ProjectChange, request: Request, access: RequiredWorkspace
) -> ProjectOut:
    state = get_state(request)
    fields = _project_fields(body, state)
    with state.db.session() as session:
        workspace = _existing(session, access, _NO_PROJECT)
        project = store.get_project(session, workspace.id, project_id)
        if project is None:
            raise _NO_PROJECT
        for name, value in fields.items():
            setattr(project, name, value)
        if body.archived is not None and body.archived != (project.archived_at is not None):
            project.archived_at = repo.utcnow() if body.archived else None
        project.updated_at = repo.utcnow()
        session.flush()
        return _project_out(project, store.project_activity(session, workspace.id, project.id))


@router.delete(
    "/projects/{project_id}",
    status_code=204,
    summary="Delete a project",
    responses=route_errors({404: "Project not found"}),
)
def delete_project(
    project_id: str,
    request: Request,
    access: RequiredWorkspace,
    with_runs: Annotated[
        bool, Query(description="Delete its runs too; otherwise they stay without a project")
    ] = False,
) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        workspace = _existing(session, access, _NO_PROJECT)
        if store.get_project(session, workspace.id, project_id) is None:
            raise _NO_PROJECT
        active = store.delete_project(session, workspace.id, project_id, with_runs=with_runs)
    _stop(state, active)
    return Response(status_code=204)
