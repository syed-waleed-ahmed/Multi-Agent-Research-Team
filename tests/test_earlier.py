"""Tests for a run that builds on earlier ones: by continuing one, or with a memory."""

from __future__ import annotations

import copy
import json
from datetime import date
from typing import Any

import pytest

from research_team.earlier import EarlierRun, KnownFinding, recall, reusable_findings
from research_team.exceptions import NoSourcesError, RateLimitExceededError
from research_team.journal import Journal
from research_team.pages import Page
from research_team.pipeline import MAX_EVIDENCE_CHARS
from research_team.progress import EventType, ProgressEvent
from research_team.roles import Plan, Question
from research_team.search import Paper
from research_team.team import TeamSettings
from research_team.workflow import ResearchOptions, ResearchResult, complete
from tests.test_journal import USED_UP, Store
from tests.test_pipeline import BLOG, GUIDE, TEXT, Models, Reader, Search, research, start
from tests.test_team import system, user

DAY = "2026-11-03"
MEMORY = TeamSettings(memory=True)
RECALL = "https://recall.example/hnsw"
MORE = {
    **TEXT,
    RECALL: "The recall of HNSW falls with more filters. It was measured in 2026. "
    + "We like measuring things. " * 20,
}
FURTHER = Plan((Question("How good is the recall of HNSW?", "hnsw recall"),))
BOTH = "# Report\n\n## Summary\n\nThe default of ef_search is 40 [E1]. Filters cost recall [E3]."


def finish(models: Models, **options: Any) -> ResearchResult:
    events = options.setdefault("events", [])
    run = start(models, **options)
    return complete(run, ResearchOptions(depth="quick"), on_progress=events.append)


@pytest.fixture(scope="module")
def evidence() -> dict[str, Any]:
    """What a finished run stored, as it comes back from the database.

    Its pages have no day of their own, so the day on which the run finished counts.
    """
    stored = json.loads(json.dumps(finish(Models()).evidence))
    for page in stored["sources"]:
        page["accessed"] = None
    return stored


def continued(models: Models, evidence: dict[str, Any], **options: Any) -> ResearchResult:
    options.setdefault("search", Search(recall=RECALL))
    options.setdefault("reader", Reader(MORE))
    options.setdefault("continues", EarlierRun.of("pgvector", DAY, evidence))
    return finish(models, plan=options.pop("plan", FURTHER), **options)


def finding(statement: str, **fields: Any) -> KnownFinding:
    """A confirmed finding of an earlier run, through the evidence like any other."""
    fields = {"url": GUIDE, "question": "", "day": DAY, "text": statement, **fields}
    stored = {
        "questions": [{"text": fields["question"], "query": "", "gap": ""}],
        "sources": [{"url": fields["url"], "title": "Page", "kind": "web", "published": None}],
        "findings": [
            {
                "id": 1,
                "question": 0,
                "statement": statement,
                "quotes": [{"url": fields["url"], "text": fields["text"]}],
            }
        ],
        "statements": [{"outcome": "supported", "findings": [1]}],
    }
    (found,) = reusable_findings(stored, fields["day"], since="2026-01-01")
    return found


# --- continuing a run --------------------------------------------------------
def test_a_continued_run_keeps_the_findings_and_researches_only_the_new_question(evidence):
    before = copy.deepcopy(evidence)
    models, search = Models(write=BOTH), Search(recall=RECALL)

    result = continued(models, evidence, search=search)

    assert models.kinds() == ["research", "write", "check"]
    assert search.queries == ["hnsw recall"]
    # One report from both, and every statement of it was checked in this run.
    assert f"]({GUIDE}#" in result.report and f"]({RECALL}#" in result.report
    assert [s["outcome"] for s in result.evidence["statements"]] == ["supported", "supported"]
    prompt = user(models, "write")
    assert "Question: What is the default of ef_search?\n[E1]" in prompt
    assert "Further question: How good is the recall of HNSW?\n[E3]" in prompt
    assert evidence == before


def test_the_evidence_says_what_comes_from_the_earlier_run(evidence):
    result = continued(Models(write=BOTH), evidence)

    found = result.evidence
    assert [(q["text"], q["asked_on"]) for q in found["questions"]] == [
        ("What is the default of ef_search?", DAY),
        ("How does IVFFlat compare?", DAY),
        ("How good is the recall of HNSW?", None),
    ]
    assert {(f["id"], f["question"], f["found_on"]) for f in found["findings"]} == {
        (1, 0, DAY),
        (2, 1, DAY),
        (3, 2, None),
    }
    assert {(s["url"], s["number"], s["accessed"], s["reused"]) for s in found["sources"]} == {
        (GUIDE, 1, DAY, True),
        (BLOG, None, DAY, True),
        (RECALL, 2, date.today().isoformat(), False),
    }
    old = next(f for f in found["findings"] if f["id"] == 1)
    assert old["quotes"] == evidence["findings"][0]["quotes"]
    assert f"- **Continues:** the report of {DAY} on “pgvector”" in result.methodology
    assert f"2 of the findings, made on {DAY}. The pages of 2 of them" in result.methodology
    assert f"(`ef_search`), asked on {DAY}" in result.methodology
    assert result.search_queries == ("hnsw recall",)
    assert not result.citation_check.unmatched


def test_a_paper_stays_a_paper(evidence):
    """Its authors and journal are needed for the BibTeX file of the later report too."""
    evidence = copy.deepcopy(evidence)
    page = next(page for page in evidence["sources"] if page["url"] == GUIDE)
    paper = Paper(title="On ef_search", doi="10.1/x", authors=("Wu, L", "others"), year="2019")
    page |= {"accessed": "2026-10-01", "abstract": True, "paper": paper.to_dict()}

    result = continued(Models(write=BOTH), json.loads(json.dumps(evidence)))

    kept = next(page for page in result.evidence["sources"] if page["url"] == GUIDE)
    assert (kept["accessed"], kept["abstract"], kept["reused"]) == ("2026-10-01", True, True)
    assert kept["paper"] == paper.to_dict()
    cited = next(s for s in result.evidence["statements"] if "ef_search is 40" in s["text"])
    assert cited["origins"] == ["doi.org/10.1/x"]


def test_the_fact_checker_sees_an_old_quote_with_its_neighbours(evidence):
    models = Models(write="The default is 40 [E1].")

    continued(models, evidence)

    sheet = user(models, "check")
    assert "default of 40" in sheet and "Higher ef_search values are slower" in sheet


def test_kept_findings_are_reported_as_they_are_taken_over(evidence):
    events: list[ProgressEvent] = []

    continued(Models(write=BOTH), evidence, events=events)

    planned = next(e for e in events if e.type is EventType.STAGE_COMPLETED)
    reused = [e for e in events if e.type is EventType.FINDINGS_REUSED]
    assert len(planned.data["questions"]) == 3
    assert [(e.data["question"], e.data["found_on"]) for e in reused] == [(0, [DAY]), (1, [DAY])]
    assert reused[0].message == "1 earlier finding kept for: What is the default of ef_search?"
    assert reused[0].data["from_memory"] is False
    # The numbers of the questions are those of the plan for new findings too.
    (new,) = [e for e in events if e.type is EventType.FINDINGS]
    assert new.data["question"] == 2


def test_the_writer_learns_the_age_of_findings_from_another_day_only(evidence):
    older, same_day = Models(write=BOTH), Models(write=BOTH)
    continued(older, evidence)
    run = start(Models())
    continued(same_day, evidence, continues=EarlierRun.of("pgvector", run.today, evidence))

    assert f"(documentation, found on {DAY})" in user(older, "write")
    assert "the card of today counts" in system(older, "write")
    assert ", found on" not in user(same_day, "write")
    assert "the card of today counts" not in system(same_day, "write")
    for models in (older, same_day):
        assert "'Further question'" in system(models, "write")


def test_a_page_that_is_read_again_decides_about_its_old_quotes(evidence):
    new = {BLOG: "IVFFlat is gone. " * 30, GUIDE: f"News first. {TEXT[GUIDE]}"}
    models = Models(write="The default is 40 [E1]. It is older [E2].")
    events: list[ProgressEvent] = []

    # The search for the further question finds the same two pages.
    plan = Plan((Question("What is new about IVFFlat?", "ivfflat news"),))
    result = continued(
        models, evidence, search=Search(), reader=Reader(new), plan=plan, events=events
    )

    kept = {f["id"]: f for f in result.evidence["findings"]}
    assert 1 in kept and 2 not in kept  # the words of the second one are no longer there
    assert kept[1]["found_on"] == DAY  # where it is from, although its page is of today
    assert kept[1]["quotes"][0]["before"] == "News first."
    assert not any(source["reused"] for source in result.evidence["sources"])
    assert ", found on" not in user(models, "write")
    done = [e.data for e in events if e.type is EventType.STAGE_COMPLETED and "left_out" in e.data]
    assert [(data["reused"], data["left_out"]) for data in done] == [(1, 1)]


def test_an_open_question_is_closed_by_the_question_that_takes_it_up(evidence):
    evidence = copy.deepcopy(evidence)
    evidence["questions"][0]["gap"] = "recall of HNSW"
    evidence["questions"][1]["gap"] = "memory per row"

    result = continued(Models(write=BOTH), evidence)

    assert [q["gap"] for q in result.evidence["questions"]] == ["", "memory per row", ""]
    assert "- Memory per row" in result.report


def test_what_is_open_in_both_runs_is_named_once(evidence):
    evidence = copy.deepcopy(evidence)
    evidence["questions"][0]["gap"] = "recall above a billion rows"

    def still_open(prompt: str) -> dict[str, Any]:
        return {**research(prompt), "missing": "The recall above a billion rows"}

    result = continued(Models(write=BOTH, research=still_open), evidence)

    assert [q["gap"] for q in result.evidence["questions"]] == [
        "",
        "",
        "The recall above a billion rows",
    ]


def test_a_continued_run_can_be_continued(evidence):
    second = json.loads(json.dumps(continued(Models(write=BOTH), evidence).evidence))
    plan = Plan((Question("Which vector types are there?", "halfvec"),))

    third = continued(
        Models(write="One [E1]. Two [E3]. Three [E4]."),
        second,
        continues=EarlierRun.of("pgvector", "2026-12-01", second),
        plan=plan,
        search=Search(halfvec="https://t.example/"),
        reader=Reader({"https://t.example/": "A halfvec has half the size. " * 20}),
    ).evidence

    assert [(f["id"], f["found_on"]) for f in sorted(third["findings"], key=lambda f: f["id"])] == [
        (1, DAY),
        (2, DAY),
        (3, "2026-12-01"),
        (4, None),
    ]
    assert [q["asked_on"] for q in third["questions"]] == [DAY, DAY, "2026-12-01", None]


def test_without_an_answer_to_the_new_question_there_is_no_second_report(evidence):
    models = Models(research={"findings": [], "missing": "recall"})

    with pytest.raises(NoSourcesError):
        continued(models, evidence)

    assert "write" not in models.kinds()


def test_what_a_correction_found_is_kept_with_the_question_of_its_page(evidence):
    evidence = copy.deepcopy(evidence)
    quote = evidence["findings"][1]["quotes"][0]
    other = {**quote, "text": "It builds faster than HNSW and uses less memory."}
    evidence["findings"] += [
        {"id": 7, "question": None, "statement": "S", "quotes": [other]},
        {"id": 8, "question": None, "statement": "The same again", "quotes": [quote]},
    ]
    evidence["statements"] = [{"outcome": "corrected", "findings": [7]}]

    run = EarlierRun.of("T", DAY, evidence)

    # Those behind a confirmed statement come first: they are the last to be left out.
    assert [(card.number, card.question) for card in run.cards] == [(7, 1), (1, 0), (2, 1)]

    # A correction that only repeats the words of a finding confirms that finding.
    evidence["statements"] = [{"outcome": "corrected", "findings": [8]}]
    assert [card.number for card in EarlierRun.of("T", DAY, evidence).cards] == [2, 1, 7]


def test_the_writer_gets_no_more_than_one_request_can_hold(evidence):
    evidence = copy.deepcopy(evidence)
    evidence["findings"] = [
        {**evidence["findings"][0], "id": number, "statement": f"Fact {number} " + "x " * 190}
        for number in range(1, 200)
    ]
    models = Models(write="Recall [E200].")

    result = continued(models, evidence)

    assert len(user(models, "write")) < MAX_EVIDENCE_CHARS + 1_000
    kept = [f["id"] for f in result.evidence["findings"] if f["found_on"]]
    # The one that the earlier report rests on was confirmed.
    assert 1 in kept and 20 < len(kept) < 100
    assert 200 in [f["id"] for f in result.evidence["findings"]]


def test_a_stopped_run_goes_on_with_what_it_had_taken_over(evidence):
    store = Store()
    with pytest.raises(RateLimitExceededError):
        continued(Models(write=USED_UP), evidence, journal=Journal(store))

    models, search = Models(write=BOTH), Search()
    result = continued(models, evidence, search=search, reader=Reader({}), journal=Journal(store))

    assert models.kinds() == ["write", "check"] and search.queries == []
    assert len(result.evidence["findings"]) == 3


def test_a_plan_is_needed_to_continue(evidence):
    options = ResearchOptions(continues=EarlierRun.of("T", DAY, evidence))

    with pytest.raises(ValueError, match="needs a plan"):
        options.validate()


# --- memory ------------------------------------------------------------------
OLD = finding(
    "The ef_search limit was 1000 in version 0.4.",
    url="https://old.example/",
    question="Which values can ef_search have?",
)
OTHER = finding("Bloom filters have no false negatives.", url="https://bloom.example/")


def test_an_old_finding_is_offered_next_to_what_the_web_says_now():
    plain, models = Models(), Models(write="It is 40 [E2]. It was limited [E1].")
    search, events = Search(), []
    finish(plain)

    result = finish(models, settings=MEMORY, memory=(OTHER, OLD), search=search, events=events)

    # The same searches, and a Researcher who does not know about it.
    assert search.queries == ["ef_search", "ivfflat memory"]
    for number in (0, 1):
        assert user(models, "research", number) == user(plain, "research", number)
        assert system(models, "research", number) == system(plain, "research", number)
    # New findings come first.
    assert user(models, "write").index("[E2]") < user(models, "write").index("[E1]")
    assert f"[E1] {OLD.statement}\n    (web, found on {DAY})" in user(models, "write")
    assert "the card of today counts" in system(models, "write")
    assert "Further question" not in user(models, "write") + system(models, "write")
    assert [(f["id"], f["found_on"]) for f in result.evidence["findings"]] == [
        (2, None),
        (3, None),
        (1, DAY),
    ]
    (told,) = [e for e in events if e.type is EventType.FINDINGS_REUSED]
    assert told.data == {
        "question": 0,
        "statements": [OLD.statement],
        "found_on": [DAY],
        "from_memory": True,
    }
    assert "- **Memory:** findings of earlier runs were offered" in result.methodology


def test_a_memory_without_a_fitting_finding_changes_no_prompt():
    plain, models = Models(), Models()
    finish(plain)

    finish(models, settings=MEMORY, memory=(OTHER,))

    assert models.requests == plain.requests


def test_without_the_setting_the_memory_is_not_used():
    plain, models = Models(), Models()
    finish(plain)

    finish(models, memory=(OLD,))

    assert models.requests == plain.requests


def test_only_findings_without_a_doubt_and_of_the_last_weeks_are_reusable():
    places = {1: "supported", 2: "corrected", 3: "removed", 4: "unchecked"}
    sources = [
        {"url": f"https://p{n}.example/", "title": "T", "kind": "web", "published": None}
        for n in range(1, 8)
    ]
    sources[5]["accessed"] = "2026-10-01"
    evidence = {
        "questions": [{"text": "Q", "query": "q", "gap": ""}],
        "sources": sources,
        "findings": [
            {
                "id": n,
                "question": 0 if n != 2 else None,
                "statement": str(n),
                "quotes": [{"url": f"https://p{n}.example/", "text": str(n)}],
            }
            for n in range(1, 8)
        ],
        "statements": [
            *({"outcome": outcome, "findings": [n]} for n, outcome in places.items()),
            # The fifth is cited twice, and one of the two did not hold. Nobody cites the seventh.
            {"outcome": "supported", "findings": [5, 6]},
            {"outcome": "removed", "findings": [5]},
        ],
    }

    def reusable(since: str) -> list[str]:
        return [one.statement for one in reusable_findings(evidence, DAY, since=since)]

    assert reusable("2026-09-01") == ["1", "2", "6"]
    # Its page was last read long before the run that used it again.
    assert reusable("2026-11-01") == ["1", "2"]
    assert reusable("2026-12-01") == []


def test_a_question_gets_the_best_few_and_none_twice():
    question = Question("What limits the recall of HNSW?", "hnsw recall limits")
    memory = [
        finding("HNSW is an index.", url="https://a.example/"),
        finding("The recall of HNSW has limits.", url="https://b.example/"),
        finding("The recall of HNSW has limits.", url="https://www.b.example/"),
        *(finding(f"HNSW recall {n} of many.", url=f"https://c{n}.example/") for n in range(9)),
    ]

    found = recall(question, memory, known=set())

    assert found[0] is memory[1] and len(found) == 3
    assert memory[0] not in found and memory[2] not in found
    known = {quote.place for quote in memory[1].quotes}
    assert memory[1] not in recall(question, memory, known=known)


def test_a_finding_that_is_made_again_is_not_kept_twice():
    first = TEXT[GUIDE].split(". ")[0] + "."
    again = finding(first, url=GUIDE, question="What is the default of ef_search?")

    result = finish(Models(write="It is 40 [E2]."), settings=MEMORY, memory=(again,))

    assert [f["statement"] for f in result.evidence["findings"]].count(first) == 1


def test_a_site_that_is_left_out_is_left_out_of_the_memory_too():
    settings = TeamSettings(memory=True, blocked_sites=("old.example",))
    models = Models()

    finish(models, settings=settings, memory=(OLD,))

    assert OLD.statement not in user(models, "write")


def test_old_findings_alone_make_no_report():
    with pytest.raises(NoSourcesError):
        finish(Models(), settings=MEMORY, memory=(OLD,), reader=Reader({}))


def test_a_run_that_goes_on_is_offered_the_same_findings():
    """The run they came from can be deleted in the meantime."""
    store = Store()
    with pytest.raises(RateLimitExceededError):
        finish(Models(write=USED_UP), settings=MEMORY, memory=(OLD,), journal=Journal(store))

    models = Models(write="It is 40 [E2]. It was limited [E1].")
    finish(models, settings=MEMORY, memory=(), journal=Journal(store))

    assert models.kinds() == ["write", "check"]
    assert OLD.statement in user(models, "write")


def test_a_quote_over_several_sentences_is_found_again():
    words = "The ef_search setting has a default. Higher values are slower."
    known = finding("It has a default.", text=words, question="What is the default of ef_search?")
    page = f"Intro. {words} " + "More about other things. " * 20

    class Once:
        def read(self, url: str) -> Page:
            return Page(url, text=page)

    result = finish(
        Models(research={"findings": [{"sentences": [1], "statement": "Intro."}], "missing": ""}),
        settings=MEMORY,
        memory=(known,),
        reader=Once(),
    )

    (old,) = [f for f in result.evidence["findings"] if f["found_on"]]
    assert (old["quotes"][0]["text"], old["quotes"][0]["before"]) == (words, "Intro.")
    assert old["quotes"][0]["after"] == "More about other things."
