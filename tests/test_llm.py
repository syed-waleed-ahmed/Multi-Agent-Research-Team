"""Tests for the model client, against a scripted HTTP transport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from research_team.config import AppConfig
from research_team.exceptions import (
    ProviderUnavailableError,
    RateLimitExceededError,
    WorkflowCancelledError,
    WorkflowError,
)
from research_team.llm import (
    Attempt,
    ChatClient,
    QuotaMeter,
    Usage,
    base_url,
    complete,
    guard_errors,
    meter_key,
)
from research_team.progress import EventType, ProgressEvent, RunControl
from research_team.providers import CallGuard, provider_spec

CONFIG = AppConfig(
    groq_api_key="gk",
    serper_api_key="sk",
    gemini_api_key="gemini-key",
    openrouter_api_key="ok",
    openai_compatible_base_url="http://host:8080/v1/",
    openai_compatible_model="local",
    max_retries=2,
)
ASK = [{"role": "user", "content": "Plan it"}]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[str]


class Control(RunControl):
    """Records waits instead of sleeping."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float] = []

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.check()


def answer(content: str = "Hi", *, finish: str = "stop", **extra: Any) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        **extra,
    }


class Server:
    """Plays one scripted reply per request and keeps the requests."""

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def client(
    server: Server,
    provider: str = "groq",
    *,
    model: str | None = None,
    meter: QuotaMeter | None = None,
    control: Control | None = None,
    events: list[ProgressEvent] | None = None,
    attempts: list[Attempt] | None = None,
) -> ChatClient:
    spec = provider_spec(provider, CONFIG, model)
    guard = CallGuard(
        control=control or Control(),
        max_retries=CONFIG.max_retries,
        on_progress=events.append if events is not None else None,
        provider=spec.label,
        rng=lambda: 1.0,
        **guard_errors(),
    )
    return ChatClient(
        spec,
        CONFIG,
        guard=guard,
        http=httpx.Client(transport=httpx.MockTransport(server)),
        meter=meter or QuotaMeter(),
        on_attempt=attempts.append if attempts is not None else None,
    )


def error(status: int, message: str = "no", **headers: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": message}}, headers=headers)


# --------------------------------------------------------------------------- #
# The request
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("provider", "url", "key"),
    [
        ("groq", "https://api.groq.com/openai/v1", "gk"),
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-key"),
        ("openrouter", "https://openrouter.ai/api/v1", "ok"),
        ("openai_compatible", "http://host:8080/v1", None),
        ("ollama", "http://localhost:11434/v1", None),
    ],
)
def test_every_provider_is_one_address_and_one_key(provider, url, key):
    server = Server(answer())
    assert client(server, provider).chat(ASK, max_tokens=50).text == "Hi"

    request = server.requests[0]
    assert str(request.url) == f"{url}/chat/completions"
    assert request.headers.get("authorization") == (f"Bearer {key}" if key else None)
    assert base_url(provider_spec(provider, CONFIG)) == url


def test_the_request_names_the_budget_and_the_reasoning_effort():
    server = Server(answer(), answer(), answer())
    client(server).chat(ASK, max_tokens=50)
    assert server.body()["max_completion_tokens"] == 50
    assert server.body()["reasoning_effort"] == "low"
    assert server.body()["include_reasoning"] is False

    # Qwen's free output tokens would be gone after a few thoughts.
    client(server, model="qwen/qwen3.8-27b").chat(ASK, max_tokens=50, temperature=0)
    assert (server.body()["reasoning_effort"], server.body()["temperature"]) == ("none", 0)

    client(server, "ollama").chat(ASK, max_tokens=50)
    assert server.body()["max_tokens"] == 50
    assert "reasoning_effort" not in server.body()


def test_the_answer_comes_without_thoughts_and_with_its_usage():
    attempts: list[Attempt] = []
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "prompt_tokens_details": {"cached_tokens": 64},
    }
    server = Server(answer("<think>Hm.</think>\n\nThe answer", finish="length", usage=usage))
    completion = client(server, attempts=attempts).chat(ASK, max_tokens=50, purpose="plan")

    assert (completion.text, completion.finish_reason) == ("The answer", "length")
    assert completion.usage == Usage(100, 20, 64)
    assert (completion.usage + Usage(1, 2, 3)).total_tokens == 123
    assert [(a.purpose, a.outcome, a.usage) for a in attempts] == [
        ("plan", "ok", Usage(100, 20, 64))
    ]


# --------------------------------------------------------------------------- #
# Failures
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "failure",
    [
        error(503),
        error(498),
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("down"),
        httpx.Response(200, text="<html>gateway</html>"),
        httpx.Response(200, json={"choices": []}),
        # Groq, when it cannot take the output of gpt-oss apart. The request itself is fine.
        error(400, "Parsing failed. The model generated output that could not be parsed."),
        {"error": {"code": 502, "message": "the host failed"}},
        {"choices": [{"error": {"code": 503, "message": "busy"}, "finish_reason": "error"}]},
    ],
)
def test_a_failure_that_passes_is_tried_again(failure):
    attempts: list[Attempt] = []
    control = Control()
    server = Server(failure, answer())
    assert client(server, control=control, attempts=attempts).chat(ASK, max_tokens=5).text == "Hi"
    assert len(control.waits) == 1
    assert [attempt.outcome for attempt in attempts] == ["TransientError", "ok"]


def test_a_provider_that_stays_down_is_unavailable():
    with pytest.raises(ProviderUnavailableError):
        client(Server(error(500), error(500), error(500))).chat(ASK, max_tokens=5)


@pytest.mark.parametrize("status", [401, 402, 403, 404])
def test_a_rejected_request_is_not_repeated(status):
    server = Server(error(status, "bad key gk"))
    with pytest.raises(ProviderUnavailableError) as caught:
        client(server).chat(ASK, max_tokens=5)
    assert len(server.requests) == 1
    assert "gk" not in caught.value.public_message


def test_a_rate_limit_waits_as_long_as_the_provider_asks():
    control = Control()
    server = Server(error(429, **{"retry-after": "7"}), answer())
    client(server, control=control).chat(ASK, max_tokens=5)
    assert control.waits == [7.0]


def test_a_used_up_day_ends_at_once():
    server = Server(error(429, "Please try again in 14m24s"))
    with pytest.raises(RateLimitExceededError) as caught:
        client(server).chat(ASK, max_tokens=5)
    assert "15 minutes" in caught.value.public_message


def test_an_invalid_request_is_a_workflow_error():
    server = Server(error(413, "Request too large"))
    with pytest.raises(WorkflowError, match="Request too large"):
        client(server).chat(ASK, max_tokens=5)
    assert len(server.requests) == 1


def test_a_cancelled_run_sends_nothing():
    control = Control()
    control.cancel()
    server = Server(answer())
    with pytest.raises(WorkflowCancelledError):
        client(server, control=control).chat(ASK, max_tokens=5)
    assert server.requests == []


# --------------------------------------------------------------------------- #
# Answers of a given shape
# --------------------------------------------------------------------------- #
def test_groq_constrains_the_answer_to_the_schema():
    server = Server(answer('{"questions": ["a", "b"]}'))
    assert client(server).ask(ASK, Plan, max_tokens=99).questions == ["a", "b"]

    wanted = server.body()["response_format"]
    assert wanted["type"] == "json_schema"
    assert (wanted["json_schema"]["name"], wanted["json_schema"]["strict"]) == ("Plan", True)
    assert wanted["json_schema"]["schema"]["additionalProperties"] is False
    assert server.body()["temperature"] == 0


def test_openrouter_may_only_use_hosts_that_know_the_schema():
    server = Server(answer('{"questions": []}'))
    client(server, "openrouter").ask(ASK, Plan, max_tokens=99)
    assert server.body()["provider"] == {"require_parameters": True}


def test_a_server_without_schemas_gets_the_shape_in_the_prompt():
    good = answer('Here it is: {"questions": ["a"]} Done.')
    server = Server(error(400, "response_format json_schema is not supported"), good, good)
    asked = client(server, "openai_compatible")

    assert asked.ask(ASK, Plan, max_tokens=99).questions == ["a"]
    assert server.body()["response_format"] == {"type": "json_object"}
    assert '"questions"' in server.body()["messages"][-1]["content"]

    asked.ask(ASK, Plan, max_tokens=99)  # it remembers that, and does not ask again
    assert len(server.requests) == 3


@pytest.mark.parametrize(
    ("bad", "told"),
    [
        (answer('{"questions": "a"}'), "questions: Input should be a valid"),
        (answer("I cannot do that"), "no complete JSON object"),
        (answer('{"questions": ["a', finish="length"), "write less"),
        (error(400, "Generated JSON does not match the expected schema."), "did not fit"),
        (
            error(400, "Generated JSON does not match the schema. Error: maxItems: got 3, want 2"),
            "did not fit the schema: maxItems: got 3, want 2",
        ),
    ],
)
def test_a_wrong_answer_is_asked_for_once_more_with_the_reason(bad, told):
    server = Server(bad, answer('{"questions": []}'))
    assert client(server).ask(ASK, Plan, max_tokens=99).questions == []
    assert told in server.body()["messages"][-1]["content"]


def test_two_wrong_answers_end_the_attempt():
    server = Server(answer("no"), answer("no"))
    with pytest.raises(WorkflowError, match="no valid answer for plan"):
        client(server).ask(ASK, Plan, max_tokens=99, purpose="plan")


def test_another_invalid_request_is_not_taken_for_a_missing_schema():
    server = Server(error(400, "context length exceeded"))
    with pytest.raises(WorkflowError, match="context length"):
        client(server).ask(ASK, Plan, max_tokens=99)
    assert len(server.requests) == 1


# --------------------------------------------------------------------------- #
# Pacing
# --------------------------------------------------------------------------- #
class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def headers(remaining: int, limit: int = 6000) -> dict[str, str]:
    return {
        "x-ratelimit-limit-tokens": str(limit),
        "x-ratelimit-remaining-tokens": str(remaining),
    }


def test_the_meter_waits_for_the_tokens_that_are_missing():
    clock = Clock()
    meter = QuotaMeter(clock)
    assert meter.reserve("m", 5000) == 0  # nothing is known yet

    meter.update("m", headers(1000))
    assert meter.reserve("m", 1000) == 0
    assert meter.reserve("m", 500) == 5  # 100 tokens come back each second
    clock.now += 60
    assert meter.reserve("m", 5500) == 0
    assert meter.reserve("other", 9999) == 0


def test_the_meter_never_waits_for_more_than_a_full_minute_of_tokens():
    meter = QuotaMeter(Clock())
    meter.update("m", headers(6000))
    assert meter.reserve("m", 50_000) == 0
    assert meter.reserve("m", 50_000) == 60


def test_a_long_answer_is_booked_after_the_report():
    # Groq's headers count only a small part of the answer, measured with a live request.
    meter = QuotaMeter(Clock())
    meter.update("m", headers(6000), completion_tokens=3400)
    assert meter.reserve("m", 3000) == 0
    assert meter.reserve("m", 100) == 1


@pytest.mark.parametrize("report", [{}, headers(5, limit=0), {"x-ratelimit-limit-tokens": "x"}])
def test_the_meter_ignores_a_missing_or_odd_report(report):
    meter = QuotaMeter(Clock())
    meter.update("m", report)
    assert meter.reserve("m", 9999) == 0


def test_the_client_says_that_it_waits_for_quota():
    meter, control, events = QuotaMeter(Clock()), Control(), []
    first = httpx.Response(200, json=answer(), headers=headers(0))
    asked = client(Server(first, answer()), meter=meter, control=control, events=events)
    asked.chat(ASK, max_tokens=5)
    asked.chat([{"role": "user", "content": "x" * 3600}], max_tokens=5)

    assert control.waits == [pytest.approx(10.1, abs=0.2)]  # about 1,000 tokens at 100 a second
    waits = [event for event in events if event.type is EventType.QUOTA_WAIT]
    assert [event.message for event in waits] == [
        "Waiting 10s for the free-tier quota of openai/gpt-oss-120b"
    ]


# --------------------------------------------------------------------------- #
# One request outside a run
# --------------------------------------------------------------------------- #
def ask(server: Server, model: str | None = None, *, control: Control | None = None) -> str:
    guard = CallGuard(
        control=control or Control(), max_retries=1, rng=lambda: 1.0, **guard_errors()
    )
    return complete(
        provider_spec("groq", CONFIG, model),
        CONFIG,
        "Be brief.",
        "Hello",
        max_tokens=50,
        json_mode=True,
        guard=guard,
        http=httpx.Client(transport=httpx.MockTransport(server)),
    )


def test_a_single_request_is_guarded_and_repeatable():
    server = Server(
        error(429, "slow down", **{"retry-after": "1"}), answer('<think>{"x": 1}</think>{"ok": 1}')
    )

    assert ask(server, "qwen/qwen3.8-27b", control=(control := Control())) == '{"ok": 1}'

    assert len(control.waits) == 1
    body = server.body()
    assert body["model"] == "qwen/qwen3.8-27b"
    assert body["temperature"] == 0.0
    assert body["response_format"] == {"type": "json_object"}
    assert [message["role"] for message in body["messages"]] == ["system", "user"]


@pytest.mark.parametrize(
    ("model", "effort"), [("qwen/qwen3.8-27b", "none"), ("openai/gpt-oss-120b", "low")]
)
def test_a_model_thinks_only_as_much_as_it_allows(model, effort):
    ask(server := Server(answer()), model)

    assert server.body()["reasoning_effort"] == effort


@pytest.mark.parametrize(
    "message", ["Failed to validate JSON. See 'failed_generation'", "json_validate_failed"]
)
def test_an_answer_that_was_no_json_is_empty(message):
    assert ask(Server(error(400, message))) == ""


def test_another_refusal_is_an_error():
    with pytest.raises(WorkflowError):
        ask(Server(error(400, "context length exceeded")))


def test_the_meter_tells_how_many_requests_are_left():
    spec = provider_spec("groq", CONFIG)
    meter = QuotaMeter()
    assert meter.requests_left(meter_key(spec)) is None

    reply = httpx.Response(200, json=answer(), headers={"x-ratelimit-remaining-requests": "41"})
    client(Server(reply), meter=meter).chat(ASK, max_tokens=50)

    assert meter.requests_left(meter_key(spec)) == 41
