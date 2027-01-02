"""Runs that build on earlier ones of their workspace, through the HTTP API."""

from __future__ import annotations

import copy
import threading
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from research_team.exceptions import NoSourcesError
from research_team.roles import Plan, Question
from research_team.web import repository as repo
from research_team.web.models import ResearchJob, ResearchResultRow
from research_team.workflow import complete
from tests.test_earlier import BOTH, MORE, RECALL
from tests.test_journal import USED_UP
from tests.test_pipeline import GUIDE, Models, Reader, Search
from tests.test_pipeline import start as start_run
from tests.test_team import user
from tests.test_workspaces import DONE, RESEARCH, finished, new_key, start
from tests.web_helpers import EVIDENCE, FakeRunner, make_app, wait_for_status

FURTHER = {
    "questions": [{"text": "How good is the recall of HNSW?", "query": "hnsw recall"}],
    "code": False,
}
MEMORY = {"memory": True}
LIMITS = {"jobs_per_ip_per_hour": 50, "jobs_per_ip_per_day": 50}


class Engine:
    """The real pipeline as the runner of the app; only models, search and pages are scripted."""

    def __init__(self, **answers: Any) -> None:
        self.models = Models(**answers)
        self.search = Search(recall=RECALL)

    def __call__(self, topic, config, options, *, on_progress, control, max_report_chars, journal):
        run = start_run(
            self.models,
            search=self.search,
            reader=Reader(MORE),
            control=control,
            events=SimpleNamespace(append=on_progress),
            journal=journal,
            plan=options.plan,
            settings=options.team,
            continues=options.continues,
            memory=options.memory,
        )
        return complete(run, options, on_progress=on_progress, max_report_chars=max_report_chars)


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def client(runner):
    with TestClient(make_app(runner, **LIMITS)) as test_client:
        yield test_client


def error_of(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]["code"]


def go_on(client: TestClient, run_id: str, key: dict[str, str], **body: Any) -> Any:
    request = {"topic": "More of it", "continues": run_id, "plan": FURTHER, **body}
    return client.post(RESEARCH, json=request, headers=key)


def column(client: TestClient, job_id: str, name: str) -> Any:
    with client.app.state.web.db.session() as session:
        return getattr(session.get(ResearchJob, job_id), name)


def change(client: TestClient, job_id: str, **fields: Any) -> None:
    with client.app.state.web.db.session() as session:
        job = session.get(ResearchJob, job_id)
        for name, value in fields.items():
            setattr(job, name, value)


def change_evidence(client: TestClient, job_id: str, evidence: dict[str, Any] | None) -> None:
    with client.app.state.web.db.session() as session:
        row = session.get(ResearchResultRow, job_id)
        row.payload = {**row.payload, "evidence": evidence}


# --- continuing a run --------------------------------------------------------
def test_further_questions_lead_to_one_report_from_both_runs():
    engine, key = Engine(), new_key()
    with TestClient(make_app(engine, **LIMITS)) as client:
        first = finished(client, "pgvector", key, depth="quick")
        before = client.get(f"{RESEARCH}/{first}", headers=key).json()
        engine.models.answers["write"] = BOTH

        answer = go_on(client, first, key, depth="quick")
        created = answer.json()
        wait_for_status(client, created["id"], {"succeeded"})

        assert answer.status_code == 202
        detail = client.get(f"{RESEARCH}/{created['id']}", headers=key).json()
        day = before["finished_at"][:10]
        earlier = {"id": first, "topic": "pgvector", "finished_on": day}
        assert created["continues"] == detail["continues"] == earlier
        assert engine.search.queries == ["ef_search", "ivfflat memory", "hnsw recall"]
        result = detail["result"]
        assert f"]({GUIDE}#" in result["report_markdown"]
        assert f"]({RECALL}#" in result["report_markdown"]
        assert [q["asked_on"] for q in result["evidence"]["questions"]] == [day, day, None]
        assert [f["found_on"] for f in result["evidence"]["findings"]] == [None, day, day]
        assert before["result"]["evidence"]["questions"][0]["asked_on"] is None
        # The earlier run is as it was, and what was copied for the new one is not needed now.
        assert client.get(f"{RESEARCH}/{first}", headers=key).json() == before
        assert column(client, created["id"], "kept") is None

        log = client.get(f"{RESEARCH}/{created['id']}/log").json()
        assert [e["data"]["from_memory"] for e in log if e["type"] == "findings_reused"] == [
            False,
            False,
        ]
        listed = client.get(RESEARCH, headers=key).json()["runs"]
        assert [run["continues"] for run in listed] == [earlier, None]
        # The figures count what each run did itself, the source list what its report rests on.
        assert [(run["stats"]["pages_read"], run["stats"]["pages_cited"]) for run in listed] == [
            (1, 1),
            (2, 1),
        ]
        figures = client.get("/api/v1/analytics", headers=key).json()
        assert (figures["pages_read"], figures["searches"]) == (3, 3)
        sources = client.get("/api/v1/sources", headers=key).json()["sources"]
        assert {s["url"]: len(s["runs"]) for s in sources}[GUIDE] == 2


def test_only_the_new_questions_are_the_plan(client, runner):
    key = new_key()
    first = finished(client, "A topic", key)

    job_id = go_on(client, first, key).json()["id"]
    wait_for_status(client, job_id, DONE)

    options = runner.calls[1]["options"]
    assert options.plan == Plan((Question("How good is the recall of HNSW?", "hnsw recall"),))
    assert [question.text for question in options.continues.questions] == ["What is it?"]
    assert [card.statement for card in options.continues.cards] == ["It is a guide."]
    assert options.memory == ()
    assert runner.calls[0]["options"].continues is None


def test_a_run_that_cannot_be_continued_is_refused_and_costs_nothing(client, runner):
    key = new_key()
    first, old = finished(client, "A topic", key), finished(client, "An old one", key)
    others = finished(client, "Of somebody else", new_key())
    without = finished(client, "Without a workspace", {})
    change_evidence(client, old, None)
    runner.error = NoSourcesError()
    failed = finished(client, "Failed", key)
    runner.error, runner.gate = None, threading.Event()
    at_work = start(client, "At work", key)["id"]
    used = client.get("/api/v1/usage").json()["jobs_today"]

    assert error_of(go_on(client, "0" * 32, key)) == (404, "not_found")
    assert error_of(go_on(client, others, key)) == (404, "not_found")
    assert error_of(go_on(client, without, key)) == (404, "not_found")
    assert error_of(go_on(client, first, new_key())) == (404, "not_found")
    assert error_of(go_on(client, first, {})) == (401, "workspace_required")
    assert error_of(go_on(client, old, key)) == (409, "no_evidence")
    assert error_of(go_on(client, failed, key)) == (409, "not_ready")
    assert error_of(go_on(client, at_work, key)) == (409, "not_ready")
    assert error_of(go_on(client, first, key, plan=None)) == (422, "plan_required")
    many = {"questions": FURTHER["questions"] * 3}
    assert error_of(go_on(client, first, key, plan=many, depth="quick")) == (
        422,
        "too_many_questions",
    )
    change(client, first, expires_at=repo.utcnow())
    assert error_of(go_on(client, first, key)) == (404, "not_found")
    change(client, first, pinned=True)
    assert go_on(client, first, key).status_code == 202

    assert client.get("/api/v1/usage").json()["jobs_today"] == used + 1
    runner.gate.set()


def test_evidence_without_the_fields_for_earlier_runs_is_enough(client, runner):
    """Reports of 3.0 have findings and quotes, and nothing about earlier runs."""
    key = new_key()
    first = finished(client, "A topic", key)
    older = copy.deepcopy(EVIDENCE)
    del older["questions"][0]["asked_on"]
    del older["sources"][0]["accessed"], older["sources"][0]["reused"]
    (found,) = older["findings"]
    del found["found_on"], found["quotes"][0]["before"], found["quotes"][0]["after"]
    change_evidence(client, first, older)

    job_id = go_on(client, first, key, team=MEMORY).json()["id"]
    wait_for_status(client, job_id, {"succeeded"})

    options = runner.calls[1]["options"]
    assert len(options.continues.cards) == len(options.memory) == 1
    shown = client.get(f"{RESEARCH}/{first}/result").json()["evidence"]["findings"][0]
    assert (shown["found_on"], shown["quotes"][0]["before"]) == (None, "")


def test_the_earlier_run_can_be_deleted_before_the_new_one_has_started(client, runner):
    key = new_key()
    first = finished(client, "A topic", key)
    runner.gate = threading.Event()
    start(client, "Keeps the worker busy", key)
    waiting = go_on(client, first, key, topic="Waits").json()
    assert waiting["status"] == "queued"

    assert client.delete(f"{RESEARCH}/{first}", headers=key).status_code == 204
    runner.gate.set()
    wait_for_status(client, waiting["id"], {"succeeded"})

    assert len(runner.calls[2]["options"].continues.cards) == 1
    shown = client.get(f"{RESEARCH}/{waiting['id']}", headers=key).json()["continues"]
    assert shown == {**waiting["continues"], "id": None}
    assert shown["topic"] == "A topic"


def test_a_shared_report_does_not_open_the_run_before_it(client):
    key = new_key()
    first = finished(client, "A topic", key)
    job_id = go_on(client, first, key).json()["id"]
    wait_for_status(client, job_id, {"succeeded"})
    path = f"{RESEARCH}/{job_id}"

    for url in (path, f"{path}/status"):
        assert client.get(url, headers=key).json()["continues"]["id"] == first
        for headers in ({}, new_key()):
            shown = client.get(url, headers=headers)
            assert shown.json()["continues"]["id"] is None
            assert shown.json()["continues"]["topic"] == "A topic"
            assert first not in shown.text
    for part in ("log", "result", "download?format=json", "download"):
        assert first not in client.get(f"{path}/{part}").text


def test_a_continued_run_that_stopped_goes_on_without_the_earlier_one():
    engine, key = Engine(), new_key()
    with TestClient(make_app(engine, **LIMITS)) as client:
        first = finished(client, "pgvector", key, depth="quick")
        engine.models.answers["write"] = USED_UP
        job_id = go_on(client, first, key, depth="quick").json()["id"]
        stopped = wait_for_status(client, job_id, DONE)
        assert (stopped["error"]["code"], stopped["resumable"]) == ("rate_limited", True)
        assert column(client, job_id, "kept")
        client.delete(f"{RESEARCH}/{first}", headers=key)
        engine.models.answers["write"] = BOTH
        searches, requests = len(engine.search.queries), len(engine.models.requests)

        assert client.post(f"{RESEARCH}/{job_id}/resume", headers=key).status_code == 202
        wait_for_status(client, job_id, {"succeeded"})

        assert len(engine.search.queries) == searches
        assert engine.models.kinds()[requests:] == ["write", "check"]
        evidence = client.get(f"{RESEARCH}/{job_id}/result").json()["evidence"]
        assert [finding["id"] for finding in evidence["findings"]] == [3, 1, 2]
        assert column(client, job_id, "kept") is None


def test_a_cancelled_continuation_can_be_taken_up_again(client, runner):
    key = new_key()
    first = finished(client, "A topic", key)
    runner.gate = threading.Event()
    job_id = go_on(client, first, key).json()["id"]
    wait_for_status(client, job_id, {"running"})

    cancelled = client.post(f"{RESEARCH}/{job_id}/cancel", headers=key)
    assert (cancelled.status_code, cancelled.json()["continues"]["id"]) == (202, first)
    wait_for_status(client, job_id, {"cancelled"})
    runner.gate.set()
    resumed = client.post(f"{RESEARCH}/{job_id}/resume", headers=key)
    assert (resumed.status_code, resumed.json()["continues"]["id"]) == (202, first)
    wait_for_status(client, job_id, {"succeeded"})

    given = [call["options"].continues for call in runner.calls[1:]]
    assert len(given) == 2 and given[0].cards[0].statement == given[1].cards[0].statement


def test_a_run_that_cannot_go_on_keeps_no_copy(client, runner):
    key = new_key()
    first = finished(client, "A topic", key)
    runner.error = NoSourcesError()

    job_id = go_on(client, first, key).json()["id"]
    stopped = wait_for_status(client, job_id, DONE)

    assert (stopped["error"]["code"], stopped["resumable"]) == ("no_sources", False)
    assert column(client, job_id, "kept") is None
    client.delete(f"{RESEARCH}/{job_id}", headers=key)
    assert column(client, job_id, "continues") is None  # the row stays for the quota


def test_a_continued_run_counts_like_any_other():
    key = new_key()
    with TestClient(make_app(jobs_per_ip_per_hour=2)) as client:
        first = finished(client, "A topic", key)
        wait_for_status(client, go_on(client, first, key).json()["id"], DONE)

        answer = go_on(client, first, key, topic="Another one")

        assert error_of(answer) == (429, "hourly_limit")
        assert client.get("/api/v1/usage").json()["jobs_today"] == 2


def test_the_same_continuation_is_answered_from_the_cache_of_its_workspace(runner):
    key = new_key()
    with TestClient(make_app(runner, result_cache_ttl_hours=24, **LIMITS)) as client:
        first = finished(client, "A topic", key)
        job_id = go_on(client, first, key).json()["id"]
        wait_for_status(client, job_id, {"succeeded"})

        again = go_on(client, first, key)
        alone = start(client, "More of it", key, plan=FURTHER)

        assert (again.status_code, again.json()["id"], again.json()["cached"]) == (
            200,
            job_id,
            True,
        )
        assert alone["cached"] is False


def test_a_retry_finds_its_run_when_the_earlier_one_is_gone(client):
    key = new_key()
    first = finished(client, "A topic", key)
    retried = {**key, "Idempotency-Key": "retry-0001"}
    job_id = go_on(client, first, retried).json()["id"]
    wait_for_status(client, job_id, DONE)
    client.delete(f"{RESEARCH}/{first}", headers=key)

    answer = go_on(client, first, retried)

    assert (answer.status_code, answer.json()["id"]) == (200, job_id)


# --- memory ------------------------------------------------------------------
def remembered(runner: FakeRunner) -> list[str]:
    """The topics of the runs whose findings the last run was offered."""
    return [finding.question for finding in runner.calls[-1]["options"].memory]


def evidence_of(topic: str, **statement: Any) -> dict[str, Any]:
    evidence = copy.deepcopy(EVIDENCE)
    evidence["questions"][0]["text"] = topic
    evidence["statements"][0].update(statement)
    return evidence


def with_runs(client: TestClient, key: dict[str, str], *names: str) -> dict[str, str]:
    runs = {name: finished(client, name, key) for name in names}
    for name, run_id in runs.items():
        change_evidence(client, run_id, evidence_of(name))
    return runs


def test_the_memory_is_off_until_it_is_switched_on(client, runner):
    key = new_key()
    with_runs(client, key, "First")

    finished(client, "Off", key)
    assert remembered(runner) == []

    finished(client, "Switched on", key, team=MEMORY)
    # "Off" has evidence too, with the question of every scripted run.
    assert remembered(runner) == ["What is it?", "First"]
    assert runner.calls[-1]["options"].team.memory is True
    shown = client.get(RESEARCH, headers=key).json()["runs"]
    assert [bool(run["options"]["team"]) for run in shown] == [True, False, False]


def test_the_switch_can_be_saved_with_the_team(client, runner):
    key = new_key()
    with_runs(client, key, "First")

    saved = client.put("/api/v1/team", json=MEMORY, headers=key).json()

    assert saved["memory"] is True
    assert client.get("/api/v1/team", headers=key).json() == saved
    # It is the default of the form, and a run does only what its own request says.
    finished(client, "A run", key)
    assert remembered(runner) == []


def test_the_memory_ends_at_the_workspace(client, runner):
    with_runs(client, new_key(), "Of somebody else")
    with_runs(client, {}, "Without a workspace")
    key = new_key()
    with_runs(client, key, "Own")

    finished(client, "Switched on", key, team=MEMORY)
    assert remembered(runner) == ["Own"]

    finished(client, "Switched on", new_key(), team=MEMORY)
    assert remembered(runner) == []
    answer = client.post(RESEARCH, json={"topic": "A topic", "team": MEMORY})
    assert error_of(answer) == (401, "workspace_required")


def test_only_what_is_still_there_recent_and_confirmed_is_remembered(client, runner):
    key = new_key()
    runs = with_runs(
        client, key, "Deleted", "Expired", "Too old", "Removed", "Unchecked", "Version 2", "Good"
    )
    client.delete(f"{RESEARCH}/{runs['Deleted']}", headers=key)
    change(client, runs["Expired"], expires_at=repo.utcnow())
    change(client, runs["Too old"], finished_at=repo.utcnow() - timedelta(days=31))
    change_evidence(client, runs["Removed"], evidence_of("Removed", outcome="removed"))
    change_evidence(client, runs["Unchecked"], evidence_of("Unchecked", outcome="unchecked"))
    change_evidence(client, runs["Version 2"], None)

    finished(client, "Switched on", key, team=MEMORY)

    assert remembered(runner) == ["Good"]


def test_the_age_of_the_memory_is_a_setting(runner):
    key = new_key()
    with TestClient(make_app(runner, memory_days=90, **LIMITS)) as client:
        runs = with_runs(client, key, "Old")
        change(client, runs["Old"], finished_at=repo.utcnow() - timedelta(days=60))

        finished(client, "Switched on", key, team=MEMORY)

        assert remembered(runner) == ["Old"]


def test_a_report_with_a_memory_stays_in_its_workspace(runner):
    with TestClient(make_app(runner, result_cache_ttl_hours=24, **LIMITS)) as client:
        first, second = new_key(), new_key()
        finished(client, "The same", first, team=MEMORY)

        others = start(client, "The same", second, team=MEMORY)
        again = start(client, "The same", first, team=MEMORY)

        assert (others["cached"], again["cached"]) == (False, True)


def test_a_remembered_finding_is_marked_in_the_report_and_in_the_log():
    engine, key = Engine(), new_key()
    with TestClient(make_app(engine, **LIMITS)) as client:
        first = finished(client, "pgvector", key, depth="quick")
        # A page that the second run does not find, so that the finding is needed.
        stored = client.get(f"{RESEARCH}/{first}", headers=key).json()["result"]["evidence"]
        elsewhere = "https://docs.old.example/guide"
        for entry in (stored["sources"][0], stored["findings"][0]["quotes"][0]):
            entry["url"] = elsewhere
        stored["sources"][0]["accessed"] = None  # as in the results of version 3.0
        change_evidence(client, first, stored)
        finished_at = repo.utcnow() - timedelta(days=3)
        change(client, first, finished_at=finished_at)
        engine.models.answers["write"] = "It is 40 [E1]. It is still 40 [E2]."

        job_id = finished(client, "pgvector again", key, depth="quick", team=MEMORY)

        day = finished_at.date().isoformat()
        result = client.get(f"{RESEARCH}/{job_id}/result").json()
        found = {f["id"]: f["found_on"] for f in result["evidence"]["findings"]}
        assert found == {1: day, 2: None, 3: None}
        pages = {s["url"]: (s["accessed"], s["reused"]) for s in result["evidence"]["sources"]}
        assert pages[elsewhere] == (day, True) and pages[GUIDE] == (date.today().isoformat(), False)
        assert f"made on {day}" in result["methodology_markdown"]
        assert f", found on {day})" in user(engine.models, "write", 1)
        log = client.get(f"{RESEARCH}/{job_id}/log").json()
        (told,) = [event for event in log if event["type"] == "findings_reused"]
        assert (told["data"]["from_memory"], told["data"]["found_on"]) == (True, [day])
        assert first not in str(log) + str(result)
