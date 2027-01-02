"""Tests for the database layer, migrations, restart recovery, and cleanup."""

from __future__ import annotations

import ssl
import threading
import time
from datetime import timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from research_team.exceptions import ConfigError, RateLimitExceededError
from research_team.web import repository as repo
from research_team.web.db import Database, normalize_database_url
from research_team.web.models import Base
from research_team.web.ratelimit import (
    ConcurrencyLimiter,
    SlidingWindowLimiter,
    client_ip,
    hash_client,
)
from research_team.web.settings import WebSettings
from tests.web_helpers import FakeRunner, make_app, stage_of, wait_for_status


# --------------------------------------------------------------------------- #
# Database URLs
# --------------------------------------------------------------------------- #
def test_postgres_urls_use_pg8000_and_tls():
    url, args = normalize_database_url(
        "postgres://user:pw@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+pg8000://user:pw@ep-x.neon.tech/db"
    assert isinstance(args["ssl_context"], ssl.SSLContext)


def test_sqlite_urls_pass_through():
    assert normalize_database_url("sqlite:///./data/x.db") == ("sqlite:///./data/x.db", {})


def test_data_is_lasting_unless_the_disk_or_the_database_is_not(tmp_path):
    file = f"sqlite:///{(tmp_path / 'x.db').as_posix()}"

    assert Database(file).persistence == "persistent"
    assert Database(file, ephemeral_disk=True).persistence == "ephemeral"
    assert Database("sqlite://").persistence == "ephemeral"


def test_the_error_of_a_statement_does_not_name_its_values():
    """It goes to the log, and the values are topics, notes and ids of runs."""
    db = Database("sqlite://")
    with pytest.raises(OperationalError) as error, db.session() as session:
        session.execute(text("SELECT * FROM nothing WHERE topic = :topic"), {"topic": "secret"})

    assert "nothing" in str(error.value)
    assert "secret" not in str(error.value)


def schema_differences(db: Database) -> list[object]:
    """Where the tables that the migrations made differ from the models."""
    with db.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        found = compare_metadata(context, Base.metadata)
    if db.dialect == "sqlite":
        # SQLAlchemy does not read ON DELETE of a column that was added later. PostgreSQL's
        # foreign keys are compared in tests/test_postgres.py.
        return [change for change in found if change[0] not in {"add_fk", "remove_fk"}]
    return list(found)


def test_the_migrations_make_the_tables_of_the_models(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'app.db'}")
    db.migrate()

    assert schema_differences(db) == []
    db.dispose()


def test_the_workspace_migration_keeps_every_run_with_its_report_and_events(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'old.db'}")
    db.migrate("0002_job_heartbeat")
    with db.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO research_jobs (id, status, topic, depth, report_style, model, "
                "cache_key, owner_token_hash, client_hash, stages, expires_at) VALUES "
                "('old', 'succeeded', 'T', 'quick', 'tutorial', 'm', 'c', 'h', 'ip', '[]', :end)"
            ),
            {"end": "2030-01-01 00:00:00"},
        )
        connection.execute(
            text("INSERT INTO research_results (job_id, payload) VALUES ('old', '{\"a\": 1}')")
        )
        connection.execute(
            text(
                "INSERT INTO job_events (job_id, type, message, data) "
                "VALUES ('old', 'queued', 'Queued', '{}')"
            )
        )

    db.migrate()

    with db.session() as session:
        job = repo.get_job(session, "old")
        assert (job.topic, job.pinned, job.workspace_id, job.stats) == ("T", False, None, None)
        assert (job.continues, job.kept) == (None, None)
        assert repo.get_result(session, "old").payload == {"a": 1}
        assert [event.type for event in repo.list_events(session, "old")] == ["queued"]
    db.dispose()


def test_migrations_create_schema_on_file_database(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'nested' / 'app.db'}")
    db.migrate()
    db.migrate()  # idempotent
    assert db.ping()
    with db.session() as session:
        job = repo.create_job(
            session,
            id="a" * 32,
            topic="t",
            instructions=None,
            depth="quick",
            report_style="technical_report",
            model="m",
            cache_key="c",
            owner_token_hash="h",
            client_hash="ip",
            idempotency_key=None,
            expires_at=repo.utcnow() + timedelta(days=1),
        )
        repo.add_event(session, job.id, "queued", None, "queued", {})
    with db.session() as session:
        assert repo.get_job(session, "a" * 32).status == "queued"
        assert len(repo.list_events(session, "a" * 32)) == 1
    db.dispose()


# --------------------------------------------------------------------------- #
# Recovery and cleanup
# --------------------------------------------------------------------------- #
def _insert(db: Database, job_id: str, status: str, *, expires_in_days: float = 1) -> None:
    with db.session() as session:
        job = repo.create_job(
            session,
            id=job_id,
            topic="recovery topic",
            instructions=None,
            depth="quick",
            report_style="technical_report",
            model="openai/gpt-oss-120b",
            cache_key=job_id,
            owner_token_hash="h",
            client_hash="ip",
            idempotency_key=None,
            expires_at=repo.utcnow() + timedelta(days=expires_in_days),
        )
        job.status = status
        if status == "running":
            job.stages = [{**job.stages[0], "status": "running"}, *job.stages[1:]]
        repo.add_event(session, job_id, "queued", None, "queued", {})


def test_a_run_goes_on_after_a_restart_unless_it_was_tried_too_often(tmp_path):
    url = f"sqlite:///{tmp_path / 'recovery.db'}"
    db = Database(url)
    db.migrate()
    _insert(db, "1" * 32, "running")
    _insert(db, "2" * 32, "queued")
    _insert(db, "3" * 32, "running")
    with db.session() as session:
        repo.get_job(session, "1" * 32).resumes = repo.MAX_RESUMES
    db.dispose()

    runner = FakeRunner()
    with TestClient(make_app(runner, database_url=url)) as client:
        interrupted = client.get(f"/api/v1/research/{'1' * 32}/status").json()
        assert interrupted["status"] == "failed"
        assert interrupted["error"]["code"] == "interrupted"
        # No stage may still look "running" on a job that has ended.
        assert [stage["status"] for stage in interrupted["stages"]] == [
            "failed",
            *["pending"] * 4,
        ]
        # The activity log says how the run ended, like that of any other run.
        db = Database(url)
        with db.session() as session:
            last = repo.list_events(session, "1" * 32)[-1]
            assert (last.type, last.data) == ("run_failed", {"code": "interrupted"})
            assert last.message == interrupted["error"]["message"]
            assert "resumed" in [event.type for event in repo.list_events(session, "3" * 32)]
        db.dispose()
        for job_id in ("2" * 32, "3" * 32):
            assert wait_for_status(client, job_id, {"succeeded"})["result_available"] is True
    assert len(runner.calls) == 2


def _let_it_work(client, job_id, seconds):
    """Make the Researcher of a stopped run have worked this long."""
    with client.app.state.web.db.session() as session:
        job = repo.get_job(session, job_id)
        end = repo.utcnow()
        start = end - timedelta(seconds=seconds)
        job.stages = [
            {**stage, "started_at": start.isoformat(), "finished_at": end.isoformat()}
            if stage["stage"] == "research"
            else {**stage, "started_at": None}
            for stage in job.stages
        ]


def test_the_time_of_a_resumed_run_has_all_its_parts():
    runner = FakeRunner(error=RateLimitExceededError("used up"))
    with TestClient(make_app(runner)) as client:
        created = client.post("/api/v1/research", json={"topic": "A topic"}).json()
        url = f"/api/v1/research/{created['id']}"
        for _ in range(2):
            wait_for_status(client, created["id"], {"failed"})
            _let_it_work(client, created["id"], 40)
            if len(runner.calls) == 2:
                runner.error = None
            client.post(f"{url}/resume", headers={"X-Owner-Token": created["owner_token"]})
        wait_for_status(client, created["id"], {"succeeded"})
        run = client.get(url).json()

    assert 80 <= run["result"]["duration_seconds"] < 90
    assert {stage["stage"]: round(stage["seconds_before"]) for stage in run["stages"]} == {
        "planning": 0,
        "research": 80,
        "coding": 0,
        "writing": 0,
        "checking": 0,
    }


def test_an_agent_that_a_restart_stopped_has_worked_until_the_last_sign_of_life(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'time.db'}")
    db.migrate()
    _insert(db, "4" * 32, "running")
    with db.session() as session:
        job = repo.get_job(session, "4" * 32)
        start = repo.utcnow() - timedelta(minutes=10)
        job.stages = [{**job.stages[0], "started_at": start.isoformat()}, *job.stages[1:]]
        job.heartbeat_at = start + timedelta(seconds=30)
    with db.session() as session:
        repo.resume_or_fail(session, repo.get_job(session, "4" * 32))
    with db.session() as session:
        first, *others = repo.get_job(session, "4" * 32).stages
        assert (first["status"], first["seconds_before"]) == ("pending", 30)
        assert not any(stage["seconds_before"] for stage in others)
    db.dispose()


#: The stages of a job that version 2 wrote.
OLD_STAGES = [
    {
        "stage": stage,
        "agent": agent,
        "status": "completed",
        "started_at": None,
        "finished_at": None,
        "attempts": 1,
        "searches": 0,
        "llm_calls": 1,
    }
    for stage, agent in (
        ("research", "Research Agent"),
        ("coding", "Coding Agent"),
        ("synthesis", "Manager Agent"),
    )
]
#: What version 2 saved of a report: no evidence.
OLD_RESULT = {
    "report_markdown": "# Old",
    "document_markdown": "# Old",
    "research_notes": "",
    "code_examples": "",
    "methodology_markdown": "",
    "sources": [],
    "citation_check": {"matched": [], "unmatched": []},
    "search_queries": [],
    "model": "m",
    "provider": "Groq",
    "duration_seconds": 1.0,
    "token_usage": {},
    "truncated": False,
}


def test_reports_and_waiting_jobs_of_version_2_still_work(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    db = Database(url)
    db.migrate()
    _insert(db, "1" * 32, "succeeded")
    _insert(db, "2" * 32, "queued")
    with db.session() as session:
        for job_id in ("1" * 32, "2" * 32):
            repo.get_job(session, job_id).stages = OLD_STAGES
        repo.save_result(session, "1" * 32, OLD_RESULT)
    db.dispose()

    with TestClient(make_app(FakeRunner(), database_url=url)) as client:
        old = client.get(f"/api/v1/research/{'1' * 32}").json()
        assert [stage["agent"] for stage in old["stages"]][-1] == "Manager Agent"
        assert old["result"]["report_markdown"] == "# Old"
        assert old["result"]["evidence"] is None
        # The waiting job is done by the team of this version.
        final = wait_for_status(client, "2" * 32, {"succeeded"})
        assert stage_of(final, "checking")["status"] == "completed"


def test_cleanup_deletes_only_expired_finished_jobs(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'cleanup.db'}")
    db.migrate()
    _insert(db, "3" * 32, "succeeded", expires_in_days=-1)
    _insert(db, "4" * 32, "queued", expires_in_days=-1)  # active: kept
    _insert(db, "5" * 32, "failed", expires_in_days=1)  # not expired: kept
    with db.session() as session:
        repo.save_result(session, "3" * 32, {"report_markdown": "x"})
        job = repo.get_job(session, "3" * 32)
        job.created_at = repo.utcnow() - timedelta(days=8)
    with db.session() as session:
        assert repo.delete_expired(session) == 1
    with db.session() as session:
        assert repo.get_job(session, "3" * 32) is None
        assert repo.get_result(session, "3" * 32) is None
        assert repo.list_events(session, "3" * 32) == []
        assert repo.get_job(session, "4" * 32) is not None
        assert repo.get_job(session, "5" * 32) is not None
    db.dispose()


def test_state_transitions_never_go_backwards(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'states.db'}")
    db.migrate()
    _insert(db, "6" * 32, "queued")
    with db.session() as session:
        assert repo.cancel_if_queued(session, "6" * 32) is True
    with db.session() as session:
        assert repo.mark_running(session, "6" * 32) is False  # cancelled job stays cancelled
        assert repo.get_job(session, "6" * 32).status == "cancelled"
    db.dispose()


# --------------------------------------------------------------------------- #
# Rate limiting primitives
# --------------------------------------------------------------------------- #
def test_sliding_window_limiter():
    limiter = SlidingWindowLimiter(limit=2, window_seconds=10)
    assert limiter.hit("a", now=0) == (True, 0)
    assert limiter.hit("a", now=1) == (True, 0)
    allowed, retry_after = limiter.hit("a", now=2)
    assert not allowed and retry_after == 8
    assert limiter.hit("b", now=2) == (True, 0)  # independent keys
    assert limiter.hit("a", now=10.5) == (True, 0)  # window slid


def test_concurrency_limiter():
    limiter = ConcurrencyLimiter(limit=1)
    assert limiter.acquire("x")
    assert not limiter.acquire("x")
    limiter.release("x")
    assert limiter.acquire("x")


@pytest.mark.parametrize(
    ("peer", "xff", "hops", "expected"),
    [
        ("10.0.0.1", "1.1.1.1", 0, "10.0.0.1"),  # header ignored unless proxies are trusted
        ("10.0.0.1", "6.6.6.6, 1.1.1.1", 1, "1.1.1.1"),  # spoofed left-most entry ignored
        ("10.0.0.1", "1.1.1.1, 2.2.2.2", 2, "1.1.1.1"),
        ("10.0.0.1", "1.1.1.1", 2, "10.0.0.1"),  # chain shorter than declared hops
        ("10.0.0.1", "not-an-ip", 1, "10.0.0.1"),  # garbage is ignored
        (None, None, 0, "unknown"),
    ],
)
def test_client_ip_resolution(peer, xff, hops, expected):
    headers = {"x-forwarded-for": xff} if xff else {}
    assert client_ip(peer, headers.get, trusted_hops=hops) == expected


def test_trusted_edge_header_wins_and_is_validated():
    headers = {
        "true-client-ip": "203.0.113.7",
        "cf-connecting-ip": "198.51.100.1",
        "x-forwarded-for": "6.6.6.6, 10.1.1.1",
    }
    edge = ("true-client-ip", "cf-connecting-ip")
    assert client_ip("10.0.0.1", headers.get, trusted_hops=1, ip_headers=edge) == "203.0.113.7"
    # The first configured header that holds a valid IP wins.
    headers["true-client-ip"] = "garbage"
    assert client_ip("10.0.0.1", headers.get, trusted_hops=1, ip_headers=edge) == "198.51.100.1"
    # IPv6 is supported; unconfigured headers are never trusted.
    assert (
        client_ip(None, {"cf-connecting-ip": "2001:db8::1"}.get, ip_headers=edge) == "2001:db8::1"
    )
    assert client_ip("10.0.0.1", {"cf-connecting-ip": "1.2.3.4"}.get) == "10.0.0.1"


def test_quota_follows_edge_header_not_changing_proxy_ips():
    """Behind Cloudflare/Render the last XFF hop changes per request; quotas must not."""
    with TestClient(
        make_app(client_ip_headers=("cf-connecting-ip",), trusted_proxy_hops=1)
    ) as client:
        visitor = {"CF-Connecting-IP": "203.0.113.9"}
        created = client.post(
            "/api/v1/research",
            json={"topic": "edge header topic"},
            headers={**visitor, "X-Forwarded-For": "203.0.113.9, 10.0.0.1"},
        )
        assert created.status_code == 202
        usage = client.get(
            "/api/v1/usage", headers={**visitor, "X-Forwarded-For": "203.0.113.9, 10.0.0.99"}
        ).json()
        assert usage["jobs_today"] == 1
        other = client.get("/api/v1/usage", headers={"CF-Connecting-IP": "198.51.100.5"}).json()
        assert other["jobs_today"] == 0


def test_client_hash_is_salted_and_not_reversible():
    assert hash_client("1.1.1.1", "a") != hash_client("1.1.1.1", "b")
    assert "1.1.1.1" not in hash_client("1.1.1.1", "a")


# --------------------------------------------------------------------------- #
# Settings validation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "overrides",
    [
        {"max_concurrent_jobs": 0},
        {"max_concurrent_jobs": 50},
        {"cors_origins": ("*",)},
        {"trusted_proxy_hops": -1},
        {"database_url": " "},
        {"client_ip_headers": ("bad header!",)},
    ],
)
def test_invalid_web_settings_raise(overrides):
    with pytest.raises(ConfigError):
        WebSettings(**overrides)


def test_web_settings_from_env(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "2")
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    monkeypatch.setenv("ALLOWED_MODELS", "openai/gpt-oss-20b")
    monkeypatch.setenv("CLIENT_IP_HEADERS", "True-Client-IP, CF-Connecting-IP")
    settings = WebSettings.from_env()
    assert settings.max_concurrent_jobs == 2
    assert settings.cors_origins == ("https://a.example", "https://b.example")
    assert settings.allowed_models == ("openai/gpt-oss-20b",)
    assert settings.client_ip_headers == ("true-client-ip", "cf-connecting-ip")
    assert "salt" not in repr(settings)
    # A variable that is not set keeps the default of its field.
    assert settings.job_timeout_seconds == WebSettings().job_timeout_seconds


def test_a_frontend_folder_without_a_build_is_not_served(monkeypatch, tmp_path):
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    assert WebSettings.from_env().static_dir != tmp_path

    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    assert WebSettings.from_env().static_dir == tmp_path


def test_a_run_that_a_shutdown_stops_waits_for_the_next_instance(tmp_path):
    gate = threading.Event()
    url = f"sqlite:///{tmp_path / 'shutdown.db'}"
    client = TestClient(make_app(FakeRunner(gate=gate), database_url=url))
    with client:
        job = client.post("/api/v1/research", json={"topic": "shutdown topic"}).json()
        wait_for_status(client, job["id"], {"running"})
    # Leaving the context runs the lifespan shutdown, which stops running jobs.
    db = Database(url)
    with db.session() as session:
        stored = repo.get_job(session, job["id"])
        assert (stored.status, stored.error_code, stored.resumes) == ("queued", None, 1)
        # Nobody cancelled it, so the log must not say so.
        assert repo.list_events(session, job["id"])[-1].type == "resumed"
    db.dispose()

    gate.set()
    with TestClient(make_app(FakeRunner(gate=gate), database_url=url)) as client:
        wait_for_status(client, job["id"], {"succeeded"})


def test_a_worker_that_was_taken_for_dead_cannot_end_the_run_of_its_successor(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'two.db'}")
    db.migrate()
    _insert(db, "1" * 32, "running")
    with db.session() as session:
        assert repo.recover_interrupted(session) == ["1" * 32]
    with db.session() as session:
        assert repo.mark_running(session, "1" * 32)

        assert not repo.finish_job(session, "1" * 32, repo.JobStatus.FAILED, resumes=0)
        assert repo.finish_job(session, "1" * 32, repo.JobStatus.SUCCEEDED, resumes=1)
    db.dispose()


def test_a_run_cancelled_just_before_a_shutdown_stays_cancelled(tmp_path):
    def until_shutdown():  # an agent step that ends after the server began to stop
        deadline = time.monotonic() + 5
        while client.app.state.web.jobs.healthy and time.monotonic() < deadline:
            time.sleep(0.01)

    url = f"sqlite:///{tmp_path / 'cancelled.db'}"
    runner = FakeRunner(gate=threading.Event(), on_call=until_shutdown)
    client = TestClient(make_app(runner, database_url=url))
    with client:
        job = client.post("/api/v1/research", json={"topic": "cancelled topic"}).json()
        wait_for_status(client, job["id"], {"running"})
        client.post(
            f"/api/v1/research/{job['id']}/cancel", headers={"X-Owner-Token": job["owner_token"]}
        )
    db = Database(url)
    with db.session() as session:
        assert repo.get_job(session, job["id"]).status == "cancelled"
        assert repo.list_events(session, job["id"])[-1].type == "run_cancelled"
    db.dispose()


# --------------------------------------------------------------------------- #
# Zero-downtime deploys: heartbeats, sweeping, draining
# --------------------------------------------------------------------------- #
def test_recovery_leaves_jobs_with_a_fresh_heartbeat_alone(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'heartbeat.db'}")
    db.migrate()
    _insert(db, "7" * 32, "running")  # another instance's job, still heartbeating
    _insert(db, "8" * 32, "running")  # a crashed instance's job
    now = repo.utcnow()
    with db.session() as session:
        repo.get_job(session, "7" * 32).heartbeat_at = now
        repo.get_job(session, "8" * 32).heartbeat_at = now - timedelta(minutes=5)
    with db.session() as session:
        repo.recover_interrupted(session, stale_before=now - timedelta(seconds=90))
    with db.session() as session:
        assert repo.get_job(session, "7" * 32).status == "running"
        assert repo.get_job(session, "8" * 32).status == "queued"
    db.dispose()


def test_touch_heartbeats_only_updates_running_jobs(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'touch.db'}")
    db.migrate()
    _insert(db, "a" * 32, "running")
    _insert(db, "b" * 32, "succeeded")
    with db.session() as session:
        repo.touch_heartbeats(session, ["a" * 32, "b" * 32])
    with db.session() as session:
        assert repo.get_job(session, "a" * 32).heartbeat_at is not None
        assert repo.get_job(session, "b" * 32).heartbeat_at is None
    db.dispose()


def test_sweep_picks_up_queued_job_left_by_another_instance(tmp_path):
    url = f"sqlite:///{tmp_path / 'sweep.db'}"
    runner = FakeRunner()
    with TestClient(make_app(runner, database_url=url)) as client:
        db = Database(url)
        _insert(db, "c" * 32, "queued")  # arrived after this instance's startup sweep
        db.dispose()
        assert client.app.state.web.jobs.sweep() == 1
        wait_for_status(client, "c" * 32, {"succeeded"})
        assert client.app.state.web.jobs.sweep() == 0  # nothing left to pick up
    assert len(runner.calls) == 1


def test_a_job_that_could_not_be_claimed_is_picked_up_later(tmp_path, monkeypatch):
    claims: list[str] = []
    mark_running = repo.mark_running

    def unreachable_once(session, job_id):
        claims.append(job_id)
        if len(claims) == 1:
            raise ConnectionError("database unreachable")
        return mark_running(session, job_id)

    monkeypatch.setattr(repo, "mark_running", unreachable_once)
    runner = FakeRunner()
    url = f"sqlite:///{tmp_path / 'claim.db'}"
    with TestClient(make_app(runner, database_url=url)) as client:
        job = client.post("/api/v1/research", json={"topic": "claim topic"}).json()
        deadline = time.monotonic() + 5
        while not claims and time.monotonic() < deadline:
            time.sleep(0.01)
        while not client.app.state.web.jobs.sweep() and time.monotonic() < deadline:
            time.sleep(0.01)
        wait_for_status(client, job["id"], {"succeeded"})
    assert claims == [job["id"], job["id"]]


def test_shutdown_drains_running_job_to_completion(tmp_path):
    gate = threading.Event()
    url = f"sqlite:///{tmp_path / 'drain.db'}"
    client = TestClient(
        make_app(FakeRunner(gate=gate), database_url=url, shutdown_drain_seconds=10)
    )
    with client:
        job = client.post("/api/v1/research", json={"topic": "drain topic"}).json()
        wait_for_status(client, job["id"], {"running"})
        # The job finishes shortly after shutdown begins, inside the drain window.
        threading.Timer(0.5, gate.set).start()
    db = Database(url)
    with db.session() as session:
        stored = repo.get_job(session, job["id"])
        assert stored.status == "succeeded"
        assert repo.get_result(session, job["id"]) is not None
    db.dispose()
