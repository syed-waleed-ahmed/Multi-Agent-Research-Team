"""Workspaces, projects and the runs they keep, through the HTTP API."""

from __future__ import annotations

import secrets
import threading
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from research_team.exceptions import NoSourcesError, RateLimitExceededError
from research_team.web import repository as repo
from research_team.web.models import JobEvent, ResearchJob, ResearchResultRow, Workspace
from tests.web_helpers import FakeRunner, make_app, wait_for_status

RESEARCH = "/api/v1/research"
PROJECTS = "/api/v1/projects"
DONE = {"succeeded", "failed", "cancelled"}


def new_key() -> dict[str, str]:
    """The header of a new workspace, as a browser makes it."""
    return {"X-Workspace-Key": secrets.token_urlsafe(32)}


def start(client: TestClient, topic: str, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    answer = client.post(RESEARCH, json={"topic": topic, **body}, headers=headers)
    assert answer.status_code in {200, 202}, answer.text
    return answer.json()


def finished(client: TestClient, topic: str, headers: dict[str, str], **body: Any) -> str:
    job_id = start(client, topic, headers, **body)["id"]
    wait_for_status(client, job_id, DONE)
    return job_id


def topics(client: TestClient, headers: dict[str, str], query: str = "") -> list[str]:
    return [
        run["topic"] for run in client.get(f"{RESEARCH}?{query}", headers=headers).json()["runs"]
    ]


@pytest.fixture
def client():
    with TestClient(make_app(jobs_per_ip_per_hour=50, jobs_per_ip_per_day=50)) as test_client:
        yield test_client


def stored(client: TestClient, model: type[Any]) -> list[Any]:
    with client.app.state.web.db.session() as session:
        return list(session.scalars(select(model)).all())


# --- the key ---------------------------------------------------------------
@pytest.mark.parametrize("key", ["short", "x" * 42, "x" * 44, "ü" * 43, "x" * 42 + " "])
def test_only_a_full_random_key_is_accepted(client, key):
    answer = client.get(RESEARCH, headers={"X-Workspace-Key": key.encode("utf-8")})

    assert answer.status_code == 401
    assert answer.json()["error"]["code"] == "invalid_workspace_key"


@pytest.mark.parametrize("path", [RESEARCH, PROJECTS, "/api/v1/workspace"])
def test_a_workspace_needs_its_key(client, path):
    answer = client.get(path)

    assert (answer.status_code, answer.json()["error"]["code"]) == (401, "workspace_required")


def test_looking_into_a_workspace_does_not_create_it(client):
    key = new_key()

    assert client.get(RESEARCH, headers=key).json() == {"runs": [], "total": 0, "next": None}
    assert client.get(PROJECTS, headers=key).json() == []
    assert client.get("/api/v1/workspace", headers=key).json()["exists"] is False
    assert stored(client, Workspace) == []


def test_the_key_itself_is_not_stored(client):
    key = new_key()
    client.post(PROJECTS, json={"name": "P"}, headers=key)

    [workspace] = stored(client, Workspace)

    assert key["X-Workspace-Key"] not in str(vars(workspace))


def test_one_visitor_cannot_fill_the_database_with_workspaces():
    with TestClient(make_app(workspaces_per_ip=2)) as client:
        codes = [
            client.post(PROJECTS, json={"name": "P"}, headers=new_key()).status_code
            for _ in range(3)
        ]

    assert codes == [201, 201, 429]


# --- runs ------------------------------------------------------------------
def test_a_run_is_listed_with_its_figures_in_its_workspace_only(client):
    mine, other = new_key(), new_key()
    job_id = finished(client, "Vector databases", mine)
    finished(client, "Without a workspace", {})

    [run] = client.get(RESEARCH, headers=mine).json()["runs"]

    assert run["id"] == job_id
    assert run["stats"]["statements"] == {"supported": 1}
    assert (run["stats"]["pages_cited"], run["stats"]["tokens"]) == (1, 99)
    assert topics(client, other) == []


def test_runs_are_searched_and_filtered(client):
    key = new_key()
    project = client.post(PROJECTS, json={"name": "P"}, headers=key).json()["id"]
    finished(client, "Vector databases in 100% of cases", key, project_id=project)
    finished(client, "Bloom filters", key)

    assert topics(client, key) == ["Bloom filters", "Vector databases in 100% of cases"]
    assert topics(client, key, "q=VECTOR") == ["Vector databases in 100% of cases"]
    assert topics(client, key, "q=%25") == ["Vector databases in 100% of cases"]
    assert topics(client, key, f"project={project}") == ["Vector databases in 100% of cases"]
    assert topics(client, key, "project=none") == ["Bloom filters"]
    assert topics(client, key, "status=failed&status=running") == []
    assert client.get(f"{RESEARCH}?status=odd", headers=key).status_code == 422


def test_pages_of_runs_neither_repeat_nor_skip_when_a_run_starts_in_between(client):
    key = new_key()
    for number in range(5):
        finished(client, f"Topic {number}", key)

    first = client.get(f"{RESEARCH}?limit=2", headers=key).json()
    finished(client, "Topic new", key)
    second = client.get(f"{RESEARCH}?limit=2&after={first['next']}", headers=key).json()
    last = client.get(f"{RESEARCH}?limit=2&after={second['next']}", headers=key).json()

    seen = [run["topic"] for page in (first, second, last) for run in page["runs"]]
    assert seen == ["Topic 4", "Topic 3", "Topic 2", "Topic 1", "Topic 0"]
    assert (first["total"], last["next"]) == (5, None)


def test_a_run_of_someone_else_cannot_be_changed_or_deleted(client):
    mine, other = new_key(), new_key()
    job_id = finished(client, "Mine", mine)
    finished(client, "Theirs", other)

    assert (
        client.patch(f"{RESEARCH}/{job_id}", json={"pinned": True}, headers=other).status_code
        == 404
    )
    assert client.delete(f"{RESEARCH}/{job_id}", headers=other).status_code == 403
    assert client.delete(f"{RESEARCH}/{job_id}").status_code == 403
    assert client.get(f"{RESEARCH}/{job_id}").status_code == 200


def test_a_deleted_run_takes_its_report_and_events_with_it(client):
    key = new_key()
    job_id = finished(client, "Mine", key)

    assert client.delete(f"{RESEARCH}/{job_id}", headers=key).status_code == 204

    assert client.get(f"{RESEARCH}/{job_id}").status_code == 404
    assert stored(client, ResearchResultRow) == stored(client, JobEvent) == []
    [row] = stored(client, ResearchJob)
    assert (row.topic, row.instructions, row.workspace_id, row.stages) == ("", None, None, [])


def test_deleting_runs_gives_no_quota_back():
    key = new_key()
    with TestClient(make_app(jobs_per_ip_per_hour=1)) as client:
        client.delete(f"{RESEARCH}/{finished(client, 'First', key)}", headers=key)
        client.delete("/api/v1/workspace", headers=key)

        answer = client.post(RESEARCH, json={"topic": "Second"}, headers=key)
        assert answer.json()["error"]["code"] == "hourly_limit"

        # The empty row goes when no quota counts it any more.
        with client.app.state.web.db.session() as session:
            later = repo.utcnow() + timedelta(hours=25)
            assert repo.delete_expired(session) == 0
            assert repo.delete_expired(session, later) == 1
        assert stored(client, ResearchJob) == []


def test_a_run_without_a_workspace_is_deleted_with_its_owner_token(client):
    job = start(client, "Mine", {})
    wait_for_status(client, job["id"], DONE)

    answer = client.delete(f"{RESEARCH}/{job['id']}", headers={"X-Owner-Token": job["owner_token"]})

    assert answer.status_code == 204


def test_a_run_that_is_deleted_at_work_stops_and_disappears():
    gate = threading.Event()
    key = new_key()
    with TestClient(make_app(FakeRunner(gate=gate))) as client:
        running = start(client, "At work", key)["id"]
        wait_for_status(client, running, {"running"})
        queued = start(client, "Waiting", key)["id"]

        for job_id in (running, queued):
            assert client.delete(f"{RESEARCH}/{job_id}", headers=key).status_code == 204
            assert client.get(f"{RESEARCH}/{job_id}").status_code == 404
        assert topics(client, key) == []
        client.app.state.web.jobs.shutdown()

        assert [row.topic for row in stored(client, ResearchJob)] == ["", ""]
        assert stored(client, JobEvent) == []


def test_the_workspace_may_cancel_a_run_without_the_owner_token():
    key = new_key()
    with TestClient(make_app(FakeRunner(gate=threading.Event()))) as client:
        job_id = start(client, "At work", key)["id"]
        wait_for_status(client, job_id, {"running"})

        assert client.post(f"{RESEARCH}/{job_id}/cancel", headers=new_key()).status_code == 403
        assert client.post(f"{RESEARCH}/{job_id}/cancel", headers=key).status_code == 202
        wait_for_status(client, job_id, {"cancelled"})


# --- a run that stopped ----------------------------------------------------
def test_a_failed_run_is_continued_with_what_it_has():
    key = new_key()
    runner = FakeRunner(error=RateLimitExceededError("used up"))
    with TestClient(make_app(runner, jobs_per_ip_per_hour=1)) as client:
        job_id = start(client, "Topic", key)["id"]
        assert wait_for_status(client, job_id, DONE)["resumable"] is True
        journal = repo.DatabaseJournal(client.app.state.web.db, job_id)
        journal.save("research:x:1", '"kept"')
        path = f"{RESEARCH}/{job_id}/resume"
        assert client.post(path).status_code == 403
        assert client.post(path, headers=new_key()).status_code == 403

        runner.error = None
        assert client.post(path, headers=key).json()["status"] == "queued"  # and costs no quota
        final = wait_for_status(client, job_id, {"succeeded"})

        assert runner.journals[-1] == {"research:x:1": '"kept"'}
        assert journal.load() == {}  # a finished run needs it no more
        assert final["error"] is None and final["resumable"] is False
        assert client.post(path, headers=key).json()["error"]["code"] == "not_resumable"


def test_a_run_is_continued_only_so_often_and_only_if_that_can_help():
    key = new_key()
    runner = FakeRunner(error=RateLimitExceededError("used up"))
    with TestClient(make_app(runner)) as client:
        job_id = start(client, "Topic", key)["id"]
        for _ in range(repo.MAX_RESUMES):
            wait_for_status(client, job_id, DONE)
            assert client.post(f"{RESEARCH}/{job_id}/resume", headers=key).status_code == 202
        assert wait_for_status(client, job_id, DONE)["resumable"] is False

        runner.error = NoSourcesError()
        nothing = start(client, "Nothing to find", key)["id"]
        assert wait_for_status(client, nothing, DONE)["resumable"] is False


# --- how long a run is kept ------------------------------------------------
def test_a_workspace_keeps_runs_longer_and_pinned_ones_until_it_is_deleted(client):
    key = new_key()
    kept, pinned = finished(client, "Kept", key), finished(client, "Pinned", key)
    loose = finished(client, "Loose", {})
    answer = client.patch(f"{RESEARCH}/{pinned}", json={"pinned": True}, headers=key)
    assert (answer.json()["pinned"], answer.json()["expires_at"]) == (True, None)

    with client.app.state.web.db.session() as session:
        assert repo.delete_expired(session, repo.utcnow() + timedelta(days=30)) == 1
    assert client.get(f"{RESEARCH}/{loose}").status_code == 404
    assert client.get(f"{RESEARCH}/{kept}").status_code == 200

    with client.app.state.web.db.session() as session:
        repo.delete_expired(session, repo.utcnow() + timedelta(days=5000))
    assert topics(client, key) == ["Pinned"]


def test_only_so_many_runs_can_be_pinned():
    key = new_key()
    with TestClient(make_app(max_pinned_runs=1)) as client:
        first, second = finished(client, "One", key), finished(client, "Two", key)
        pin = {"pinned": True}

        assert client.patch(f"{RESEARCH}/{first}", json=pin, headers=key).status_code == 200
        assert client.patch(f"{RESEARCH}/{first}", json=pin, headers=key).status_code == 200
        refused = client.patch(f"{RESEARCH}/{second}", json=pin, headers=key)
        assert refused.json()["error"]["code"] == "too_many_pinned"
        client.patch(f"{RESEARCH}/{first}", json={"pinned": False}, headers=key)
        assert client.patch(f"{RESEARCH}/{second}", json=pin, headers=key).status_code == 200


def test_a_workspace_that_nobody_opens_is_deleted_with_its_pinned_runs(client):
    idle, used = new_key(), new_key()
    client.patch(
        f"{RESEARCH}/{finished(client, 'Idle', idle)}", json={"pinned": True}, headers=idle
    )
    finished(client, "Used", used)
    with client.app.state.web.db.session() as session:
        for workspace in session.scalars(select(Workspace)):
            workspace.last_seen_at = repo.utcnow() - timedelta(days=200)
    assert topics(client, used) == ["Used"]  # which counts as opening it

    client.app.state.web.jobs.cleanup()

    assert topics(client, idle) == []
    assert topics(client, used) == ["Used"]


# --- an answer that exists already -----------------------------------------
def test_a_workspace_gets_its_own_copy_of_a_recent_answer():
    runner = FakeRunner()
    mine, other = new_key(), new_key()
    with TestClient(make_app(runner, result_cache_ttl_hours=24, jobs_per_ip_per_hour=1)) as client:
        original = finished(client, "Same topic", mine)
        copy = start(client, "Same topic", other)

        assert len(runner.calls) == 1
        assert copy["id"] != original
        assert copy["cached"] is True and copy["owner_token"]
        assert client.get("/api/v1/usage").json()["jobs_today"] == 1
        # Asked again, the workspace has it already.
        assert start(client, "Same topic", mine)["id"] == original

        client.delete(f"{RESEARCH}/{original}", headers=mine)
        detail = client.get(f"{RESEARCH}/{copy['id']}").json()
        assert detail["result"]["report_markdown"].startswith("# Report")
        events = client.get(f"{RESEARCH}/{copy['id']}/events").text
        assert "run_completed" in events and "event: end" in events


def test_two_workspaces_behind_one_address_do_not_share_a_run_at_work():
    gate = threading.Event()
    with TestClient(make_app(FakeRunner(gate=gate))) as client:
        mine, other = new_key(), new_key()
        first = start(client, "Same topic", mine)["id"]

        assert start(client, "Same topic", mine)["id"] == first
        assert start(client, "Same topic", other)["id"] != first
        gate.set()


def test_only_the_workspace_of_a_run_sees_where_it_is_kept(client):
    key = new_key()
    job_id = finished(client, "A topic", key)
    client.patch(f"{RESEARCH}/{job_id}", json={"pinned": True}, headers=key)

    own = client.get(f"{RESEARCH}/{job_id}", headers=key).json()
    shared = client.get(f"{RESEARCH}/{job_id}", headers=new_key()).json()

    assert own["own"] == {"project_id": None, "pinned": True, "expires_at": None}
    assert shared["own"] is None and client.get(f"{RESEARCH}/{job_id}").json()["own"] is None
    assert shared["result"] == own["result"]


# --- runs from before the workspace ----------------------------------------
def test_earlier_runs_are_taken_over_with_their_owner_tokens(client):
    first, second = start(client, "First", {}), start(client, "Second", {})
    for job in (first, second):
        wait_for_status(client, job["id"], DONE)
    key = new_key()
    runs = [
        {"id": first["id"], "owner_token": first["owner_token"]},
        {"id": second["id"], "owner_token": "guessed"},
        {"id": "0" * 32, "owner_token": "unknown"},
    ]

    answer = client.post("/api/v1/workspace/claim", json={"runs": runs}, headers=key)

    assert answer.json() == {"claimed": [first["id"]]}
    assert topics(client, key) == ["First"]
    # A run has one workspace: its token does not move it to another.
    again = client.post("/api/v1/workspace/claim", json={"runs": runs[:1]}, headers=new_key())
    assert again.json() == {"claimed": []}


# --- projects --------------------------------------------------------------
def test_a_project_is_created_changed_archived_and_counted(client):
    key = new_key()
    body = {"name": "  Search\x00 quality ", "objective": "Which index?", "depth": "quick"}
    created = client.post(PROJECTS, json=body, headers=key)
    assert created.status_code == 201
    project = created.json()
    assert (project["name"], project["depth"], project["runs"]) == ("Search quality", "quick", 0)
    finished(client, "Topic", key, project_id=project["id"])

    changed = client.patch(
        f"{PROJECTS}/{project['id']}", json={"archived": True, "objective": None}, headers=key
    ).json()

    assert (changed["archived"], changed["objective"], changed["runs"]) == (True, None, 1)
    assert changed["name"] == "Search quality"
    assert client.get(PROJECTS, headers=key).json() == [changed]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"name": "  "}, "invalid_name"),
        ({"name": "x" * 121}, "invalid_request"),
        ({"name": "P", "model": "odd"}, "invalid_model"),
        ({"name": "P", "instructions": "x" * 1001}, "instructions_too_long"),
        ({"name": "P", "odd": 1}, "invalid_request"),
    ],
)
def test_invalid_projects_are_rejected(client, body, code):
    answer = client.post(PROJECTS, json=body, headers=new_key())

    assert (answer.status_code, answer.json()["error"]["code"]) == (422, code)


def test_a_project_of_another_workspace_does_not_exist(client):
    mine, other = new_key(), new_key()
    project = client.post(PROJECTS, json={"name": "P"}, headers=mine).json()["id"]
    job_id = finished(client, "Theirs", other)

    assert (
        client.patch(f"{PROJECTS}/{project}", json={"name": "X"}, headers=other).status_code == 404
    )
    assert client.delete(f"{PROJECTS}/{project}", headers=other).status_code == 404
    moved = client.patch(f"{RESEARCH}/{job_id}", json={"project_id": project}, headers=other)
    assert moved.status_code == 404
    body = {"topic": "A topic", "project_id": project}
    assert client.post(RESEARCH, json=body, headers=other).status_code == 404
    assert client.post(RESEARCH, json=body).status_code == 401


def test_deleting_a_project_keeps_its_runs_unless_they_are_named(client):
    key = new_key()
    ids = [client.post(PROJECTS, json={"name": n}, headers=key).json()["id"] for n in "AB"]
    for name, project in zip("AB", ids, strict=True):
        finished(client, f"Run {name}", key, project_id=project)

    client.delete(f"{PROJECTS}/{ids[0]}", headers=key)
    client.delete(f"{PROJECTS}/{ids[1]}?with_runs=true", headers=key)

    [run] = client.get(RESEARCH, headers=key).json()["runs"]
    assert (run["topic"], run["project_id"]) == ("Run A", None)
    assert client.get(PROJECTS, headers=key).json() == []


def test_a_workspace_holds_only_so_many_projects():
    with TestClient(make_app(max_projects=1)) as client:
        key = new_key()
        client.post(PROJECTS, json={"name": "A"}, headers=key)

        answer = client.post(PROJECTS, json={"name": "B"}, headers=key)

    assert answer.json()["error"]["code"] == "too_many_projects"


# --- the whole workspace ---------------------------------------------------
def test_a_deleted_workspace_leaves_nothing(client):
    key, other = new_key(), new_key()
    project = client.post(PROJECTS, json={"name": "P"}, headers=key).json()["id"]
    pinned = finished(client, "Pinned", key, project_id=project)
    client.patch(f"{RESEARCH}/{pinned}", json={"pinned": True}, headers=key)
    finished(client, "Theirs", other)
    summary = client.get("/api/v1/workspace", headers=key).json()
    assert (summary["exists"], summary["projects"], summary["pinned_runs"]) == (True, 1, 1)
    assert summary["runs"] == {"succeeded": 1}

    assert client.delete("/api/v1/workspace", headers=key).status_code == 204

    assert client.get("/api/v1/workspace", headers=key).json()["exists"] is False
    assert client.get(f"{RESEARCH}/{pinned}").status_code == 404
    assert topics(client, other) == ["Theirs"]
    assert client.delete("/api/v1/workspace", headers=key).status_code == 204
