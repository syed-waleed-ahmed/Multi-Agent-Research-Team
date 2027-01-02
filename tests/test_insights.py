"""The source list and the figures of a workspace, through the HTTP API."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from research_team.exceptions import ConfigError, NoSourcesError
from research_team.web import repository as repo
from research_team.web.insights import save_sources
from research_team.web.models import ResearchJob, RunSource
from research_team.web.settings import WebSettings
from tests.test_workspaces import PROJECTS, RESEARCH, finished, new_key
from tests.web_helpers import SOURCE, FakeRunner, make_app

SOURCES = "/api/v1/sources"
ANALYTICS = "/api/v1/analytics"


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def client(runner):
    limits = {"jobs_per_ip_per_hour": 50, "jobs_per_ip_per_day": 50}
    with TestClient(make_app(runner, **limits)) as test_client:
        yield test_client


def page(url: str, **fields: Any) -> dict[str, Any]:
    found = {"number": None, "title": url, "kind": "web", "published": None, "problem": ""}
    return {"url": url, **found, **fields}


def replace_sources(client: TestClient, job_id: str, evidence: dict[str, Any]) -> None:
    with client.app.state.web.db.session() as session:
        for row in session.scalars(select(RunSource).where(RunSource.job_id == job_id)).all():
            session.delete(row)
        save_sources(session, job_id, evidence)


def change_job(client: TestClient, job_id: str, **fields: Any) -> None:
    with client.app.state.web.db.session() as session:
        job = session.get(ResearchJob, job_id)
        for name, value in fields.items():
            setattr(job, name, value)


def urls(client: TestClient, key: dict[str, str], query: str = "") -> list[str]:
    found = client.get(f"{SOURCES}?{query}", headers=key)
    assert found.status_code == 200, found.text
    return [source["url"] for source in found.json()["sources"]]


# --- sources -----------------------------------------------------------------
def test_a_source_lists_every_run_that_read_it(client):
    key = new_key()
    first, second = finished(client, "First", key), finished(client, "Second", key)
    finished(client, "Of somebody else", new_key())

    answer = client.get(SOURCES, headers=key).json()

    assert (answer["total"], answer["kinds"]) == (1, {"documentation": 1})
    (source,) = answer["sources"]
    assert (source["url"], source["title"], source["statements"]) == (SOURCE.url, "Docs", 2)
    assert source["runs"] == [
        {"job_id": second, "topic": "Second", "number": 1, "statements": 1},
        {"job_id": first, "topic": "First", "number": 1, "statements": 1},
    ]


def test_statements_are_counted_once_per_page_and_without_the_removed_ones(client):
    key = new_key()
    job_id = finished(client, "A topic", key)

    def statement(outcome: str, *findings: int) -> dict[str, Any]:
        return {"outcome": outcome, "findings": list(findings)}

    def finding(number: int, *pages: str) -> dict[str, Any]:
        return {"id": number, "quotes": [{"url": url} for url in pages]}

    replace_sources(
        client,
        job_id,
        {
            "sources": [page("https://a.org/x", number=1), page("https://b.org/", number=2)],
            "findings": [
                finding(1, "https://a.org/x", "https://a.org/x"),
                finding(2, "https://www.a.org/x/"),
                finding(3, "https://b.org"),
            ],
            "statements": [
                statement("supported", 1, 2),
                statement("corrected", 2, 3),
                statement("unchecked", 1),
                statement("removed", 3),
            ],
        },
    )

    found = client.get(f"{SOURCES}?order=used", headers=key).json()["sources"]
    assert [(source["url"], source["statements"]) for source in found] == [
        ("https://a.org/x", 3),
        ("https://b.org/", 1),
    ]


def test_sources_can_be_searched_filtered_and_paged(client):
    key = new_key()
    project = client.post(PROJECTS, json={"name": "P"}, headers=key).json()["id"]
    first = finished(client, "First", key, project_id=project)
    second = finished(client, "Second", key)
    replace_sources(
        client,
        first,
        {
            "sources": [
                page("https://arxiv.org/abs/1", kind="paper", number=1, title="On 100% of it"),
                page("https://blog.org/a", kind="blog", problem="The page needs a login."),
            ]
        },
    )
    replace_sources(client, second, {"sources": [page("https://arxiv.org/abs/2", kind="paper")]})

    latest_first = ["https://arxiv.org/abs/2", "https://arxiv.org/abs/1", "https://blog.org/a"]
    assert urls(client, key) == latest_first
    assert urls(client, key, "limit=2") == latest_first[:2]
    assert urls(client, key, "limit=2&offset=2") == latest_first[2:]
    assert urls(client, key, "q=100%25") == ["https://arxiv.org/abs/1"]
    assert urls(client, key, "q=ARXIV") == latest_first[:2]
    assert urls(client, key, "cited=true") == ["https://arxiv.org/abs/1"]
    assert urls(client, key, f"project={project}") == latest_first[1:]
    assert urls(client, key, "project=none") == latest_first[:1]
    filtered = client.get(f"{SOURCES}?kind=blog", headers=key).json()
    assert (filtered["total"], filtered["kinds"]) == (1, {"paper": 2, "blog": 1})
    assert filtered["sources"][0]["problem"] == "The page needs a login."


def test_sources_go_with_their_run_and_come_with_a_copy():
    key, other = new_key(), new_key()
    with TestClient(make_app(result_cache_ttl_hours=24)) as client:
        job_id = finished(client, "A topic", key)
        copy = finished(client, "A topic", other)
        assert copy != job_id

        client.delete(f"{RESEARCH}/{job_id}", headers=key)

        assert urls(client, key) == []
        assert urls(client, other) == [SOURCE.url]


@pytest.mark.parametrize("path", [SOURCES, ANALYTICS])
def test_insights_need_a_workspace_and_do_not_create_one(client, path):
    assert client.get(path).status_code == 401

    key = new_key()
    assert client.get(path, headers=key).status_code == 200
    assert client.get("/api/v1/workspace", headers=key).json()["exists"] is False


# --- figures -----------------------------------------------------------------
def test_an_empty_workspace_has_no_figures_instead_of_zeros_that_look_measured(client):
    found = client.get(ANALYTICS, headers=new_key()).json()

    assert found["runs"] == {} and found["per_day"] == [] and found["agents"] == []
    assert found["median_seconds"] is None and found["cost"] is None


def test_the_figures_are_counted_from_the_runs(client, runner):
    key = new_key()
    finished(client, "First", key)
    finished(client, "Second", key)
    runner.error = NoSourcesError("nothing")
    finished(client, "Third", key)
    finished(client, "Of somebody else", new_key())

    found = client.get(ANALYTICS, headers=key).json()

    assert found["runs"] == {"succeeded": 2, "failed": 1}
    assert found["errors"] == {"no_sources": 1}
    today = repo.utcnow().date().isoformat()
    assert found["per_day"] == [{"date": today, "succeeded": 2, "failed": 1, "cancelled": 0}]
    assert found["statements"] == {"supported": 2}
    assert (found["searches"], found["pages_read"], found["pages_cited"]) == (3, 2, 2)
    assert (found["median_seconds"], found["median_tokens"]) == (0.0, 99)
    agents = {agent["stage"]: agent for agent in found["agents"]}
    assert list(agents) == ["planning", "research", "writing", "checking"]  # no Coder at work
    assert (agents["research"]["runs"], agents["research"]["failed"]) == (3, 1)
    assert (agents["writing"]["runs"], agents["writing"]["requests"]) == (2, 2)


def stage(name: str, **fields: Any) -> dict[str, Any]:
    at = "2027-01-01T10:00:{}+00:00"
    return {
        "stage": name,
        "agent": name.title(),
        "status": "completed",
        "started_at": at.format("00"),
        "finished_at": at.format("10"),
        "attempts": 1,
        "searches": 0,
        "pages": 0,
        "llm_calls": 1,
        "tokens": 0,
        "usage": [],
        **fields,
    }


def usage(model: str, paid_in: int, paid_out: int, **fields: int) -> dict[str, Any]:
    tokens = {"prompt_tokens": paid_in, "completion_tokens": paid_out}
    return {"model": model, "requests": 1, "failed": 0, **tokens, **fields}


def test_models_are_added_up_over_agents_and_only_priced_ones_cost_money():
    key = new_key()
    prices = {"big": (1.0, 2.0)}
    with TestClient(make_app(model_prices=prices)) as client:
        job_id = finished(client, "A topic", key)
        stages = [
            stage("research", tokens=1500, usage=[usage("big", 1000, 500)]),
            stage("writing", tokens=3000, usage=[usage("big", 2000, 1000, failed=1)]),
        ]
        change_job(client, job_id, stages=stages)
        found = client.get(ANALYTICS, headers=key).json()
        assert found["models"] == [
            {
                "model": "big",
                "requests": 2,
                "failed": 1,
                "prompt_tokens": 3000,
                "completion_tokens": 1500,
                "cost": 0.006,
            }
        ]
        assert (found["cost"], found["tokens"]) == (0.006, 4500)

        stages.append(stage("checking", tokens=10, usage=[usage("small", 5, 5)]))
        change_job(client, job_id, stages=stages)
        found = client.get(ANALYTICS, headers=key).json()
        assert [model["cost"] for model in found["models"]] == [0.006, None]
        assert found["cost"] is None  # a sum without the unpriced model would be too low


def test_the_agents_are_listed_in_the_order_in_which_they_work(client):
    key = new_key()
    for topic, coder in (("First", 1), ("Second", 0)):
        stages = [stage("planning"), stage("coding", attempts=coder), stage("writing")]
        change_job(client, finished(client, topic, key), stages=stages)

    found = client.get(ANALYTICS, headers=key).json()["agents"]

    assert [(agent["stage"], agent["runs"]) for agent in found] == [
        ("planning", 2),
        ("coding", 1),
        ("writing", 2),
    ]


def stats(seconds: float) -> dict[str, Any]:
    counts = ("tokens", "pages_read", "pages_failed", "pages_cited", "open_questions")
    return {"duration_seconds": seconds, "statements": {}, **dict.fromkeys(counts, 0)}


def test_a_resumed_run_counts_its_requests_but_not_its_time(client):
    """What it takes from its journal was asked and paid before, and takes no time now."""
    key = new_key()
    first, second = finished(client, "First", key), finished(client, "Second", key)
    asked = {"llm_calls": 0, "usage": [usage("big", 10, 10, requests=3)]}
    at_once = "2027-01-01T10:00:00+00:00"
    change_job(client, first, stages=[stage("research")], stats=stats(10.0))
    change_job(
        client,
        second,
        resumes=1,
        stages=[stage("research", finished_at=at_once, **asked)],
        stats=stats(0.5),
    )

    found = client.get(ANALYTICS, headers=key).json()

    (agent,) = found["agents"]
    assert (agent["runs"], agent["requests"], agent["median_seconds"]) == (2, 4, 10.0)
    assert (found["median_seconds"], found["slowest_seconds"]) == (10.0, 10.0)


def test_a_copied_report_is_counted_apart():
    key = new_key()
    with TestClient(make_app(result_cache_ttl_hours=24)) as client:
        finished(client, "A topic", new_key())
        finished(client, "A topic", key)
        found = client.get(ANALYTICS, headers=key).json()

    assert (found["runs"], found["reused"], found["tokens"]) == ({}, 1, 0)


def test_only_the_chosen_days_count(client):
    key = new_key()
    job_id = finished(client, "A topic", key)
    change_job(client, job_id, created_at=repo.utcnow() - timedelta(days=10))

    assert client.get(f"{ANALYTICS}?days=7", headers=key).json()["runs"] == {}
    assert client.get(f"{ANALYTICS}?days=14", headers=key).json()["runs"] == {"succeeded": 1}


def test_the_figures_of_an_agent_add_up_when_it_goes_on(client):
    job_id = finished(client, "A topic", new_key())
    with client.app.state.web.db.session() as session:
        for tokens in (100, 20):
            repo.update_stage(
                session, job_id, "writing", **{"+tokens": tokens}, usage=[usage("big", tokens, 0)]
            )
        job = session.get(ResearchJob, job_id)
        writing = next(stage for stage in job.stages if stage["stage"] == "writing")

    assert writing["tokens"] == 120
    assert writing["usage"] == [usage("big", 120, 0, requests=2)]


# --- the log -----------------------------------------------------------------
def test_the_log_has_every_event_in_order(client):
    job_id = finished(client, "A topic", {})

    events = client.get(f"{RESEARCH}/{job_id}/log").json()

    assert [event["type"] for event in events[:2]] == ["queued", "run_started"]
    assert events[-1]["type"] == "run_completed"
    ids = [event["id"] for event in events]
    assert ids == sorted(ids)
    assert client.get(f"{RESEARCH}/{job_id}/log?after={ids[-2]}").json() == events[-1:]
    assert client.get(f"{RESEARCH}/{'0' * 32}/log").status_code == 404


# --- prices ------------------------------------------------------------------
def test_prices_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("MODEL_PRICES", "openai/gpt-oss-120b=0.15/0.60, local=0/0")

    assert WebSettings.from_env().model_prices == {
        "openai/gpt-oss-120b": (0.15, 0.6),
        "local": (0.0, 0.0),
    }


@pytest.mark.parametrize("value", ["big", "big=1", "big=1/x", "=1/2", "big=-1/2", "big=nan/1"])
def test_a_price_that_cannot_be_read_stops_the_start(monkeypatch, value):
    monkeypatch.setenv("MODEL_PRICES", value)

    with pytest.raises(ConfigError, match="MODEL_PRICES"):
        WebSettings.from_env()
