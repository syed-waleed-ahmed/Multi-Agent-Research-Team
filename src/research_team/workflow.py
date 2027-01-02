"""The engine's entry point: one topic in, one checked report with its evidence out.

:func:`run_research_workflow` is what the CLI, the web app and the evaluation call. It
runs the pipeline and puts together what a caller needs; see :mod:`research_team.pipeline`
for the steps and :mod:`research_team.assembly` for the text around the report.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .assembly import (
    Bibliography,
    earlier_pages,
    evidence_data,
    insert_example,
    source_list,
    write_evidence,
    write_example,
    write_methodology,
    write_open_questions,
)
from .config import AppConfig, get_config
from .earlier import EarlierRun, KnownFinding
from .journal import Journal
from .logging_config import get_logger
from .pipeline import LIMITS, Research, ResearchRun
from .progress import EventType, ProgressCallback, ProgressEvent, RunControl, emit
from .report import (
    DEFAULT_MAX_REPORT_CHARS,
    CitationCheck,
    assemble_document,
    build_sources_section,
    check_citations,
    enforce_max_length,
)
from .roles import REPORT_OUTLINES, Plan
from .search import SearchResult, clean_text, normalize_url
from .team import TeamSettings
from .text import sanitize_user_text

log = get_logger("workflow")

DEPTHS = tuple(LIMITS)
REPORT_STYLES = tuple(REPORT_OUTLINES)


@dataclass(frozen=True)
class ResearchOptions:
    """Per-run options (validated in :func:`run_research_workflow`)."""

    depth: str = "standard"
    report_style: str = "technical_report"
    instructions: str | None = None
    #: Model override for the primary provider (``None`` = configured default).
    model: str | None = None
    #: The questions to answer; ``None`` leaves them to the Planner.
    plan: Plan | None = None
    team: TeamSettings = field(default_factory=TeamSettings)
    #: A finished run whose findings are kept; ``plan`` then holds the further questions.
    continues: EarlierRun | None = None
    #: Findings of earlier runs to offer to the questions if ``team.memory`` is on.
    memory: Sequence[KnownFinding] = ()

    def validate(self) -> None:
        if self.depth not in DEPTHS:
            raise ValueError(f"depth must be one of {', '.join(DEPTHS)}.")
        if self.report_style not in REPORT_STYLES:
            raise ValueError(f"report_style must be one of {', '.join(REPORT_STYLES)}.")
        if self.continues is not None and self.plan is None:
            raise ValueError("a run that continues another one needs a plan with its questions.")


@dataclass(frozen=True)
class ResearchResult:
    """What a run produced."""

    topic: str
    #: The report with its references.
    report: str
    model: str
    duration_seconds: float
    token_usage: dict[str, Any] = field(default_factory=dict)
    provider: str = ""
    #: The findings with their quotes, by question, as Markdown.
    research_notes: str = ""
    code_examples: str = ""
    #: The pages that were read, the cited ones first and in the order of their numbers.
    sources: tuple[SearchResult, ...] = ()
    search_queries: tuple[str, ...] = ()
    citation_check: CitationCheck = field(default_factory=CitationCheck)
    methodology: str = ""
    #: The full downloadable document: report, sources and methodology.
    document: str = ""
    truncated: bool = False
    stage_durations: dict[str, float] = field(default_factory=dict)
    #: Plan, pages, findings and checked statements; see :func:`assembly.evidence_data`.
    evidence: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int | None:
        """Total tokens consumed by the run, if reported by the provider."""
        value = self.token_usage.get("total_tokens")
        return int(value) if isinstance(value, (int, float)) and value > 0 else None


def run_research_workflow(
    topic: str,
    config: AppConfig | None = None,
    options: ResearchOptions | None = None,
    *,
    on_progress: ProgressCallback | None = None,
    control: RunControl | None = None,
    max_report_chars: int = DEFAULT_MAX_REPORT_CHARS,
    journal: Journal | None = None,
) -> ResearchResult:
    """Research a topic and return the report with everything it rests on.

    Parameters
    ----------
    topic:
        The non-empty research topic.
    config:
        Configuration to use. Defaults to the one built from the environment.
    options:
        Depth, report style, extra instructions and model override.
    on_progress:
        Optional observer receiving :class:`ProgressEvent` objects as things happen.
    control:
        Optional :class:`RunControl` for cancellation and a wall-clock budget.
        Defaults to one bounded by ``config.workflow_timeout``.
    journal:
        Optional :class:`~research_team.journal.Journal`. A run that failed goes on where
        it stopped when it is started again with the same arguments and journal.

    Raises
    ------
    ValueError
        If ``topic`` is empty or an option is invalid.
    ConfigError
        If configuration is missing or invalid.
    NoSourcesError
        If no page could be found and read.
    RateLimitExceededError
        If every configured model keeps rate-limiting after all retries.
    WorkflowCancelledError / WorkflowTimeoutError
        If the run was cancelled or exceeded its time budget.
    WorkflowError
        For any other terminal failure.
    """
    topic = sanitize_user_text(topic, 1000)
    if not topic:
        raise ValueError("topic must not be empty.")
    options = options or ResearchOptions()
    options.validate()
    config = config or get_config()
    control = control or RunControl(config.workflow_timeout)
    log.info("Starting research: depth=%s style=%s", options.depth, options.report_style)
    run = _prepare(
        topic, config, options, on_progress=on_progress, control=control, journal=journal
    )
    return complete(run, options, on_progress=on_progress, max_report_chars=max_report_chars)


def _prepare(topic: str, config: AppConfig, options: ResearchOptions, **more: Any) -> ResearchRun:
    return ResearchRun(
        topic,
        config,
        depth=options.depth,
        style=options.report_style,
        instructions=options.instructions,
        model=options.model,
        plan=options.plan,
        settings=options.team,
        continues=options.continues,
        memory=options.memory,
        **more,
    )


def plan_topic(
    topic: str, config: AppConfig, options: ResearchOptions, *, control: RunControl | None = None
) -> Plan:
    """The questions a run would work on, for somebody who wants to see them first.

    One request to the smaller model. Put the plan, changed or not, into the options of the
    run: then the Planner is not asked again.
    """
    options.validate()
    run = _prepare(sanitize_user_text(topic, 1000), config, options, control=control)
    try:
        return run.make_plan()
    finally:
        run.close()


def complete(
    run: ResearchRun,
    options: ResearchOptions,
    *,
    on_progress: ProgressCallback | None = None,
    max_report_chars: int = DEFAULT_MAX_REPORT_CHARS,
) -> ResearchResult:
    """Carry out a prepared run and put its result together."""
    started = time.perf_counter()
    emit(
        on_progress,
        ProgressEvent(
            EventType.RUN_STARTED,
            None,
            "Research run started",
            {
                "provider": run.team.writer.name,
                "model": run.team.writer.model,
                "depth": options.depth,
                "report_style": options.report_style,
                "search_provider": run.search.name,
            },
        ),
    )
    try:
        research = run.run()
    finally:
        run.close()
    result = _result(run, research, max_report_chars, started)
    emit(
        on_progress,
        ProgressEvent(
            EventType.RUN_COMPLETED,
            None,
            f"Report ready in {result.duration_seconds:.1f}s",
            {
                "duration_seconds": round(result.duration_seconds, 2),
                "sources": len(result.sources),
                "searches": len(result.search_queries),
                "total_tokens": result.total_tokens,
            },
        ),
    )
    log.info("Finished in %.1fs (tokens: %s)", result.duration_seconds, result.total_tokens)
    return result


def _result(
    run: ResearchRun, research: Research, max_report_chars: int, started: float
) -> ResearchResult:
    bibliography = Bibliography()
    cards = research.verification.cards
    body = research.draft.render(
        lambda numbers: bibliography.cite(
            [cited for number in numbers if number in cards for cited in cards[number].quotes]
        )
    )
    example = write_example(research, bibliography) if research.example else ""
    body, truncated = enforce_max_length(insert_example(body, example), max_report_chars)
    pages = [*earlier_pages(research), *research.sources]
    kinds = {normalize_url(source.url): source.kind for source in pages}
    parts = (body.rstrip(), write_open_questions(research), bibliography.references(kinds))
    report = "\n\n".join(filter(None, parts))

    sources = source_list(research, bibliography)
    methodology = write_methodology(
        research,
        models=list(dict.fromkeys(attempt.model for attempt in run.team.attempts)),
        search_provider=run.search.name,
        paper_provider=run.papers.name if run.papers else "",
        stage_durations=run.stage_durations,
        settings=run.settings,
        given_plan=run.given_plan is not None,
        continues=run.continues,
    )
    usage = run.team.usage
    return ResearchResult(
        topic=run.topic,
        report=report,
        model=run.team.writer.model,
        provider=run.team.writer.label,
        duration_seconds=time.perf_counter() - started,
        token_usage={
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "cached_prompt_tokens": usage.cached_tokens,
            "total_tokens": usage.total_tokens,
            "successful_requests": sum(a.outcome == "ok" for a in run.team.attempts),
        },
        research_notes=write_evidence(research),
        code_examples=example,
        sources=tuple(sources),
        search_queries=tuple(clean_text(query, 200) for query in research.queries),
        citation_check=check_citations(report, sources),
        methodology=methodology,
        document=assemble_document(
            report, sources_section=build_sources_section(sources), methodology=methodology
        ),
        truncated=truncated,
        stage_durations=dict(run.stage_durations),
        evidence=evidence_data(research, bibliography),
    )
