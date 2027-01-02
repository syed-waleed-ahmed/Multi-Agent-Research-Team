"""What a workspace can learn from its runs: the pages they read, and their figures.

Everything here is counted from rows that the runs themselves left behind. A copy of a
recent report (``copied_from``) did no work of its own, so the figures leave it out.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any, Literal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from ..search import normalize_url
from ..verification import Outcome
from .models import ResearchJob, RunSource
from .repository import utc
from .schemas import JobStatus, StageStatus

SourceOrder = Literal["recent", "used"]


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
def save_sources(session: Session, job_id: str, evidence: Mapping[str, Any]) -> None:
    """Note the pages of a finished run and how many of its statements rest on each."""
    pages_of = {
        finding["id"]: {normalize_url(quote["url"]) for quote in finding["quotes"]}
        for finding in evidence.get("findings", ())
    }
    statements: Counter[str] = Counter()
    for statement in evidence.get("statements", ()):
        if statement["outcome"] != Outcome.REMOVED.value:
            found = (pages_of.get(number, set()) for number in statement["findings"])
            statements.update(set().union(*found))
    for page in evidence.get("sources", ()):
        address = normalize_url(page["url"])
        session.add(
            RunSource(
                job_id=job_id,
                address=address,
                url=page["url"],
                title=(page["title"] or page["url"])[:500],
                kind=page["kind"],
                published=(page["published"] or "")[:60] or None,
                number=page["number"],
                statements=statements[address],
                problem=page["problem"][:200],
            )
        )


@dataclass(frozen=True)
class SourceFilter:
    """What the list of sources is limited to."""

    search: str = ""
    kind: str | None = None
    #: An id; an empty text means the runs without a project.
    project_id: str | None = None
    cited: bool = False

    def conditions(self, workspace_id: str) -> list[ColumnElement[bool]]:
        found: list[ColumnElement[bool]] = [ResearchJob.workspace_id == workspace_id]
        if self.search:
            found.append(
                RunSource.title.icontains(self.search, autoescape=True)
                | RunSource.url.icontains(self.search, autoescape=True)
            )
        if self.project_id is not None:
            found.append(
                ResearchJob.project_id == self.project_id
                if self.project_id
                else ResearchJob.project_id.is_(None)
            )
        if self.cited:
            found.append(RunSource.number.is_not(None))
        return found


@dataclass(frozen=True)
class UsedPage:
    """One page with every run that read it or tried to, the latest first."""

    uses: list[tuple[RunSource, ResearchJob]]

    @property
    def latest(self) -> RunSource:
        return self.uses[0][0]

    @property
    def last_used(self) -> datetime:
        return utc(self.uses[0][1].created_at)

    @property
    def statements(self) -> int:
        return sum(source.statements for source, _ in self.uses)


def list_sources(
    session: Session,
    workspace_id: str,
    wanted: SourceFilter,
    *,
    order: SourceOrder = "recent",
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[UsedPage], int, dict[str, int]]:
    """The pages that match, how many there are, and how many of each kind.

    Runs that read the same page under addresses that differ only in details (``www.``,
    tracking parameters) share one entry. The kinds are counted without the kind filter, so
    that a reader sees what the other kinds would show.
    """
    conditions = wanted.conditions(workspace_id)
    kinds = {
        str(kind): int(count)
        for kind, count in session.execute(
            select(RunSource.kind, func.count(RunSource.address.distinct()))
            .join(ResearchJob, ResearchJob.id == RunSource.job_id)
            .where(RunSource.kind.is_not(None), *conditions)
            .group_by(RunSource.kind)
        )
    }
    if wanted.kind:
        conditions.append(RunSource.kind == wanted.kind)
    last_used, used = func.max(ResearchJob.created_at), func.sum(RunSource.statements)
    pages = (
        select(RunSource.address)
        .join(ResearchJob, ResearchJob.id == RunSource.job_id)
        .where(*conditions)
        .group_by(RunSource.address)
    )
    total = int(session.scalar(select(func.count()).select_from(pages.subquery())) or 0)
    ranking = (used.desc(), last_used.desc()) if order == "used" else (last_used.desc(),)
    addresses = session.scalars(
        pages.order_by(*ranking, RunSource.address).offset(offset).limit(limit)
    ).all()
    uses: dict[str, list[tuple[RunSource, ResearchJob]]] = {address: [] for address in addresses}
    rows = session.execute(
        select(RunSource, ResearchJob)
        .join(ResearchJob, ResearchJob.id == RunSource.job_id)
        .where(RunSource.address.in_(addresses), *conditions)
        .order_by(ResearchJob.created_at.desc(), RunSource.id)
    )
    for source, job in rows:
        uses[source.address].append((source, job))
    return [UsedPage(found) for found in uses.values()], total, kinds


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
#: US dollars per million input and output tokens, by model.
Prices = Mapping[str, tuple[float, float]]


def _seconds(stage: Mapping[str, Any]) -> float | None:
    """How long an agent worked, if that is known."""
    if stage["status"] != StageStatus.COMPLETED.value:
        return None
    if not stage.get("started_at") or not stage.get("finished_at"):
        return None
    started, finished = (
        datetime.fromisoformat(stage[name]) for name in ("started_at", "finished_at")
    )
    return (finished - started).total_seconds()


def _median(values: Sequence[float]) -> float | None:
    return round(median(values), 1) if values else None


def _requests(stage: Mapping[str, Any]) -> int:
    """Model requests, with those that a resumed run took from its journal."""
    if usage := stage.get("usage"):
        return sum(one["requests"] for one in usage)
    return int(stage.get("llm_calls", 0))


def _agents(runs: Iterable[ResearchJob]) -> list[dict[str, Any]]:
    """What each agent did; the agents are in the order in which they work.

    The times of a resumed run are left out: what it takes from its journal takes no time.
    """
    stages: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    times: dict[tuple[str, str], list[float]] = defaultdict(list)
    for run in runs:
        for stage in run.stages:
            # An agent that did nothing in this run keeps its place for the other runs.
            agent = stage["stage"], stage["agent"]
            found = stages.setdefault(agent, [])
            if stage.get("attempts"):
                found.append(stage)
                if not run.resumes and (took := _seconds(stage)) is not None:
                    times[agent].append(took)
    return [
        {
            "stage": stage,
            "name": name,
            "runs": len(found),
            "failed": sum(one["status"] == StageStatus.FAILED.value for one in found),
            "requests": sum(map(_requests, found)),
            "tokens": sum(one.get("tokens", 0) for one in found),
            "median_seconds": _median(times[stage, name]),
        }
        for (stage, name), found in stages.items()
        if found
    ]


def _models(runs: Iterable[ResearchJob], prices: Prices) -> list[dict[str, Any]]:
    """Requests and tokens by model, the most used one first."""
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    for run in runs:
        for stage in run.stages:
            for usage in stage.get("usage", ()):
                figures = {name: value for name, value in usage.items() if name != "model"}
                totals[usage["model"]].update(figures)
    found = []
    for model, total in totals.items():
        price = prices.get(model)
        cost = price and (total["prompt_tokens"] * price[0] + total["completion_tokens"] * price[1])
        found.append(
            {
                "model": model,
                **{
                    name: total[name]
                    for name in ("requests", "failed", "prompt_tokens", "completion_tokens")
                },
                "cost": None if cost is None else round(cost / 1_000_000, 6),
            }
        )
    return sorted(found, key=lambda one: one["requests"], reverse=True)


def _per_day(runs: Iterable[ResearchJob]) -> list[dict[str, Any]]:
    """Finished runs by the day (UTC) on which they started; days without any are left out."""
    days: dict[str, Counter[str]] = defaultdict(Counter)
    for run in runs:
        if JobStatus(run.status).is_terminal:
            days[utc(run.created_at).date().isoformat()][run.status] += 1
    return [{"date": day, **days[day]} for day in sorted(days)]


def figures(session: Session, workspace_id: str, since: datetime, prices: Prices) -> dict[str, Any]:
    """What the runs of a workspace did since then (see ``AnalyticsOut``)."""
    found = session.scalars(
        select(ResearchJob)
        .where(ResearchJob.workspace_id == workspace_id, ResearchJob.created_at >= since)
        .order_by(ResearchJob.created_at)
    ).all()
    runs = [run for run in found if run.copied_from is None]
    stats = [run.stats for run in runs if run.stats]
    statements: Counter[str] = Counter()
    for one in stats:
        statements.update(one["statements"])
    # Like the times of the agents: of runs without an interruption.
    durations = [run.stats["duration_seconds"] for run in runs if run.stats and not run.resumes]
    agents, models = _agents(runs), _models(runs, prices)
    costs = [model["cost"] for model in models]
    return {
        "runs": dict(Counter(run.status for run in runs)),
        "reused": len(found) - len(runs),
        "per_day": _per_day(runs),
        "errors": dict(Counter(run.error_code for run in runs if run.error_code)),
        "median_seconds": _median(durations),
        "slowest_seconds": max(durations, default=None),
        "tokens": sum(agent["tokens"] for agent in agents),
        "median_tokens": _median([one["tokens"] for one in stats if one["tokens"]]),
        "statements": dict(statements),
        "searches": sum(stage.get("searches", 0) for run in runs for stage in run.stages),
        **{
            name: sum(one[name] for one in stats)
            for name in ("pages_read", "pages_failed", "pages_cited")
        },
        "agents": agents,
        "models": models,
        "cost": round(sum(costs), 6) if costs and None not in costs else None,
    }
