"""Tests for a whole run: real client and real steps, scripted models, search and pages."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from research_team.config import AppConfig
from research_team.exceptions import (
    NoSourcesError,
    RateLimitExceededError,
    UnusableAnswerError,
    WorkflowCancelledError,
)
from research_team.journal import Journal
from research_team.llm import ChatClient, QuotaMeter
from research_team.pages import Page
from research_team.pipeline import LIMITS, ResearchRun, Team
from research_team.progress import EventType, ProgressEvent, RunControl, Stage
from research_team.search import SearchResult
from research_team.verification import Outcome

CONFIG = AppConfig(groq_api_key="gk", serper_api_key="sk", max_retries=0)
GUIDE = "https://docs.a.example/guide"
BLOG = "https://blog.b.example/post"
TEXT = {
    GUIDE: "The ef_search setting of pgvector has a default of 40. Higher ef_search values are "
    "slower. An HNSW index needs no training step. " + "Nothing else matters here. " * 20,
    BLOG: "IVFFlat is an older index of pgvector. It builds faster than HNSW and uses less "
    "memory. Its recall drops when the data changes. " + "Thanks for reading this. " * 20,
}


class Models:
    """Answers by the kind of request, and remembers every request."""

    def __init__(self, **answers: Any) -> None:
        self.answers: dict[str, Any] = {
            "plan": {
                "questions": [
                    {"question": "What is the default of ef_search?", "search_query": "ef_search"},
                    {"question": "How does IVFFlat compare?", "search_query": "ivfflat memory"},
                ],
                "code_example_helps": False,
            },
            "research": research,
            "code": {
                "language": "sql",
                "code": "SELECT 1;",
                "explanation": "One.",
                "findings": [1],
            },
            "write": "# Report\n\n## Summary\n\nThe default of ef_search is 40 [E1].",
            "check": check,
            "repair": {"corrections": []},
            **answers,
        }
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        schema = body.get("response_format", {}).get("json_schema", {}).get("name", "")
        kind = {
            "_PlanAnswer": "plan",
            "_PlanAnswerWithPapers": "plan",
            "_FindingsAnswer": "research",
            "_CodeAnswer": "code",
            "_CheckAnswer": "check",
            "_CorrectionsAnswer": "repair",
        }.get(schema, "write")
        self.requests.append((kind, body))
        answer = self.answers[kind]
        if callable(answer):
            answer = answer(body["messages"][-1]["content"])
        if isinstance(answer, httpx.Response):
            return answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            },
        )

    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.requests]

    def prompt(self, kind: str) -> str:
        return next(b["messages"][-1]["content"] for k, b in self.requests if k == kind)


def research(prompt: str) -> dict[str, Any]:
    """Takes the first sentence on the sheet."""
    found = re.search(r"^\[1\] (.+)$", prompt, re.M)
    statement = found.group(1) if found else ""
    return {"findings": [{"sentences": [1], "statement": statement}], "missing": ""}


def check(prompt: str, found: str = "stated") -> dict[str, Any]:
    ids = re.findall(r"<statement id=(\d+)>", prompt)
    return {
        "claims": [
            {"statement": int(i), "claim": "All of it", "sentences": [1], "found": found}
            for i in ids
        ]
    }


class Search:
    name = "fake"

    def __init__(self, **more: str) -> None:
        #: Further pages by a word of the query that finds them.
        self.more = more
        self.queries: list[str] = []

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        self.queries.append(query)
        urls = [url for word, url in self.more.items() if word in query] or [GUIDE, BLOG]
        return [SearchResult(title=f"Page {url}", url=url, snippet="") for url in urls]


class EndlessWeb:
    """New pages for every query, each with much to say about it."""

    name = "endless"

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.read_urls: list[str] = []

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        self.queries.append(query)
        place = f"n{len(self.queries)}"
        return [
            SearchResult(title=query, url=f"https://{place}-{i}.example/", snippet="")
            for i in range(num_results)
        ]

    def read(self, url: str) -> Page:
        self.read_urls.append(url)
        facts = (f"The pgvector setting {n} of {url} changes the result." for n in range(400))
        return Page(url, text=" ".join(facts))


class Reader:
    def __init__(self, text: dict[str, str] | None = None) -> None:
        self.text = TEXT if text is None else text
        self.read_urls: list[str] = []

    def read(self, url: str) -> Page:
        self.read_urls.append(url)
        text = self.text.get(url, "")
        return Page(url, text=text) if text else Page(url, error="HTTP 404")


def start(
    models: Callable[[httpx.Request], httpx.Response],
    *,
    config: AppConfig = CONFIG,
    search: Any = None,
    reader: Any = None,
    control: RunControl | None = None,
    events: list[ProgressEvent] | None = None,
    journal: Journal | None = None,
    **options: Any,
) -> ResearchRun:
    control = control or RunControl()
    log: list[ProgressEvent] = events if events is not None else []
    http = httpx.Client(transport=httpx.MockTransport(models))
    team = Team(
        config,
        None,
        control=control,
        on_progress=log.append,
        journal=journal,
        make_client=lambda spec, conf, **more: ChatClient(
            spec, conf, http=http, meter=QuotaMeter(), **more
        ),
    )
    return ResearchRun(
        "pgvector index settings",
        config,
        control=control,
        on_progress=log.append,
        search=search or Search(),
        reader=reader or Reader(),
        team=team,
        journal=journal,
        **{"depth": "quick", **options},
    )


def links(run: ResearchRun) -> str:
    cards = run.research.verification.cards
    return run.research.draft.render(
        lambda numbers: " ".join(f"({q.source.url})" for n in numbers for q in cards[n].quotes)
    )


def test_a_run_ends_with_a_report_whose_statements_lead_to_pages():
    models = Models()
    run = start(models)

    research = run.run()

    assert models.kinds() == ["plan", "research", "research", "write", "check"]
    assert f"The default of ef_search is 40 ({GUIDE})." in links(run)
    assert [s.outcome for s in research.verification.statements] == [Outcome.SUPPORTED]
    assert research.queries == ["ef_search", "ivfflat memory"]
    assert {source.url for source in research.sources} == {GUIDE, BLOG}
    assert run.team.usage.total_tokens == 5 * 110
    assert list(run.stage_durations) == ["planning", "research", "writing", "checking"]


def test_each_role_sees_only_what_it_needs():
    """Whoever reads the web writes no report, and whoever writes it sees no page."""
    models = Models()
    start(models, instructions="Keep it short").run()

    assert "Nothing else matters here" in TEXT[GUIDE]
    assert "default of 40" in models.prompt("research")
    assert "Keep it short" in models.prompt("plan")
    assert "Keep it short" in models.prompt("write")
    assert "Keep it short" not in models.prompt("research")
    assert "Keep it short" not in models.prompt("check")
    # The Writer gets the chosen sentence, not its neighbours on the page.
    assert "default of 40" in models.prompt("write")
    assert "needs no training step" not in models.prompt("write")


def test_planning_and_checking_use_the_smaller_model():
    models = Models()
    start(models).run()

    used = {kind: body["model"] for kind, body in models.requests}
    assert used == {
        "plan": "openai/gpt-oss-20b",
        "research": "openai/gpt-oss-120b",
        "write": "openai/gpt-oss-120b",
        "check": "openai/gpt-oss-20b",
    }


def test_progress_tells_what_happened():
    events: list[ProgressEvent] = []
    start(Models(), events=events, reader=Reader({GUIDE: TEXT[GUIDE]})).run()

    stages = [(e.type, e.stage) for e in events if e.type is EventType.STAGE_COMPLETED]
    assert [stage for _, stage in stages] == [
        Stage.PLANNING,
        Stage.RESEARCH,
        Stage.WRITING,
        Stage.CHECKING,
    ]
    read = [event.data for event in events if event.type is EventType.PAGE_READ]
    assert {(data["url"], data["ok"], data["problem"]) for data in read} == {
        (GUIDE, True, ""),
        (BLOG, False, "HTTP 404"),
    }
    done = {e.stage: e.data for e in events if e.type is EventType.STAGE_COMPLETED}
    assert done[Stage.RESEARCH]["sources"] == 1
    # The only page answers the first question; for the second there is nothing to show.
    assert done[Stage.RESEARCH]["llm_calls"] == 1
    assert done[Stage.CHECKING]["supported"] == 1


def test_an_unanswered_question_gets_one_more_search():
    third = "https://c.example/recall"
    answers = iter(
        [
            {"findings": [{"sentences": [1], "statement": "It is 40."}], "missing": "hnsw recall"},
            {"findings": [], "missing": ""},
            {"findings": [], "missing": "hnsw recall benchmark"},
        ]
    )
    models, search = Models(research=lambda prompt: next(answers)), Search(recall=third)
    reader = Reader(
        {**TEXT, third: "HNSW recall depends on the data. " + "It is well known. " * 30}
    )

    events: list[ProgressEvent] = []
    run = start(models, search=search, reader=reader, depth="standard", events=events)
    run.run()

    assert search.queries == ["ef_search", "ivfflat memory", "hnsw recall"]
    found = [event.data for event in events if event.type is EventType.FINDINGS]
    assert found == [
        {"question": 0, "statements": ["It is 40."], "missing": "hnsw recall"},
        {"question": 1, "statements": [], "missing": ""},
        {"question": 0, "statements": [], "missing": "hnsw recall benchmark"},
    ]
    assert models.kinds().count("research") == 3
    assert run.research.gaps == {0: "hnsw recall benchmark"}


def test_pages_are_read_once():
    reader = Reader()
    start(Models(research={"findings": [], "missing": "more"}), reader=reader, depth="deep")
    run = start(Models(research=gap_after(research)), reader=reader, depth="deep")
    run.run()

    assert sorted(reader.read_urls) == sorted({GUIDE, BLOG})


def gap_after(answer: Callable[[str], dict[str, Any]]) -> Callable[[str], dict[str, Any]]:
    return lambda prompt: {**answer(prompt), "missing": "something else"}


def test_a_run_without_a_readable_page_ends_without_a_report():
    models = Models()

    with pytest.raises(NoSourcesError) as caught:
        start(models, reader=Reader({})).run()

    assert "none of them could be read" in caught.value.public_message

    # No question was asked about pages that do not exist, and nothing was written.
    assert models.kinds() == ["plan"]


def test_a_run_whose_pages_answer_nothing_ends_without_a_report():
    models = Models(research={"findings": [], "missing": "everything"})

    with pytest.raises(NoSourcesError) as caught:
        start(models).run()

    assert "do not answer the questions" in caught.value.public_message
    assert "write" not in models.kinds()


def test_a_topic_that_cannot_be_planned_is_researched_as_it_is():
    models, search = Models(plan="I would rather not"), Search()

    start(models, search=search).run()

    assert search.queries == ["pgvector index settings"]
    assert models.kinds() == ["plan", "plan", "research", "write", "check"]


def test_statements_stay_and_are_marked_when_the_checker_fails():
    run = start(Models(check="no idea"))

    research = run.run()

    assert [s.outcome for s in research.verification.statements] == [Outcome.UNCHECKED]
    assert "The default of ef_search is 40" in links(run)


def test_the_larger_model_checks_when_the_smaller_one_gives_no_answer():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        models.answers["check"] = "no idea" if body["model"].endswith("-20b") else check
        return models(request)

    models = Models()
    run = start(handler)

    assert [s.outcome for s in run.run().verification.statements] == [Outcome.SUPPORTED]
    assert models.kinds()[-3:] == ["check", "check", "check"]


def test_a_report_of_which_nothing_holds_is_not_delivered():
    models = Models(write="It is the best index of all.[E1]", check=refuse, repair="I cannot")

    with pytest.raises(NoSourcesError) as caught:
        start(models).run()

    assert "could be confirmed" in caught.value.public_message


def refuse(prompt: str) -> dict[str, Any]:
    claim = {"statement": 1, "claim": "the best", "sentences": [], "found": "not stated"}
    return {"claims": [claim]}


def test_a_writer_without_a_source_gets_a_second_chance():
    models = Models(write="")

    with pytest.raises(UnusableAnswerError):
        start(models).run()

    assert models.kinds()[-2:] == ["write", "write"]


def test_a_statement_that_nobody_can_correct_is_removed():
    models = Models(
        write="One is right [E1]. It is the best index of all.",
        repair="I cannot do this",
    )
    run = start(models)
    run.run()

    assert links(run).startswith("One is right")
    assert "best index" not in links(run)


@pytest.mark.parametrize(
    ("statement", "kept"),
    [
        ("IVFFlat is an index of pgvector", True),
        ("IVFFlat needs 90 percent less memory", False),
        (TEXT[GUIDE].partition(" An HNSW")[0].rstrip("."), False),
    ],
)
def test_a_correction_never_puts_sentences_of_the_page_into_the_report(statement, kept):
    models = Models(
        write="One is right [E1]. The older index of pgvector is the best.",
        repair={"corrections": [{"id": 1, "sentences": [1, 2], "statement": statement}]},
    )
    run = start(models)
    research = run.run()

    assert (statement in links(run)) is kept
    for source in research.sources:
        assert not any(line.rstrip(".") in links(run) for line in source.sentences)


def limited(body: dict[str, Any]) -> bool:
    return str(body["model"]).endswith("120b")


def test_the_next_model_takes_over_for_the_rest_of_the_run():
    models = Models()

    def handler(request: httpx.Request) -> httpx.Response:
        if limited(json.loads(request.content)):
            return httpx.Response(
                429,
                headers={"retry-after": "900"},
                json={"error": {"message": "Rate limit reached: requests per day (RPD)"}},
            )
        return models(request)

    events: list[ProgressEvent] = []
    config = CONFIG.with_overrides(fallback_providers=("groq:openai/gpt-oss-20b",))
    run = start(handler, config=config, events=events)
    run.run()

    assert "The default of ef_search is 40" in links(run)
    assert {body["model"] for _, body in models.requests} == {"openai/gpt-oss-20b"}
    switches = [event for event in events if event.type is EventType.PROVIDER_FALLBACK]
    assert len(switches) == 1


def test_without_another_model_the_limit_ends_the_run():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "900"}, json={})

    events: list[ProgressEvent] = []
    with pytest.raises(RateLimitExceededError):
        start(handler, events=events).run()

    failed = [event for event in events if event.type is EventType.STAGE_FAILED]
    assert [event.stage for event in failed] == [Stage.PLANNING]


def test_a_cancelled_run_sends_nothing_more():
    control = RunControl()

    def stop(prompt: str) -> dict[str, Any]:
        control.cancel()
        return research(prompt)

    models = Models(research=stop)
    with pytest.raises(WorkflowCancelledError):
        start(models, control=control).run()

    assert models.kinds() == ["plan", "research"]


def test_a_code_example_does_not_mention_the_cards():
    plan = {
        "questions": [{"question": "Which default?", "search_query": "pgvector default"}],
        "code_example_helps": True,
    }
    code = {
        "language": "sql",
        "code": "SET hnsw.ef_search = 40; -- the default (E1)",
        "explanation": "It sets the value from card E1.",
        "findings": [1],
    }

    example = start(Models(plan=plan, code=code)).run().example

    assert example is not None
    assert example.code == "SET hnsw.ef_search = 40; -- the default"
    assert example.explanation == "It sets the value."
    assert example.cards == (1,)


@pytest.mark.parametrize("depth", ["quick", "standard", "deep"])
def test_the_cost_of_a_run_is_bounded(depth):
    """Whatever models and pages say, a run asks no more than its depth allows."""
    many = {
        "questions": [
            {"question": f"Which pgvector setting {i}?", "search_query": f"pgvector setting {i}"}
            for i in range(50)
        ],
        "code_example_helps": True,
    }
    draft = "\n".join(f"- Statement number {i} [E1]." for i in range(500))

    def endless(prompt: str) -> dict[str, Any]:
        finding = research(prompt)["findings"][0]
        return {"findings": [finding] * 100, "missing": "pgvector setting for more"}

    models = Models(plan=many, research=endless, write=draft)
    models.answers["check"] = lambda prompt: check(prompt, "not stated")
    web = EndlessWeb()
    start(models, search=web, reader=web, depth=depth).run()

    limits = LIMITS[depth]
    rounds = limits.questions + limits.follow_ups
    assert len(web.queries) == rounds
    assert len(web.read_urls) <= limits.pages + limits.follow_ups * limits.follow_up_pages
    assert models.kinds().count("research") == rounds
    assert models.kinds().count("write") == 1
    assert models.kinds().count("check") <= 13
    assert models.kinds().count("repair") <= 3
