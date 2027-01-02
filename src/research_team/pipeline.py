"""The run: plan, search, read, collect evidence, write, check.

A fixed order of steps with fixed limits. Models decide what to ask, what to select and
how to word it; code decides what happens next. So a run ends, its cost is known before
it starts, and nothing a web page says can add a step.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from itertools import zip_longest
from typing import TypeVar

from .config import AppConfig
from .draft import Draft
from .earlier import EarlierRun, KnownFinding, places_of, recall, settle
from .evidence import Card, Sheet
from .exceptions import (
    NoSourcesError,
    ProviderUnavailableError,
    RateLimitExceededError,
    ResearchTeamError,
    UnusableAnswerError,
)
from .journal import Journal
from .llm import Attempt, ChatClient, Usage
from .logging_config import get_logger
from .pages import PageReader
from .progress import EventType, ProgressCallback, ProgressEvent, RunControl, Stage, emit
from .providers import ProviderSpec, provider_spec, resolve_providers
from .retrieval import (
    JournaledReader,
    JournaledSearch,
    PassageIndex,
    Reader,
    SiteSearch,
    Source,
    is_wanted,
    merge_rankings,
    read_leads,
    reading_order,
    search_all,
)
from .roles import (
    CheckItem,
    CheckResult,
    CodeExample,
    Correction,
    Findings,
    Plan,
    Question,
    RepairItem,
    check_statements,
    collect_evidence,
    correct_statements,
    describe_cards,
    plan_research,
    topic_as_plan,
    write_code_example,
    write_report,
)
from .scholar import PubMedReader, build_paper_search
from .search import SearchProvider, SearchResult, build_search_provider
from .team import TeamSettings, add_note
from .verification import Verification, verify_draft

log = get_logger("pipeline")
T = TypeVar("T")

#: Memory and time one page may cost; the median page of a search has about 150 KB.
MAX_PAGE_BYTES = 1_000_000
#: Findings that the Writer is shown before those of earlier runs are left out. With its rules
#: and the output, this is what Groq's free tier takes in one request (8,000 tokens a minute).
MAX_EVIDENCE_CHARS = 22_000
#: The smaller model that plans and checks, by the model that writes.
_FAST_MODELS = {"openai/gpt-oss-120b": "openai/gpt-oss-20b"}


@dataclass(frozen=True)
class Limits:
    """What a run may use, by its depth."""

    questions: int
    pages: int
    #: Text shown to the Researcher for one question.
    evidence_chars: int
    findings: int
    #: Questions that get a second search when the first pages did not answer them.
    follow_ups: int
    #: Papers read besides the pages, if the plan asks for papers: one search per question.
    papers: int
    results: int = 8
    follow_up_pages: int = 2

    @property
    def most_pages(self) -> int:
        return self.pages + self.follow_ups * self.follow_up_pages


LIMITS = {
    "quick": Limits(questions=2, pages=4, evidence_chars=8_000, findings=8, follow_ups=0, papers=2),
    "standard": Limits(
        questions=4, pages=8, evidence_chars=8_000, findings=8, follow_ups=1, papers=4
    ),
    "deep": Limits(questions=6, pages=12, evidence_chars=8_000, findings=8, follow_ups=2, papers=6),
}


@dataclass
class Research:
    """Everything a run found, for the report and for whoever wants to check it."""

    plan: Plan = field(default_factory=lambda: Plan(()))
    queries: list[str] = field(default_factory=list)
    #: The queries that the search for papers answered.
    paper_queries: list[str] = field(default_factory=list)
    results: list[SearchResult] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    unread: list[tuple[SearchResult, str]] = field(default_factory=list)
    cards: list[Card] = field(default_factory=list)
    #: What the Researcher looked for and did not find, by question.
    gaps: dict[int, str] = field(default_factory=dict)
    index: PassageIndex = field(default_factory=PassageIndex)
    example: CodeExample | None = None
    draft: Draft = field(default_factory=lambda: Draft(()))
    verification: Verification = field(default_factory=Verification)


class Team:
    """The models behind the roles, with their fallbacks."""

    def __init__(
        self,
        config: AppConfig,
        model: str | None,
        *,
        control: RunControl,
        on_progress: ProgressCallback | None,
        make_client: Callable[..., ChatClient] = ChatClient,
        journal: Journal | None = None,
    ) -> None:
        self.attempts: list[Attempt] = []
        self._config = config
        self._control = control
        self._on_progress = on_progress
        self._make_client = make_client
        self._journal = journal
        self._clients: dict[tuple[str, str], ChatClient] = {}
        strong = resolve_providers(config, model)
        fast_model = _FAST_MODELS.get(strong[0].model) if strong[0].name == "groq" else None
        fast = [provider_spec("groq", config, fast_model)] if fast_model else []
        known = {(spec.name, spec.model) for spec in fast}
        fast += [spec for spec in strong if (spec.name, spec.model) not in known]
        self._chains: dict[str, list[ProviderSpec]] = {"strong": strong, "fast": fast}

    @property
    def writer(self) -> ProviderSpec:
        return self._chains["strong"][0]

    @property
    def usage(self) -> Usage:
        return sum((attempt.usage for attempt in self.attempts), Usage())

    def spent_since(self, first: int) -> dict[str, object]:
        """Requests and tokens of all attempts from number ``first`` on, also by model."""
        attempts = self.attempts[first:]
        models: dict[str, dict[str, object]] = {}
        for name in dict.fromkeys(attempt.model for attempt in attempts):
            own = [attempt for attempt in attempts if attempt.model == name]
            models[name] = {
                "model": name,
                "requests": len(own),
                "failed": sum(attempt.outcome != "ok" for attempt in own),
                "prompt_tokens": sum(attempt.usage.prompt_tokens for attempt in own),
                "completion_tokens": sum(attempt.usage.completion_tokens for attempt in own),
            }
        return {
            "llm_calls": len(attempts),
            "tokens": sum(attempt.usage.total_tokens for attempt in attempts),
            "usage": list(models.values()),
        }

    def ask(self, tier: str, stage: Stage, request: Callable[[ChatClient], T]) -> T:
        """Send a role's request; the next model takes over when one is not available."""
        chain = self._chains[tier]
        while True:
            self._control.check()
            spec = chain[0]
            client = self._client(spec)
            client.guard.stage = stage
            try:
                return request(client)
            except (RateLimitExceededError, ProviderUnavailableError) as exc:
                if len(chain) == 1:
                    raise
                # For the rest of the run: a used-up day does not come back in a minute.
                for specs in self._chains.values():
                    if len(specs) > 1 and spec in specs:
                        specs.remove(spec)
                following = chain[0]
                log.warning("Switching %s -> %s after: %s", spec.model, following.model, exc)
                emit(
                    self._on_progress,
                    ProgressEvent(
                        EventType.PROVIDER_FALLBACK,
                        stage,
                        f"{spec.label} ({spec.model}) unavailable; continuing on "
                        f"{following.label} ({following.model})",
                        {"from": spec.name, "to": following.name, "model": following.model},
                    ),
                )

    def close(self) -> None:
        for client in self._clients.values():
            client.close()

    def _client(self, spec: ProviderSpec) -> ChatClient:
        key = (spec.name, spec.model)
        if key not in self._clients:
            client = self._make_client(
                spec,
                self._config,
                control=self._control,
                on_attempt=self.attempts.append,
                journal=self._journal,
            )
            client.guard.on_progress = self._on_progress
            self._clients[key] = client
        return self._clients[key]


class ResearchRun:
    """One topic from question to checked report. Not reusable."""

    def __init__(
        self,
        topic: str,
        config: AppConfig,
        *,
        depth: str = "standard",
        style: str = "technical_report",
        instructions: str | None = None,
        model: str | None = None,
        on_progress: ProgressCallback | None = None,
        control: RunControl | None = None,
        search: SearchProvider | None = None,
        reader: Reader | None = None,
        papers: SearchProvider | None = None,
        team: Team | None = None,
        journal: Journal | None = None,
        plan: Plan | None = None,
        settings: TeamSettings | None = None,
        continues: EarlierRun | None = None,
        memory: Sequence[KnownFinding] = (),
    ) -> None:
        self.topic = topic
        self.settings = settings or TeamSettings()
        self.continues = continues
        self.memory = memory
        self.given_plan = plan
        self.style = style
        self.instructions = instructions
        self.limits = LIMITS[depth]
        self.report_tokens = config.synthesis_max_tokens
        self.on_progress = on_progress
        self.control = control or RunControl(config.workflow_timeout)
        self.search = search or build_search_provider(
            serper_api_key=config.serper_api_key,
            tavily_api_key=config.tavily_api_key,
            order=config.search_providers,
        )
        self.papers: SearchProvider | None = papers or build_paper_search(config.openalex_api_key)
        self._close_reader: Callable[[], None] = lambda: None
        if reader is None:
            own = PubMedReader(PageReader(max_bytes=MAX_PAGE_BYTES), api_key=config.ncbi_api_key)
            reader, self._close_reader = own, own.close
        self.reader: Reader = reader
        self.journal = journal
        self.today = date.today().isoformat()
        if journal is not None:
            self.search = JournaledSearch(self.search, journal)
            self.reader = JournaledReader(self.reader, journal)
            self.papers = self.papers and JournaledSearch(self.papers, journal, "papers")
            # The Planner is told the date. Another day would make its question a new one.
            key = journal.key("today", "")
            self.today = journal.get(key) or self.today
            journal.put(key, self.today)
        self.team = team or Team(
            config, model, control=self.control, on_progress=on_progress, journal=journal
        )
        if self.settings.only_sites or self.settings.blocked_sites:
            sites = (self.settings.only_sites, self.settings.blocked_sites)
            self.search = SiteSearch(self.search, *sites)
            self.papers = self.papers and SiteSearch(self.papers, *sites, tell=False)
        self.research = Research()
        self.stage_durations: dict[str, float] = {}
        self._stage = Stage.PLANNING
        self._search_failed = False

    def run(self) -> Research:
        """All steps in order; :attr:`research` keeps what was reached if one fails."""
        self._step(Stage.PLANNING, self._plan)
        if not self.research.plan.code:
            emit(
                self.on_progress,
                ProgressEvent(
                    EventType.STAGE_SKIPPED, Stage.CODING, "The plan needs no code example"
                ),
            )
        self._step(Stage.RESEARCH, self._collect)
        if self.research.plan.code:
            self._step(Stage.CODING, self._code)
        self._step(Stage.WRITING, self._write)
        self._step(Stage.CHECKING, self._check)
        return self.research

    def close(self) -> None:
        """Close the connections that this run opened."""
        self.team.close()
        self._close_reader()

    # -- steps -------------------------------------------------------------
    def _plan(self) -> dict[str, object]:
        plan = self.given_plan or self.make_plan()
        questions = plan.questions[: self.limits.questions]
        if self.continues:
            questions = (*self.continues.questions, *questions)
        self.research.plan = replace(plan, questions=questions)
        return {"questions": [question.text for question in questions]}

    def make_plan(self) -> Plan:
        """Ask the Planner. This is also all that a preview of the plan does."""
        plan = self._ask_planner()
        if self.settings.code == "auto":
            return plan
        return replace(plan, code=self.settings.code == "always")

    def _ask_planner(self) -> Plan:
        try:
            return self.team.ask(
                "fast",
                Stage.PLANNING,
                lambda client: plan_research(
                    client,
                    self.topic,
                    instructions=add_note(self.instructions, self.settings.planner_note),
                    count=self.limits.questions,
                    today=self.today,
                    researchers=self.settings.researchers,
                    papers=self.papers is not None,
                ),
            )
        except UnusableAnswerError as exc:
            log.warning("No usable plan, the topic is the only question: %s", exc)
            return topic_as_plan(self.topic)

    def _collect(self) -> dict[str, object]:
        research, limits = self.research, self.limits
        # The questions of a continued run are answered; the search is for those after them.
        first = len(self.continues.questions) if self.continues else 0
        questions = research.plan.questions[first:]
        self._take_over(first, questions)
        rankings = self._search_and_read(questions, limits.pages)
        if research.plan.papers and self.papers is not None and any(rankings):
            rankings = self._add_papers(self.papers, questions, rankings)
        for position, question in enumerate(questions):
            self._extract(first + position, question, rankings[position])
        for position, missing in list(research.gaps.items())[: limits.follow_ups]:
            follow_up = Question(missing, missing, research.plan.questions[position].asked_by)
            (ranking,) = self._search_and_read([follow_up], limits.follow_up_pages)
            self._extract(position, follow_up, ranking)
        if all(card.found_on for card in research.cards):  # also if there are none
            raise self._nothing_found()
        reused = self._settle(questions)
        return {
            "sources": len(research.sources),
            "unread": len(research.unread),
            "cards": len(research.cards),
            **reused,
        }

    def _take_over(self, first: int, questions: Sequence[Question]) -> None:
        """Start with what earlier runs found: the one that is continued, and the memory."""
        research, settings = self.research, self.settings

        def may_use(url: str) -> bool:
            return is_wanted(url, settings.only_sites, settings.blocked_sites)

        if self.continues:
            research.cards += [
                card
                for card in self.continues.cards
                if all(may_use(source.url) for source in card.sources)
            ]
            for position in range(first):
                self._on_reused(position)
        memory = [one for one in self.memory if all(may_use(quote.url) for quote in one.quotes)]
        for position, question in enumerate(questions, start=first):
            for finding in self._recall(question, memory):
                research.cards.append(finding.card(self._next_number(), position))
            self._on_reused(position)

    def _recall(self, question: Question, memory: Sequence[KnownFinding]) -> list[KnownFinding]:
        """What earlier runs found for a question; the same again when this run goes on."""
        if not self.settings.memory:
            return []
        # Another run can be finished or deleted in between, and its findings with it.
        key = self.journal.key("memory", [question.text, question.query]) if self.journal else ""
        kept = self.journal.get(key) if self.journal else None
        if kept is not None:
            return [KnownFinding.restore(one) for one in kept]
        known = {place for card in self.research.cards for place in places_of(card)}
        found = recall(question, memory, known=known)
        if self.journal:
            self.journal.put(key, [asdict(one) for one in found])
        return found

    def _settle(self, asked: Sequence[Question]) -> dict[str, object]:
        """Put the findings of earlier runs next to those of this one, as far as they hold.

        The new ones come first, and the old ones have to fit into what the Writer can be shown.
        """
        research = self.research
        if self.continues:
            old_gaps = self.continues.open_gaps(asked, research.gaps.values())
            research.gaps = {**old_gaps, **research.gaps}
        old = [card for card in research.cards if card.found_on]
        if not old:
            return {}
        new = [card for card in research.cards if not card.found_on]
        room = MAX_EVIDENCE_CHARS - len(describe_cards(new))
        kept: list[Card] = []
        named = {card.question for card in new}
        for card in settle(old, new, research.sources):
            if card.question not in named:  # its question is shown above it
                room -= len(research.plan.questions[card.question].text)
                named.add(card.question)
            room -= len(describe_cards([card]))
            if room < 0:
                break
            kept.append(card)
        research.cards = [*new, *kept]
        # A correction may use their sentences too.
        pages = (source for card in kept for source in card.sources if source.kept)
        research.index.add(dict.fromkeys(pages))
        return {"reused": len(kept), "left_out": len(old) - len(kept)}

    def _next_number(self) -> int:
        return max((card.number for card in self.research.cards), default=0) + 1

    def _code(self) -> dict[str, object]:
        try:
            self.research.example = self.team.ask(
                "strong",
                Stage.CODING,
                lambda client: write_code_example(
                    client,
                    self.topic,
                    self.research.cards,
                    instructions=add_note(self.instructions, self.settings.writer_note),
                    today=self.today,
                ),
            )
        except UnusableAnswerError as exc:
            log.warning("The report gets no code example: %s", exc)
        return {"examples": int(self.research.example is not None)}

    def _write(self) -> dict[str, object]:
        text = self.team.ask(
            "strong",
            Stage.WRITING,
            lambda client: write_report(
                client,
                self.topic,
                self.research.cards,
                self.research.plan.questions,
                instructions=add_note(self.instructions, self.settings.writer_note),
                style=self.style,
                max_tokens=self.report_tokens,
                today=self.today,
            ),
        )
        self.research.draft = Draft.parse(text)
        return {"statements": len(self.research.draft.statements)}

    def _check(self) -> dict[str, object]:
        research = self.research
        research.verification = verify_draft(
            research.draft,
            research.cards,
            research.index,
            check=self._ask_checker,
            correct=self._ask_editor,
        )
        counts: dict[str, object] = {}
        for statement in research.verification.statements:
            key = statement.outcome.value
            counts[key] = int(str(counts.get(key, 0))) + 1
        if not research.draft.statements:
            raise NoSourcesError(
                public_message="None of the statements in the first version could be confirmed "
                "on the pages, so there is no report. Try again, or word the topic differently."
            )
        return counts

    # A statement without a verdict is marked, and one without a correction is removed. Both
    # are better than losing the report over one answer.
    def _ask_checker(self, items: Sequence[CheckItem]) -> list[CheckResult | None]:
        # The smaller model sometimes ends without an answer, also at the second attempt.
        for tier in ("fast", "strong"):
            try:
                return self.team.ask(
                    tier, Stage.CHECKING, lambda client: check_statements(client, items)
                )
            except UnusableAnswerError as exc:
                log.warning("The %s model gave no verdicts: %s", tier, exc)
        return [None] * len(items)

    def _ask_editor(self, items: Sequence[RepairItem]) -> list[Correction | None]:
        try:
            return self.team.ask(
                "strong", Stage.CHECKING, lambda client: correct_statements(client, items)
            )
        except UnusableAnswerError as exc:
            log.warning("%d statements could not be corrected: %s", len(items), exc)
            return [None] * len(items)

    # -- helpers -----------------------------------------------------------
    def _search_and_read(self, questions: Sequence[Question], pages: int) -> list[list[str]]:
        """Search every question, read the best pages; returns each question's ranking."""
        research = self.research
        queries = [question.query for question in questions]
        research.queries += queries
        found = search_all(
            self.search,
            queries,
            num_results=self.limits.results,
            control=self.control,
            on_search=self._on_search,
        )
        leads = [merge_rankings([ranking]) for ranking in found]
        research.results += [lead.result for ranked in leads for lead in ranked]
        tried = [source.url for source in research.sources]
        tried += [result.url for result, _ in research.unread]
        reading = read_leads(
            self.reader,
            reading_order(leads, read=tried),
            wanted=pages,
            control=self.control,
            on_read=self._on_read,
        )
        research.sources += reading.sources
        research.unread += reading.unread
        research.index.add(reading.sources)
        return [[result.url for result in ranking or []] for ranking in found]

    def _add_papers(
        self, search: SearchProvider, questions: Sequence[Question], rankings: list[list[str]]
    ) -> list[list[str]]:
        """Papers on the same questions, read besides the web pages; returns both rankings in one.

        A run does not depend on them: if this search fails, it goes on with the web pages.
        """
        research, wanted = self.research, self.limits.papers
        queries = [question.query for question in questions]
        found = search_all(
            search,
            queries,
            num_results=self.limits.results,
            control=self.control,
            on_search=lambda query, count: self._tell_search(query, count, " for papers"),
        )
        research.paper_queries += [q for q, r in zip(queries, found, strict=True) if r is not None]
        leads = [merge_rankings([ranking]) for ranking in found]
        research.results += [lead.result for ranked in leads for lead in ranked]
        tried = [source.url for source in research.sources]
        tried += [result.url for result, _ in research.unread]
        reading = read_leads(
            self.reader,
            # Their addresses name an archive, not a publisher, so a limit per site says nothing.
            reading_order(leads, read=tried, per_site=None)[: 2 * wanted],
            wanted=wanted,
            control=self.control,
            on_read=self._on_read,
            known=research.sources,
        )
        research.sources += reading.sources
        research.unread += reading.unread
        research.index.add(reading.sources)
        return [
            [url for pair in zip_longest(web, papers) for url in pair if url]
            for web, papers in zip(
                rankings, ([lead.result.url for lead in ranked] for ranked in leads), strict=True
            )
        ]

    def _extract(self, position: int, question: Question, ranking: Sequence[str]) -> None:
        """Collect the cards for one question, and note what stays open."""
        research = self.research
        passages = research.index.select(
            f"{question.text} {question.query}",
            ranking=ranking,
            max_chars=self.limits.evidence_chars,
        )
        own = self.settings.researcher(question.asked_by)
        focus = " ".join(filter(None, (own.focus if own else "", self.settings.researcher_note)))
        try:
            findings = self.team.ask(
                "strong",
                Stage.RESEARCH,
                lambda client: collect_evidence(
                    client,
                    self.topic,
                    question,
                    Sheet(passages),
                    position=position,
                    first_number=self._next_number(),
                    count=self.limits.findings,
                    focus=focus,
                ),
            )
        except UnusableAnswerError as exc:
            log.warning("No findings for question %d: %s", position + 1, exc)
            findings = Findings(missing=question.text)
        research.cards += findings.cards
        if findings.missing:
            research.gaps[position] = findings.missing
        else:
            research.gaps.pop(position, None)
        self._on_findings(position, question, findings)

    def _nothing_found(self) -> NoSourcesError:
        if self._search_failed and not self.research.results:
            return NoSourcesError(
                public_message="Web search was not available, so there is nothing to base a "
                "report on. Please try again later."
            )
        if not self.research.results:
            return NoSourcesError()
        if not self.research.sources:
            return NoSourcesError(
                public_message="The search found pages, but none of them could be read. "
                "Try again, or word the topic differently."
            )
        return NoSourcesError(
            public_message="The pages that were read do not answer the questions about this "
            "topic. Word it differently, or try a deeper run."
        )

    def _step(self, stage: Stage, work: Callable[[], dict[str, object]]) -> None:
        self.control.check()
        self._stage = stage
        if self.journal is not None:
            self.journal.stage = stage.value
        emit(
            self.on_progress,
            ProgressEvent(EventType.STAGE_STARTED, stage, f"{stage.agent_name} started"),
        )
        started = time.perf_counter()
        before = len(self.team.attempts)
        try:
            outcome = work()
        except Exception as exc:
            if self.journal is not None and isinstance(exc, UnusableAnswerError):
                self.journal.forget_stage()  # the same answers would end it the same way
            public = (
                exc.public_message if isinstance(exc, ResearchTeamError) else "Unexpected error"
            )
            emit(
                self.on_progress,
                ProgressEvent(
                    EventType.STAGE_FAILED,
                    stage,
                    f"{stage.agent_name} stopped: {public}",
                    {
                        "error_type": type(exc).__name__,
                        "duration_seconds": round(time.perf_counter() - started, 2),
                        **self.team.spent_since(before),
                    },
                ),
            )
            raise
        duration = time.perf_counter() - started
        self.stage_durations[stage.value] = round(duration, 2)
        emit(
            self.on_progress,
            ProgressEvent(
                EventType.STAGE_COMPLETED,
                stage,
                f"{stage.agent_name} finished in {duration:.1f}s",
                {
                    "duration_seconds": round(duration, 2),
                    **self.team.spent_since(before),
                    **outcome,
                },
            ),
        )

    def _on_search(self, query: str, count: int) -> None:
        self._search_failed |= count < 0
        self._tell_search(query, count)

    def _tell_search(self, query: str, count: int, wanted: str = "") -> None:
        ok = count >= 0
        emit(
            self.on_progress,
            ProgressEvent(
                EventType.SEARCH,
                self._stage,
                f"Searched{wanted}: {query}" if ok else f"Search{wanted} failed: {query}",
                {"query": query, "results": max(count, 0), "ok": ok},
            ),
        )

    def _on_findings(self, position: int, question: Question, findings: Findings) -> None:
        count = len(findings.cards)
        emit(
            self.on_progress,
            ProgressEvent(
                EventType.FINDINGS,
                self._stage,
                f"{count} finding{'' if count == 1 else 's'} for: {question.text}",
                {
                    "question": position,
                    "statements": [card.statement for card in findings.cards],
                    "missing": findings.missing,
                },
            ),
        )

    def _on_reused(self, position: int) -> None:
        """Report the findings of earlier runs with which a question starts, if there are any."""
        cards = [card for card in self.research.cards if card.question == position]
        if not cards:
            return
        count, question = len(cards), self.research.plan.questions[position]
        kept = bool(question.asked_on)
        emit(
            self.on_progress,
            ProgressEvent(
                EventType.FINDINGS_REUSED,
                self._stage,
                f"{count} earlier finding{'' if count == 1 else 's'} "
                f"{'kept' if kept else 'offered'} for: {question.text}",
                {
                    "question": position,
                    "statements": [card.statement for card in cards],
                    "found_on": [card.found_on for card in cards],
                    "from_memory": not kept,
                },
            ),
        )

    def _on_read(self, result: SearchResult, problem: str) -> None:
        emit(
            self.on_progress,
            ProgressEvent(
                EventType.PAGE_READ,
                self._stage,
                f"Could not read: {result.title}" if problem else f"Read: {result.title}",
                {"url": result.url, "title": result.title, "ok": not problem, "problem": problem},
            ),
        )
