"""HTTP routes for what a workspace knows across its runs (see :mod:`.insights`).

* ``GET /sources``     — the pages its runs read, each with the reports that cite it
* ``GET /analytics``   — its runs, agents, models and checks in figures
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Request

from ..retrieval import SourceKind
from . import insights
from . import repository as repo
from .routes import route_errors
from .schemas import AnalyticsOut, LibrarySource, SourceLibrary, SourceUse
from .state import RequiredWorkspace, get_state

router = APIRouter(
    prefix="/api/v1",
    tags=["workspace"],
    responses=route_errors(
        {
            401: "No valid workspace key",
            422: "Invalid parameter",
            429: "Rate limit or quota exceeded",
        }
    ),
)


def _source_out(page: insights.UsedPage) -> LibrarySource:
    latest = page.latest
    return LibrarySource(
        url=latest.url,
        title=latest.title,
        kind=latest.kind,
        published=latest.published,
        statements=page.statements,
        last_used=page.last_used,
        problem=latest.problem,
        runs=[
            SourceUse(
                job_id=job.id,
                topic=job.topic,
                number=source.number,
                statements=source.statements,
            )
            for source, job in page.uses
        ],
    )


@router.get("/sources", response_model=SourceLibrary, summary="The pages its runs read")
def list_sources(
    request: Request,
    access: RequiredWorkspace,
    q: Annotated[str, Query(max_length=200, description="Text in the title or address")] = "",
    kind: SourceKind | None = None,
    project: Annotated[
        str | None, Query(max_length=32, description="Id of a project, or `none`")
    ] = None,
    cited: Annotated[bool, Query(description="Only pages that a report cites")] = False,
    order: Annotated[
        insights.SourceOrder, Query(description="`used`: most statements first")
    ] = "recent",
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> SourceLibrary:
    wanted = insights.SourceFilter(
        search=q.strip(),
        kind=kind.value if kind else None,
        project_id="" if project == "none" else project,
        cited=cited,
    )
    with get_state(request).db.session() as session:
        workspace = access.find(session)
        if workspace is None:
            return SourceLibrary(sources=[], total=0, kinds={})
        pages, total, kinds = insights.list_sources(
            session, workspace.id, wanted, order=order, offset=offset, limit=limit
        )
        return SourceLibrary(
            sources=[_source_out(page) for page in pages], total=total, kinds=kinds
        )


@router.get("/analytics", response_model=AnalyticsOut, summary="Its runs in figures")
def get_analytics(
    request: Request,
    access: RequiredWorkspace,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> AnalyticsOut:
    state = get_state(request)
    with state.db.session() as session:
        workspace = access.find(session)
        found = insights.figures(
            session,
            workspace.id if workspace else "",
            repo.utcnow() - timedelta(days=days),
            state.settings.model_prices,
        )
        return AnalyticsOut(days=days, **found)
