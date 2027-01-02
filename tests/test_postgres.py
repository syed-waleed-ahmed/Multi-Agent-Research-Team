"""PostgreSQL integration tests (migrations, repository, full API lifecycle).

Skipped unless ``TEST_DATABASE_URL`` points at a disposable PostgreSQL
database, e.g. ``postgresql://postgres:postgres@localhost:5432/research_test``.
CI runs them against a Postgres service container; they exercise the same
``pg8000`` driver path used with Neon in production.
"""

from __future__ import annotations

import os
import secrets
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from research_team.web import repository as repo
from research_team.web.db import Database
from tests.test_web_persistence import schema_differences
from tests.web_helpers import FakeRunner, make_app, wait_for_status

DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")
# The tests share a database and a visitor address, so together they would use up one visitor's hour.
SETTINGS = {"database_url": DATABASE_URL, "jobs_per_ip_per_hour": 50, "jobs_per_ip_per_day": 50}

pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith(("postgres://", "postgresql")),
    reason="TEST_DATABASE_URL (PostgreSQL) not set",
)


def test_migrations_and_repository_on_postgres():
    db = Database(DATABASE_URL)
    assert db.dialect == "postgresql"
    assert db.persistence == "persistent"
    db.migrate()
    db.migrate()  # idempotent
    assert schema_differences(db) == []
    job_id = secrets.token_hex(16)
    with db.session() as session:
        repo.create_job(
            session,
            id=job_id,
            topic="postgres topic",
            instructions=None,
            depth="quick",
            report_style="technical_report",
            model="openai/gpt-oss-120b",
            cache_key=job_id,
            owner_token_hash="h",
            client_hash="pg-client",
            idempotency_key=None,
            expires_at=repo.utcnow() - timedelta(days=1),
        )
        repo.add_event(session, job_id, "queued", None, "queued", {"n": 1})
    journal = repo.DatabaseJournal(db, job_id)
    journal.save("planning:a:1", '"Plan ü"')
    journal.save("planning:a:1", '"Plan ö"')
    journal.save("research:b:1", "[1]")
    assert journal.load() == {"planning:a:1": '"Plan ö"', "research:b:1": "[1]"}
    journal.forget("planning:")
    assert list(journal.load()) == ["research:b:1"]
    with db.session() as session:
        assert repo.mark_running(session, job_id)
        repo.update_stage(session, job_id, "research", status="running", **{"+searches": 2})
    with db.session() as session:
        job = repo.get_job(session, job_id)
        assert next(s for s in job.stages if s["stage"] == "research")["searches"] == 2
        assert job.created_at.tzinfo is not None
        repo.finish_job(session, job_id, repo.JobStatus.FAILED, error_code="timeout")
        job.created_at = repo.utcnow() - timedelta(days=8)
    with db.session() as session:
        assert repo.delete_expired(session) >= 1
        assert repo.get_job(session, job_id) is None
    db.dispose()


def test_full_api_lifecycle_on_postgres():
    with TestClient(make_app(FakeRunner(), **SETTINGS)) as client:
        assert (
            client.get("/api/health/ready").json()["checks"][0]["detail"].startswith("postgresql")
        )
        topic = f"postgres lifecycle {secrets.token_hex(4)}"
        job = client.post("/api/v1/research", json={"topic": topic}).json()
        final = wait_for_status(client, job["id"], {"succeeded"})
        assert final["result_available"]
        result = client.get(f"/api/v1/research/{job['id']}/result").json()
        assert result["sources"][0]["url"] == "https://docs.example.org/guide"
        with client.stream("GET", f"/api/v1/research/{job['id']}/events") as stream:
            assert "event: end" in "".join(stream.iter_text())


def test_building_on_earlier_runs_on_postgres():
    key = {"X-Workspace-Key": secrets.token_urlsafe(32)}
    research, runner = "/api/v1/research", FakeRunner()
    question = {"text": "What else is there?", "query": "what else"}
    with TestClient(make_app(runner, **SETTINGS)) as client:

        def run(**body: object) -> str:
            body = {"topic": f"Postgres {secrets.token_hex(4)}", **body}
            job_id = client.post(research, json=body, headers=key).json()["id"]
            wait_for_status(client, job_id, {"succeeded"})
            return str(job_id)

        first = run()
        second = run(continues=first, plan={"questions": [question]}, team={"memory": True})

        options = runner.calls[1]["options"]
        assert [card.statement for card in options.continues.cards] == ["It is a guide."]
        assert [finding.question for finding in options.memory] == ["What is it?"]
        assert client.delete(f"{research}/{first}", headers=key).status_code == 204
        shown = client.get(f"{research}/{second}", headers=key).json()["continues"]
        assert shown["id"] is None and shown["topic"].startswith("Postgres")
        assert client.delete("/api/v1/workspace", headers=key).status_code == 204


def test_a_workspace_on_postgres():
    key = {"X-Workspace-Key": secrets.token_urlsafe(32)}
    research = "/api/v1/research"
    with TestClient(make_app(FakeRunner(), **SETTINGS)) as client:
        project = client.post("/api/v1/projects", json={"name": "P"}, headers=key).json()["id"]
        ids = []
        for number in range(3):
            body = {"topic": f"Postgres 100% {number} {secrets.token_hex(4)}"}
            if not number:
                body["project_id"] = project
            ids.append(client.post(research, json=body, headers=key).json()["id"])
            wait_for_status(client, ids[-1], {"succeeded"})

        page = client.get(f"{research}?q=postgres%20100%25&limit=2", headers=key).json()
        rest = client.get(f"{research}?limit=2&after={page['next']}", headers=key).json()
        assert [run["id"] for run in page["runs"] + rest["runs"]] == ids[::-1]
        assert page["total"] == 3
        [listed] = client.get("/api/v1/projects", headers=key).json()
        assert (listed["runs"], listed["active_runs"]) == (1, 0)
        assert client.get(f"{research}?project=none", headers=key).json()["total"] == 2
        pin = client.patch(f"{research}/{ids[2]}", json={"pinned": True}, headers=key)
        assert pin.json()["expires_at"] is None
        assert client.get(f"{research}?pinned=true", headers=key).json()["total"] == 1

        sources = client.get("/api/v1/sources?order=used&q=docs&cited=true", headers=key).json()
        assert (sources["total"], sources["kinds"]) == (1, {"documentation": 1})
        assert [use["job_id"] for use in sources["sources"][0]["runs"]] == ids[::-1]
        figures = client.get("/api/v1/analytics", headers=key).json()
        assert (figures["runs"], figures["statements"]) == ({"succeeded": 3}, {"supported": 3})
        saved = client.put("/api/v1/team", json={"code": "never"}, headers=key).json()
        assert client.get("/api/v1/team", headers=key).json() == saved

        assert client.delete(f"{research}/{ids[1]}", headers=key).status_code == 204
        assert client.delete(f"/api/v1/projects/{project}", headers=key).status_code == 204
        assert client.get("/api/v1/workspace", headers=key).json()["runs"] == {"succeeded": 2}
        assert client.delete("/api/v1/workspace", headers=key).status_code == 204
        assert client.get(f"{research}/{ids[0]}").status_code == 404
