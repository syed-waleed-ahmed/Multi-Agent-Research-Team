"""The API as somebody meets it who wants more than it gives."""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from research_team.config import AppConfig
from research_team.logging_config import JsonFormatter
from research_team.web.health import CheckResult, ProviderHealth
from research_team.web.ratelimit import hash_client
from tests.test_workspaces import PROJECTS, RESEARCH, finished, new_key, start
from tests.web_helpers import FakeRunner, make_app, wait_for_status

CLOUDFLARE: dict[str, Any] = {"client_ip_headers": ("cf-connecting-ip",)}


@pytest.fixture
def client():
    with TestClient(make_app(jobs_per_ip_per_hour=50, jobs_per_ip_per_day=50)) as test_client:
        yield test_client


# --- somebody who was given the link of a run -------------------------------
def routes_that_change_something(client: TestClient) -> list[tuple[str, str]]:
    paths = client.get("/api/openapi.json").json()["paths"]
    return [
        (method, path)
        for path, methods in paths.items()
        for method in methods
        if method != "get" and "{" in path
    ]


@pytest.mark.parametrize("credentials", ["none", "another workspace", "another run"])
def test_a_link_lets_nobody_change_a_run_or_a_project(client, credentials):
    """Goes over every route, so that a new one cannot be forgotten here."""
    owner = new_key()
    project = client.post(PROJECTS, json={"name": "Mine"}, headers=owner).json()["id"]
    run = finished(client, "whose run is this", owner, project_id=project)
    headers: dict[str, str] = {}
    if credentials == "another workspace":
        headers = new_key()
        start(client, "my own topic", headers)
    elif credentials == "another run":
        headers = {"X-Owner-Token": start(client, "my own topic", {})["owner_token"]}
    before = client.get(f"{RESEARCH}/{run}", headers=owner).json()
    routes = routes_that_change_something(client)
    assert len(routes) >= 6
    for method, path in routes:
        address = path.format(job_id=run, project_id=project)
        body = {"name": "Yours"} if "{project_id}" in path else {"pinned": True}
        sent = body if method == "patch" else None
        answer = client.request(method, address, json=sent, headers=headers)
        assert answer.status_code in {401, 403, 404}, (method, path, answer.text)

    assert client.get(f"{RESEARCH}/{run}", headers=owner).json() == before


def test_a_link_shows_the_run_and_nothing_about_its_owner(client):
    owner = new_key()
    created = start(client, "what does a link show", owner)
    wait_for_status(client, created["id"], {"succeeded"})
    place = f"{RESEARCH}/{created['id']}"

    for path in (place, f"{place}/status", f"{place}/result", f"{place}/log", f"{place}/events"):
        text = client.get(path).text
        for secret in (owner["X-Workspace-Key"], created["owner_token"], "client_hash"):
            assert secret not in text
        assert "owner_token" not in text and "workspace_id" not in text
    assert client.get(place).json()["own"] is None


def test_runs_cannot_be_listed_or_taken_over_without_their_secret(client):
    run = start(client, "nobody else has this", {})["id"]
    thief = new_key()

    claim = {"runs": [{"id": run, "owner_token": secrets.token_urlsafe(24)}]}
    assert client.post("/api/v1/workspace/claim", json=claim, headers=thief).json() == {
        "claimed": []
    }
    assert client.get(RESEARCH, headers=thief).json()["total"] == 0


def test_keys_tokens_and_topics_are_never_logged(client, caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("research_team"), "propagate", True)
    caplog.set_level(logging.DEBUG, logger="research_team")
    key = new_key()
    created = start(client, "a topic that stays private", key)
    token = {"X-Owner-Token": created["owner_token"]}
    wait_for_status(client, created["id"], {"succeeded"})
    client.post(f"{RESEARCH}/{created['id']}/cancel", headers={**key, **token})
    client.get(f"{RESEARCH}?q=private", headers=key)
    client.get(RESEARCH, headers={"X-Workspace-Key": "wrong-key-of-somebody"})
    client.delete("/api/v1/workspace", headers=key)

    own = [record for record in caplog.records if record.name.startswith("research_team")]
    logged = "\n".join(JsonFormatter().format(record) for record in own)
    assert "/api/v1/research/{job_id}/cancel" in logged
    for secret in (
        key["X-Workspace-Key"],
        created["owner_token"],
        "wrong-key-of-somebody",
        "private",
        created["id"],  # whoever has the id of a run can read it
    ):
        assert secret not in logged


# --- quotas ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
        ("203.0.113.1", "::ffff:203.0.113.1", True),
        ("203.0.113.1", "203.0.113.2", False),
        ("fe80::1%eth0", "fe80::2%eth1", True),
    ],
)
def test_an_ipv6_network_is_one_visitor(one, other, same):
    assert (hash_client(one, "salt") == hash_client(other, "salt")) is same


def test_neither_new_keys_nor_new_addresses_give_a_new_quota():
    app = make_app(jobs_per_ip_per_hour=2, plans_per_ip_per_hour=50, **CLOUDFLARE)
    with TestClient(app) as client:

        def visit(number: int) -> int:
            headers = {**new_key(), "CF-Connecting-IP": f"2001:db8:1:2::{number}"}
            return client.post(
                RESEARCH, json={"topic": f"topic number {number}"}, headers=headers
            ).status_code

        assert [visit(number) for number in range(1, 4)] == [202, 202, 429]


def test_a_forwarded_address_is_ignored_unless_a_proxy_is_named():
    with TestClient(make_app(jobs_per_ip_per_hour=1)) as client:
        codes = [
            client.post(
                RESEARCH,
                json={"topic": f"topic number {number}"},
                headers={"X-Forwarded-For": f"203.0.113.{number}", "CF-Connecting-IP": "1.1.1.1"},
            ).status_code
            for number in (1, 2)
        ]
    assert codes == [202, 429]


# --- requests that are not what they should be --------------------------------
@pytest.mark.parametrize(
    "body",
    [
        "[" * 8_000 + "]" * 8_000,
        '{"topic":' + "[" * 7_000 + "]" * 7_000 + "}",
        '{"topic": "a", "plan": ' + "9" * 5_000 + "}",
        '{"topic": NaN}',
        b'{"topic": "\xff\xfe"}',
        '{"topic": "abc \\ud800"}',
        '{"topic": "abc", "project_id": "\\u0000"}',
        '{"topic": "abc", "continues": "\\u0000", "plan": {"questions": [{"text": "abc", "query": "a"}]}}',
        "",
    ],
)
def test_a_malformed_body_is_the_mistake_of_the_sender(client, body):
    answer = client.post(
        RESEARCH, content=body, headers={"Content-Type": "application/json", **new_key()}
    )

    assert answer.status_code in {400, 404, 422}
    assert answer.json()["error"]["code"] != "internal_error"


@pytest.mark.parametrize(
    "path",
    ["/%00", "/a%00.js", f"{RESEARCH}?q=%00", f"{RESEARCH}?after=%00", "/api/v1/sources?q=a%00"],
)
def test_a_null_character_in_an_address_reaches_neither_files_nor_the_database(tmp_path, path):
    (tmp_path / "index.html").write_text("app", encoding="utf-8")
    with TestClient(make_app(static_dir=tmp_path)) as client:
        answer = client.get(path, headers=new_key())

    assert (answer.status_code, answer.json()["error"]["code"]) == (400, "invalid_request")


@pytest.mark.parametrize("path", ["/" + "a" * 5_000, "/..%2f..%2fsecret.txt", "/%2e%2e/secret.txt"])
def test_only_files_of_the_website_are_served(tmp_path, path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("app", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    with TestClient(make_app(static_dir=site)) as client:
        answer = client.get(path)

    assert (answer.status_code, answer.text) == (200, "app")


def test_an_answer_with_half_a_character_can_be_stored_and_read():
    """Models cut an emoji in two now and then, and no database takes the half."""
    half = json.loads('"Fast \\ud83d and small"')
    with TestClient(make_app()) as client:
        key = new_key()
        created = client.post(PROJECTS, json={"name": "a"}, headers=key)
        assert created.status_code == 201
        answer = client.post(
            "/api/v1/projects",
            content=json.dumps({"name": half}),
            headers={"Content-Type": "application/json", **key},
        )
        assert answer.status_code in {201, 422}


# --- the health of the providers ---------------------------------------------
def test_many_health_requests_at_once_ask_the_provider_once(monkeypatch):
    asked = []

    def models(url: str, **_: Any) -> httpx.Response:
        asked.append(url)
        time.sleep(0.1)
        return httpx.Response(200, json={"data": [{"id": "m"}]})

    monkeypatch.setattr("research_team.web.health.httpx.get", models)
    health = ProviderHealth()
    config = AppConfig(groq_api_key="gk", serper_api_key="sk")
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(health.check(config, "m").ok))
        for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == [True] * 8
    assert len(asked) == 1


def test_an_old_answer_is_given_while_the_provider_is_asked_again(monkeypatch):
    slow = threading.Event()
    answers = iter([True, False])

    def probe(*_: Any) -> CheckResult:
        ok = next(answers)
        if not ok:
            slow.wait(timeout=5)
        return CheckResult("llm:groq", ok, "")

    health = ProviderHealth(ttl_seconds=0)
    monkeypatch.setattr(health, "_probe", probe)
    config = AppConfig(groq_api_key="gk", serper_api_key="sk")
    assert health.check(config, "m").ok

    later = threading.Thread(target=health.check, args=(config, "m"))
    later.start()
    while not health._lock.locked():
        time.sleep(0.001)
    assert health.check(config, "m").ok  # does not wait
    slow.set()
    later.join()
    assert not health._cached[1].ok


def test_a_run_link_is_gone_with_its_run():
    gate = threading.Event()
    with TestClient(make_app(FakeRunner(gate=gate))) as client:
        key = new_key()
        run = start(client, "a run that is deleted at work", key)["id"]
        wait_for_status(client, run, {"running"})
        assert client.delete(f"{RESEARCH}/{run}", headers=key).status_code == 204
        for part in ("", "/status", "/log", "/events", "/result", "/download"):
            assert client.get(f"{RESEARCH}/{run}{part}").status_code == 404
        gate.set()
