"""What the program logs about a run and its requests, and what it keeps out of the log."""

from __future__ import annotations

import io
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from research_team import calls
from research_team.calls import CallHistory, outgoing
from research_team.config import AppConfig
from research_team.exceptions import WorkflowError
from research_team.llm import ChatClient, QuotaMeter
from research_team.logging_config import (
    JsonFormatter,
    TextFormatter,
    configure_logging,
    formatter_for,
    get_logger,
    in_context,
    run_id_var,
)
from research_team.pages import PageReader
from research_team.providers import ProviderSpec
from research_team.retrieval import search_all
from research_team.search import SerperSearch
from research_team.web.settings import WebSettings
from tests.test_workspaces import RESEARCH, new_key, start
from tests.web_helpers import FakeRunner, make_app, wait_for_status


@pytest.fixture(autouse=True)
def history(monkeypatch) -> CallHistory:
    fresh = CallHistory()
    monkeypatch.setattr(calls, "HISTORY", fresh)
    monkeypatch.setattr("research_team.web.routes.HISTORY", fresh)
    return fresh


@pytest.fixture
def lines(monkeypatch):
    """Everything the package logs, as the JSON objects that a log service would get."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = get_logger()
    monkeypatch.setattr(logger, "handlers", [*logger.handlers, handler])
    monkeypatch.setattr(logger, "level", logging.DEBUG)
    logging.getLogger("research_team.calls").setLevel(logging.NOTSET)
    logger.manager._clear_cache()  # type: ignore[attr-defined]
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]


# --- the form of a line --------------------------------------------------------
def record(message: str = "HTTP request", **fields: object) -> logging.LogRecord:
    made = logging.LogRecord("research_team.web", logging.INFO, "", 1, message, (), None)
    made.fields = fields
    return made


def test_json_keeps_the_values_apart_and_stays_on_one_line():
    token = run_id_var.set("0123abcd")
    try:
        text = JsonFormatter().format(record("first\nsecond", status=200, seconds=0.5))
    finally:
        run_id_var.reset(token)

    assert "\n" not in text
    line = json.loads(text)
    assert (line["message"], line["status"], line["run_id"]) == ("first\nsecond", 200, "0123abcd")
    assert (line["level"], line["logger"]) == ("info", "research_team.web")
    assert line["time"].endswith("+00:00")
    assert "request_id" not in line


def test_text_shows_the_same_values():
    assert TextFormatter().format(record(status=200)) == "HTTP request status=200"
    line = formatter_for("text").format(record(status=200))
    assert line.endswith("INFO research_team.web: HTTP request status=200")


def test_an_error_is_logged_with_its_traceback_as_json():
    try:
        raise ValueError("broken")
    except ValueError as exc:
        made = record()
        made.exc_info = (type(exc), exc, exc.__traceback__)

    assert "ValueError: broken" in json.loads(JsonFormatter().format(made))["exception"]


def test_the_style_can_change_and_handlers_of_others_stay(monkeypatch):
    logger = get_logger()
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    configure_logging("INFO")
    configure_logging("DEBUG", style="json")

    assert [type(handler.formatter) for handler in logger.handlers] == [JsonFormatter]
    assert logger.handlers[0].level == logging.DEBUG

    foreign = logging.NullHandler()
    monkeypatch.setattr(logger, "handlers", [foreign])
    configure_logging("INFO")
    assert logger.handlers == [foreign]


@pytest.mark.parametrize(
    ("style", "level", "shown"),
    [("rich", "INFO", False), ("rich", "DEBUG", True), ("json", "INFO", True)],
)
def test_single_requests_are_hidden_on_a_terminal(monkeypatch, style, level, shown):
    logger = get_logger()
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    configure_logging(level, style=style)

    assert get_logger("calls").isEnabledFor(logging.INFO) is shown


def test_an_unknown_format_stops_the_server():
    with pytest.raises(Exception, match="LOG_FORMAT must be text or json"):
        WebSettings(log_format="xml")


# --- requests that leave the program -------------------------------------------
def test_a_request_to_a_model_is_logged_without_the_prompt(lines, history):
    answers = iter(
        [
            httpx.Response(500, json={"error": {"message": "busy"}}),
            httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "my answer"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 3},
                },
            ),
        ]
    )
    client = ChatClient(
        ProviderSpec("groq", "Groq", "m", "secret-key"),
        AppConfig(groq_api_key="secret-key", serper_api_key="s"),
        http=httpx.Client(transport=httpx.MockTransport(lambda _: next(answers))),
        meter=QuotaMeter(),
    )
    client.guard.control.wait = lambda _: None  # type: ignore[method-assign]

    client.chat([{"role": "user", "content": "my prompt"}], max_tokens=9, purpose="write")

    failed, answered = (line for line in lines() if line["message"] == "model request")
    assert (failed["to"], failed["purpose"], failed["outcome"]) == (
        "groq:m",
        "write",
        "TransientError",
    )
    assert (answered["outcome"], answered["prompt_tokens"], answered["completion_tokens"]) == (
        "ok",
        12,
        3,
    )
    text = json.dumps(lines())
    assert not any(word in text for word in ("my prompt", "my answer", "secret-key"))
    (state,) = history.states()
    assert (state.requests, state.failed, state.failing) == (2, 1, False)


def test_searches_and_pages_are_logged_with_the_run_and_without_words(lines, history):
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "google.serper.dev":
            return httpx.Response(200, json={"organic": []})
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(answer))
    token = run_id_var.set("0123abcd")
    try:
        search_all(SerperSearch("k", client=http), ["secret words", "more words"], num_results=3)
        reader = PageReader(client=http, resolve=lambda *_: ["93.184.216.34"])
        reader.read("https://example.org/secret-words?q=more")
        reader.read("http://[broken")
    finally:
        run_id_var.reset(token)

    logged = [line for line in lines() if line["logger"] == "research_team.calls"]
    assert [(line["message"], line["to"], line["outcome"]) for line in logged] == [
        ("search request", "serper", "ok"),
        ("search request", "serper", "ok"),
        ("page request", "example.org", "HTTP 404"),
        ("page request", "?", "not a public web address"),
    ]
    assert {line["run_id"] for line in logged} == {"0123abcd"}
    assert "words" not in json.dumps(lines())
    assert [state.kind for state in history.states()] == ["search"]


def test_many_threads_can_share_one_context():
    token = run_id_var.set("shared")
    barrier = threading.Barrier(4)

    def look(_: int) -> str:
        barrier.wait(timeout=5)
        return run_id_var.get()

    try:
        with ThreadPoolExecutor(4) as pool:
            assert list(pool.map(in_context(look), range(4))) == ["shared"] * 4
    finally:
        run_id_var.reset(token)


# --- how the providers are doing -----------------------------------------------
def ask(outcomes: str) -> None:
    for letter in outcomes:
        try:
            with outgoing("search", "serper"):
                if letter == "x":
                    raise WorkflowError("no")
        except WorkflowError:
            pass


@pytest.mark.parametrize(
    ("outcomes", "failing"), [("", None), ("xx", False), ("xxx", True), ("xxx.", False)]
)
def test_a_provider_fails_after_three_requests_without_an_answer(history, outcomes, failing):
    ask(outcomes)
    states = history.states()
    assert (states[0].failing if states else None) is failing


def test_an_old_failure_says_nothing_about_now(monkeypatch):
    now = [0.0]
    old = CallHistory(clock=lambda: now[0])
    for _ in range(3):
        old.add("model", "groq:m", "TransientError")
    assert old.states()[0].failing
    now[0] = 1_000.0
    assert not old.states()[0].failing


def test_only_the_last_requests_are_kept(history):
    ask("x" * 30 + "." * 20)
    (state,) = history.states()
    assert (state.requests, state.failed) == (20, 0)


def test_readiness_reports_the_requests_of_real_runs(history):
    with TestClient(make_app()) as client:
        ask(".")
        healthy = client.get("/api/health/ready").json()
        ask("xxx")
        answer = client.get("/api/health/ready")

    assert healthy["services"][0]["failing"] is False
    (service,) = answer.json()["services"]
    assert (service["name"], service["failed"], service["last_outcome"]) == (
        "serper",
        3,
        "WorkflowError",
    )
    # The server itself can work, so the host must not restart it.
    assert (answer.status_code, answer.json()["status"]) == (200, "degraded")


# --- requests that arrive --------------------------------------------------------
def test_a_request_is_logged_by_its_route(lines, tmp_path):
    (tmp_path / "index.html").write_text("app", encoding="utf-8")
    with TestClient(make_app(static_dir=tmp_path)) as client:
        for target in (get_logger(), *get_logger().handlers):
            target.setLevel(logging.DEBUG)
        key = new_key()
        run = start(client, "a topic nobody should see", key)["id"]
        wait_for_status(client, run, {"succeeded"})
        client.get(f"{RESEARCH}?q=words", headers={**key, "X-Request-ID": "my-request-1"})
        client.get(f"/research/{run}")
        client.get("/api/health")
        client.get("/api/v1/nothing")

    requests = [line for line in lines() if line["message"] == "HTTP request"]
    by_route = {line["route"]: line for line in requests}
    assert by_route["/api/v1/research"]["request_id"] == "my-request-1"
    assert by_route["/api/v1/research/{job_id}/status"]["status"] == 200
    assert by_route["website"]["level"] == by_route["/api/health"]["level"] == "debug"
    assert by_route["/{path:path}"]["status"] == 404
    finished = next(line for line in lines() if "The run succeeded" in line["message"])
    assert finished["run_id"] == run[:8]
    text = json.dumps(lines())
    assert run not in text and "words" not in text and "nobody" not in text


def test_the_log_of_requests_can_be_switched_off(lines):
    with TestClient(make_app(access_log=False)) as client:
        client.get("/api/v1/meta")

    assert not [line for line in lines() if line["message"] == "HTTP request"]


def test_an_unexpected_error_of_a_run_shows_no_topic_to_the_log(lines):
    with TestClient(make_app(FakeRunner(error=RuntimeError("bug")))) as client:
        run = start(client, "a topic nobody should see", new_key())["id"]
        wait_for_status(client, run, {"failed"})

    (failed,) = (line for line in lines() if line["level"] == "error")
    assert failed["run_id"] == run[:8]
    assert "RuntimeError: bug" in failed["exception"]
    assert "nobody" not in json.dumps(lines())
