"""Tests for the evaluation in ``evals/`` (no network, no API keys)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from evals import runner, scoring, summary
from evals.topics import TOPIC_SETS, Point, Topic, find_missing_anchors, load_topics
from research_team.exceptions import NoSourcesError, RateLimitExceededError
from research_team.pages import Page
from research_team.progress import EventType, ProgressEvent
from research_team.report import CitationCheck
from research_team.search import SearchResult
from research_team.workflow import ResearchResult

URL = "https://docs.example.org/guide"
TOPIC = Topic(
    id="demo",
    kind="how-to",
    topic="A demo topic",
    points=(
        Point("a", "The default is 40.", URL, "default is 40"),
        Point("b", "It is written in C.", URL, "written in C"),
    ),
)


# --------------------------------------------------------------------------- #
# The topics
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("name", "count"), [("test", 12), ("dev", 8)])
def test_every_set_is_complete_and_every_point_has_a_source(name, count):
    topics = load_topics(TOPIC_SETS[name])

    assert len({topic.id for topic in topics}) == len(topics) == count
    for topic in topics:
        assert len(topic.points) >= 5, topic.id
        assert len({point.id for point in topic.points}) == len(topic.points)
        for point in topic.points:
            assert point.text.endswith("."), point.id
            assert point.source.startswith("https://"), point.id
            assert 2 <= len(point.anchor.split()) <= 15, point.id


def test_tuning_topics_and_test_topics_have_no_source_in_common():
    """A prompt fitted to a test topic's page would make the scores worthless."""
    test, dev = (load_topics(path) for path in TOPIC_SETS.values())

    assert not {t.id for t in test} & {t.id for t in dev}
    assert not {p.source for t in test for p in t.points} & {
        p.source for t in dev for p in t.points
    }


@pytest.mark.parametrize("path", TOPIC_SETS.values(), ids=list(TOPIC_SETS))
def test_the_topics_do_not_give_their_own_points_away(path):
    for topic in load_topics(path):
        for point in topic.points:
            assert point.text.rstrip(".").lower() not in topic.topic.lower()


def test_a_point_whose_source_no_longer_says_it_is_reported():
    pages = {URL: Page(URL, text="By default, the default is 40 rows.")}

    problems = find_missing_anchors([TOPIC], pages.__getitem__)

    assert problems == [f"demo/b: the words are not on {URL}"]


def test_a_source_that_cannot_be_read_is_reported():
    problems = find_missing_anchors([TOPIC], lambda url: Page(url, error="HTTP 500"))

    assert problems[0] == f"demo/a: {URL} could not be read (HTTP 500)"


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def points(*entries: dict) -> dict[str, str]:
    answer = json.dumps({"verdicts": list(entries)})
    scored = scoring.score_points("The default is 40 here.", TOPIC, lambda s, u: answer)
    return {point.id: point.verdict for point in scored}


def test_a_point_counts_only_with_words_from_the_report():
    assert points(
        {"id": 1, "verdict": "covered", "quote": "the default is 40"},
        {"id": 2, "verdict": "covered", "quote": "it is written in C"},
    ) == {"a": "covered", "b": "unconfirmed"}


def test_missing_points_need_no_quote_and_unknown_verdicts_are_not_trusted():
    assert points({"id": 1, "verdict": "missing"}, {"id": 2, "verdict": "great"}) == {
        "a": "missing",
        "b": "unconfirmed",
    }


def test_the_judge_does_not_see_the_quotes_in_the_links():
    asked: list[str] = []

    def ask(system: str, user: str) -> str:
        asked.append(user)
        return "{}"

    scoring.score_points(
        f"It is so. [[1]]({URL}#:~:text=The%20default%20is,40.) Really.", TOPIC, ask
    )

    assert f"It is so. [[1]]({URL}) Really." in asked[0]


def test_the_judge_is_not_told_which_system_wrote_the_report():
    seen: list[str] = []

    def ask(system: str, user: str) -> str:
        seen.append(system + user)
        return "{}"

    scoring.score_points("Some report.", TOPIC, ask)

    assert "agent" not in seen[0].lower()
    assert "The default is 40." in seen[0]


def test_the_points_are_marked_several_times_because_one_judge_answer_varies():
    answers = iter(["covered", "partial", "covered"])

    def ask(system: str, user: str) -> str:
        entry = {"id": 1, "verdict": next(answers), "quote": "the default is 40"}
        return json.dumps({"verdicts": [entry, {"id": 2, "verdict": "missing"}]})

    rounds = scoring.score_rounds("The default is 40 here.", TOPIC, ask, rounds=3)

    assert [[point.verdict for point in marked] for marked in rounds] == [
        ["covered", "missing"],
        ["partial", "missing"],
        ["covered", "missing"],
    ]
    assert scoring.mean_coverage(rounds) == pytest.approx((0.5 + 0.25 + 0.5) / 3)


def test_coverage_gives_half_a_mark_for_a_partial_point():
    scored = [
        scoring.ScoredPoint("a", "covered"),
        scoring.ScoredPoint("b", "partial"),
        scoring.ScoredPoint("c", "missing"),
        scoring.ScoredPoint("d", "contradicted"),
    ]

    assert scoring.coverage(scored) == pytest.approx(0.375)


def test_the_paired_interval_is_repeatable_and_contains_the_mean():
    differences = [0.1, 0.2, -0.05, 0.15, 0.0, 0.1]

    first = scoring.paired_interval(differences)

    assert first == scoring.paired_interval(differences)
    assert first.low < first.mean < first.high
    assert first.mean == pytest.approx(sum(differences) / 6)
    assert (first.better, first.worse, first.equal) == (4, 1, 1)


def test_no_pairs_gives_no_interval():
    assert scoring.paired_interval([]) is None


# --------------------------------------------------------------------------- #
# The runner
# --------------------------------------------------------------------------- #
def result(topic: str = "A demo topic", report: str | None = None) -> ResearchResult:
    return ResearchResult(
        topic=topic,
        report=report or f"- The default is 40. [docs]({URL})\n\n```python\nx = 1\n```\n",
        model="m",
        duration_seconds=12.0,
        token_usage={"total_tokens": 900, "successful_requests": 3},
        provider="Groq",
        research_notes="notes",
        sources=(SearchResult("Guide", URL, "a snippet from the page"),),
        search_queries=("q1", "q2"),
        citation_check=CitationCheck(matched=[URL]),
    )


def test_reports_are_saved_once_and_not_paid_for_twice(tmp_path):
    calls: list[str] = []

    def system(topic: str, on_progress, journal) -> ResearchResult:
        calls.append(topic)
        return result(topic)

    systems = {"three_agents": system, "single_agent": system}
    first = runner.generate([TOPIC], systems, tmp_path)
    second = runner.generate([TOPIC], systems, tmp_path)

    assert (first.done, first.stopped) == (2, "")
    assert second.done == 0
    assert len(calls) == 2
    saved = json.loads((tmp_path / "runs" / "demo.three_agents.json").read_text("utf-8"))
    assert saved["tokens"] == 900
    assert saved["searches"] == 2
    assert saved["sources"] == [{"title": "Guide", "url": URL}]
    assert saved["python_blocks"] == [1, 1]


def test_a_used_up_quota_stops_the_run_and_keeps_what_is_done(tmp_path):
    def limited(topic: str, on_progress, journal) -> ResearchResult:
        raise RateLimitExceededError("tokens per day")

    systems = {"three_agents": lambda t, p, j: result(t), "single_agent": limited}
    outcome = runner.generate([TOPIC], systems, tmp_path)

    assert outcome.done == 1
    assert "tokens per day" in outcome.stopped
    assert [path.name for path in (tmp_path / "runs").iterdir()] == ["demo.three_agents.json"]


def _stopped_once(error: Exception, asked: list[str]):
    """A system that asks two questions; the first time, it stops before the second."""

    def system(topic: str, observe, journal) -> ResearchResult:
        for question in ("first", "second"):
            key = journal.key("chat", question)
            if journal.get(key) is None:
                asked.append(question)
                if asked == ["first", "second"]:
                    raise error
                observe(ProgressEvent(EventType.QUOTA_WAIT, None, "wait", {"delay_seconds": 2.0}))
                journal.put(key, "answer")
        return replace(result(topic), duration_seconds=10.0)

    return system


def test_a_report_that_the_quota_stopped_goes_on_without_asking_again(tmp_path, monkeypatch):
    clock = iter([100.0, 130.0, 200.0, 210.0])
    monkeypatch.setattr(runner.time, "perf_counter", lambda: next(clock))
    asked: list[str] = []
    systems = {summary.CURRENT: _stopped_once(RateLimitExceededError("tokens per day"), asked)}

    first = runner.generate([TOPIC], systems, tmp_path)
    second = runner.generate([TOPIC], systems, tmp_path)

    assert (first.done, second.done) == (0, 1)
    assert asked == ["first", "second", "second"]
    saved = json.loads((tmp_path / "runs" / "demo.version_3.json").read_text("utf-8"))
    assert saved["seconds"] == 40.0  # 30 until the last answer of the first part, and 10
    assert saved["active_seconds"] == 36.0
    assert not list((tmp_path / "unfinished").iterdir())


def test_the_text_of_any_page_can_be_kept(tmp_path):
    path = tmp_path / "demo.journal.json"
    runner._KeptWork(path).save("research:1:1", "caf\u00e9 \ud83d")

    assert runner._KeptWork(path).load() == {"research:1:1": "caf\u00e9 ?"}


def test_a_report_that_cannot_succeed_starts_anew(tmp_path):
    asked: list[str] = []
    systems = {summary.CURRENT: _stopped_once(NoSourcesError("nothing found"), asked)}

    assert "nothing found" in runner.generate([TOPIC], systems, tmp_path).stopped
    assert runner.generate([TOPIC], systems, tmp_path).done == 1
    assert asked == ["first", "second", "first", "second"]


def test_the_run_stops_before_it_eats_into_the_reserve(tmp_path):
    left = iter([None, 40, 29])
    systems = {"three_agents": lambda t, p, j: result(t), "single_agent": lambda t, p, j: result(t)}
    topics = [TOPIC, Topic("other", "k", "t", TOPIC.points)]

    outcome = runner.generate(
        topics, systems, tmp_path, requests_left=lambda: next(left), reserve=30
    )

    assert outcome.done == 2
    assert "29 model requests left" in outcome.stopped


def test_the_system_that_goes_first_alternates():
    topics = [Topic(str(n), "k", f"t{n}", TOPIC.points) for n in range(4)]

    order = [system for _, system in runner.schedule(topics, ["x", "y"])]

    assert order == ["x", "y", "y", "x", "x", "y", "y", "x"]


def test_scores_are_saved_without_the_text_of_the_cited_pages(tmp_path):
    runner.generate([TOPIC], {"three_agents": lambda t, p, j: result(t)}, tmp_path)

    def ask(system: str, user: str) -> str:
        quote = "the default is 40"
        verdict = "covered" if "points" in system.lower() else "supported"
        return json.dumps({"verdicts": [{"id": 1, "verdict": verdict, "quote": quote}]})

    page = Page(URL, text="In this product the default is 40 for everyone.")
    outcome = runner.score([TOPIC], tmp_path, ask=ask, fetch=lambda url: page, judge="judge-m")

    assert outcome.done == 1
    saved = json.loads((tmp_path / "scores" / "demo.three_agents.json").read_text("utf-8"))
    assert saved["judge"] == "judge-m"
    assert saved["points"] == [
        {"id": "a", "verdicts": ["covered"] * 3},
        {"id": "b", "verdicts": ["unconfirmed"] * 3},
    ]
    assert saved["claims"][0]["verdict"] == "supported"
    assert "quote" not in saved["claims"][0]
    assert runner.score([TOPIC], tmp_path, ask=ask, fetch=lambda url: page, judge="j").done == 0


def test_scoring_goes_on_where_the_quota_stopped_it(tmp_path):
    runner.generate([TOPIC], {"three_agents": lambda t, p, j: result(t)}, tmp_path)
    page = Page(URL, text="In this product the default is 40 for everyone.")
    asked: list[str] = []

    def ask(system: str, user: str) -> str:
        if len(asked) == quota:
            raise RateLimitExceededError("used up")
        asked.append(user)
        # The judge changes its mind, so that an answer used twice would show.
        verdict = "covered" if len(asked) == 1 else "partial"
        entry = {"id": 1, "verdict": verdict, "quote": "the default is 40"}
        return json.dumps({"verdicts": [entry]})

    def score():
        return runner.score([TOPIC], tmp_path, ask=ask, fetch=lambda url: page, judge="judge-m")

    quota = 2
    assert "quota reached" in score().stopped
    assert not (tmp_path / "scores").exists()
    quota = 100
    assert score().done == 1

    saved = json.loads((tmp_path / "scores" / "demo.three_agents.json").read_text("utf-8"))
    assert saved["points"][0]["verdicts"] == ["covered", "partial", "partial"]
    assert len(asked) == 4, "three rounds for the points and one batch of claims"
    assert not list(tmp_path.glob("unfinished/*")), "only a stopped report keeps its answers"


def test_answers_of_another_judge_are_not_used_again(tmp_path):
    runner.generate([TOPIC], {"three_agents": lambda t, p, j: result(t)}, tmp_path)
    page = Page(URL, text="In this product the default is 40 for everyone.")
    asked: list[str] = []

    def ask(system: str, user: str) -> str:
        if len(asked) == quota:
            raise RateLimitExceededError("used up")
        asked.append(user)
        return '{"verdicts": []}'

    quota = 2
    runner.score([TOPIC], tmp_path, ask=ask, fetch=lambda url: page, judge="one")
    quota = 100
    runner.score([TOPIC], tmp_path, ask=ask, fetch=lambda url: page, judge="two")

    assert len(asked) == 2 + 4


# --------------------------------------------------------------------------- #
# The summary
# --------------------------------------------------------------------------- #
def write(folder, name: str, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def saved_run(tmp_path, topic: str, system: str, verdicts: list[str], claims: list[str]) -> None:
    write(
        tmp_path / "runs",
        f"{topic}.{system}",
        {
            "topic_id": topic,
            "system": system,
            "model": "m",
            "tokens": 1000 if system == "single_agent" else 2000,
            "requests": 4,
            "searches": 2,
            "active_seconds": 10.0,
            "python_blocks": [1, 1],
            "links": {"matched": 2, "unmatched": 0},
        },
    )
    write(
        tmp_path / "scores",
        f"{topic}.{system}",
        {
            "topic_id": topic,
            "system": system,
            "judge": "judge-m",
            "points": [{"id": str(i), "verdicts": [v] * 3} for i, v in enumerate(verdicts)],
            "claims": [{"text": "t", "urls": [URL], "verdict": v} for v in claims],
            "claims_skipped": 0,
        },
    )


def test_the_summary_compares_the_systems_topic_by_topic(tmp_path):
    for topic in ("one", "two", "three"):
        saved_run(tmp_path, topic, "three_agents", ["covered", "covered"], ["supported"] * 2)
        saved_run(
            tmp_path, topic, "single_agent", ["covered", "missing"], ["supported", "unsupported"]
        )

    text = summary.render(tmp_path)

    assert "| Points covered | 100% | 50% |" in text
    assert "| Cited claims the page supports | 6 of 6 (100%) | 3 of 6 (50%) |" in text
    assert "| Tokens per report | 2,000 | 1,000 |" in text
    assert "+0.500" in text
    assert "3 topics" in text


def test_small_averages_keep_a_decimal(tmp_path):
    for topic in ("one", "two"):
        for system in ("three_agents", "single_agent"):
            saved_run(tmp_path, topic, system, ["covered"], ["supported"])
    path = tmp_path / "runs" / "two.single_agent.json"
    path.write_text(
        json.dumps(json.loads(path.read_text("utf-8")) | {"requests": 3, "searches": 1}), "utf-8"
    )

    text = summary.render(tmp_path)

    assert "| Model requests per report | 4.0 | 3.5 |" in text
    assert "| Searches per report | 2.0 | 1.5 |" in text


def test_the_summary_says_how_steady_the_judge_was(tmp_path):
    for system in ("three_agents", "single_agent"):
        saved_run(tmp_path, "one", system, ["covered"], ["supported"])
    path = tmp_path / "scores" / "one.three_agents.json"
    data = json.loads(path.read_text("utf-8"))
    data["points"] = [
        {"id": "0", "verdicts": ["covered", "covered", "covered"]},
        {"id": "1", "verdicts": ["covered", "partial", "missing"]},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")

    text = summary.render(tmp_path)

    assert "| Points covered | 75% | 100% |" in text
    assert "same verdict in every round for 2 of 3 points" in text


def test_reports_without_a_single_cited_statement_are_counted(tmp_path):
    saved_run(tmp_path, "one", "three_agents", ["covered"], [])
    saved_run(tmp_path, "one", "single_agent", ["covered"], ["supported", "partial"])

    text = summary.render(tmp_path)

    assert "| Statements with a citation, per report | 0.0 | 2.0 |" in text
    assert "| Reports without any | 1 | 0 |" in text


def test_only_topics_with_both_systems_are_compared(tmp_path):
    saved_run(tmp_path, "one", "three_agents", ["covered"], ["supported"])
    saved_run(tmp_path, "one", "single_agent", ["covered"], ["supported"])
    saved_run(tmp_path, "two", "three_agents", ["missing"], ["unsupported"])

    text = summary.render(tmp_path)

    assert "1 topic" in text
    assert "| Points covered | 100% | 100% |" in text


def test_a_summary_without_finished_pairs_says_so(tmp_path):
    assert "No topic has been scored for every system yet." in summary.render(tmp_path)


def test_a_new_version_is_compared_with_the_saved_reports_of_the_old_one(tmp_path):
    new, old = tmp_path / "new", tmp_path / "old"
    saved_run(new, "one", summary.CURRENT, ["covered", "covered"], ["supported"])
    for system in ("three_agents", "single_agent"):
        saved_run(old, "one", system, ["covered", "missing"], ["partial"])

    text = summary.render(new, old)

    assert "| Version 3 | Three agents (version 2) | One agent (version 2) |" in text
    assert "| Points covered | 100% | 50% | 50% |" in text
    assert "Version 3 minus three agents (version 2)" in text
    assert "Version 3 minus one agent (version 2)" in text


def test_one_system_alone_is_shown_without_differences(tmp_path):
    saved_run(tmp_path, "one", summary.CURRENT, ["covered"], ["supported"])

    text = summary.render(tmp_path)

    assert "| Points covered | 100% |" in text
    assert "minus" not in text


def test_waits_for_the_quota_are_no_work(tmp_path):
    def system(topic, observe, journal):
        for kind in (EventType.RETRY, EventType.QUOTA_WAIT):
            observe(ProgressEvent(kind, None, "wait", {"delay_seconds": 2.0}))
        observe(ProgressEvent(EventType.PROVIDER_FALLBACK, None, "small -> large"))
        return replace(result(topic), duration_seconds=10.0)

    runner.generate([TOPIC], {summary.CURRENT: system}, tmp_path)

    saved = json.loads((tmp_path / "runs" / "demo.version_3.json").read_text("utf-8"))
    assert saved["active_seconds"] == 6.0
    assert saved["model_changes"] == ["small -> large"]
