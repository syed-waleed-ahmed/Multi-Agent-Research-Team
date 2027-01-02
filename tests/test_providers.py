"""Tests for provider resolution and the per-call retry guard."""

from __future__ import annotations

import pytest

from research_team.config import AppConfig
from research_team.exceptions import (
    ConfigError,
    ProviderUnavailableError,
    RateLimitExceededError,
    WorkflowCancelledError,
)
from research_team.progress import EventType, RunControl, Stage
from research_team.providers import (
    HOSTED_TIMEOUT_SECONDS,
    CallGuard,
    _retry_after_seconds,
    provider_spec,
    request_timeout,
    resolve_providers,
)


class Transient(Exception):
    pass


class RateLimited(Transient):
    def __init__(self, retry_after: str | None = None):
        super().__init__("429")
        headers = {"retry-after": retry_after} if retry_after else {}
        self.response = type("R", (), {"headers": headers})()


class Fatal(Exception):
    pass


class FakeControl(RunControl):
    """RunControl whose waits are recorded instead of slept."""

    def __init__(self):
        super().__init__()
        self.waits: list[float] = []

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.check()


def _guard(control=None, events=None, max_retries=3, rng=lambda: 1.0, rate_limit_budget=60.0):
    return CallGuard(
        rate_limit_budget=rate_limit_budget,
        control=control or FakeControl(),
        max_retries=max_retries,
        on_progress=(events.append if events is not None else None),
        provider="TestProvider",
        base_delay=2.0,
        max_delay=60.0,
        rng=rng,
        transient=(Transient,),
        rate_limit=RateLimited,
        fatal=(Fatal,),
    )


# --------------------------------------------------------------------------- #
# CallGuard
# --------------------------------------------------------------------------- #
def test_retries_only_the_failed_call_then_succeeds():
    control, events = FakeControl(), []
    guard = _guard(control, events)
    guard.stage = Stage.RESEARCH
    attempts = {"n": 0}

    def call():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise Transient("boom")
        return "ok"

    assert guard.run(call) == "ok"
    assert attempts["n"] == 3
    # rng=1.0 -> full exponential delay: 2s then 4s.
    assert control.waits == [2.0, 4.0]
    retries = [e for e in events if e.type is EventType.RETRY]
    assert [e.data["attempt"] for e in retries] == [1, 2]
    assert all(e.stage is Stage.RESEARCH for e in events)
    assert guard.calls == 3


def test_jitter_stays_within_half_to_full_delay():
    low = _guard(rng=lambda: 0.0).delay_for(3)
    high = _guard(rng=lambda: 1.0).delay_for(3)
    assert low == pytest.approx(4.0)  # 8s * 0.5
    assert high == pytest.approx(8.0)


def test_delay_is_capped():
    assert _guard(rng=lambda: 1.0).delay_for(20) == 60.0


def test_retry_after_header_is_honoured():
    guard = _guard(rng=lambda: 0.0)
    assert guard.delay_for(1, RateLimited(retry_after="17")) == 17.0
    # Never above the cap even if the provider asks for longer.
    assert guard.delay_for(1, RateLimited(retry_after="999")) == 60.0


def test_rate_limits_are_retried_within_a_time_budget():
    control = FakeControl()
    guard = _guard(control, rate_limit_budget=5)  # rng=1.0 -> delays 2s, 4s, ...

    def call():
        raise RateLimited()

    with pytest.raises(RateLimitExceededError):
        guard.run(call)
    assert control.waits == [2.0]  # waiting 4s more would exceed the 5s budget
    assert guard.calls == 2


def test_rate_limits_are_not_bound_by_max_retries():
    control = FakeControl()
    guard = _guard(control, max_retries=0, rate_limit_budget=60)
    attempts = {"n": 0}

    def call():
        attempts["n"] += 1
        if attempts["n"] < 4:
            raise RateLimited()
        return "ok"

    assert guard.run(call) == "ok"
    assert control.waits == [2.0, 4.0, 8.0]


def _rate_limited_with(*hints: str | None):
    """A call that is rate limited once per hint and then works."""
    left = list(hints)

    def call():
        if left:
            raise RateLimited(retry_after=left.pop(0))
        return "ok"

    return call


@pytest.mark.parametrize("hint", ["61", "864", "10800"])
def test_a_wait_longer_than_the_budget_is_never_started(hint):
    control, events = FakeControl(), []
    guard = _guard(control, events, rate_limit_budget=60)

    with pytest.raises(RateLimitExceededError):
        guard.run(_rate_limited_with(hint))

    assert control.waits == []
    assert guard.calls == 1
    assert [e.type for e in events] == [EventType.LLM_CALL]  # no retry is announced


def test_a_wait_that_just_fits_the_budget_is_waited_out():
    control = FakeControl()
    guard = _guard(control, rate_limit_budget=60)

    assert guard.run(_rate_limited_with("60")) == "ok"
    assert control.waits == [60.0]


def test_a_wait_is_compared_with_what_is_left_of_the_budget():
    control = FakeControl()
    guard = _guard(control, rate_limit_budget=180)

    with pytest.raises(RateLimitExceededError):
        guard.run(_rate_limited_with("50", "150"))  # 150s would fit a fresh budget

    assert control.waits == [50.0]


def test_a_larger_budget_allows_a_wait_above_the_cap_of_one_pause():
    control = FakeControl()
    guard = _guard(control, rate_limit_budget=180)

    assert guard.run(_rate_limited_with("90", "30")) == "ok"
    assert control.waits == [60.0, 30.0]


@pytest.mark.parametrize(
    ("hint", "wait"),
    [
        ("61", "about 2 minutes"),
        ("864", "about 15 minutes"),
        ("3600", "about 60 minutes"),
        ("7300", "about 3 hours"),
    ],
)
def test_the_message_names_the_wait_the_provider_asks_for(hint, wait):
    with pytest.raises(RateLimitExceededError) as exc:
        _guard().run(_rate_limited_with(hint))
    assert f"asks for a wait of {wait}." in exc.value.public_message


def test_a_used_up_budget_names_a_short_wait_too():
    with pytest.raises(RateLimitExceededError) as exc:
        _guard(rate_limit_budget=10).run(_rate_limited_with("9", "7.66"))
    assert "asks for a wait of about a minute." in exc.value.public_message


def test_without_a_hint_the_message_promises_no_time():
    with pytest.raises(RateLimitExceededError) as exc:
        _guard(rate_limit_budget=0).run(_rate_limited_with(None))
    assert "rate limit was reached" in exc.value.public_message
    assert "minute" not in exc.value.public_message


def test_a_retry_after_header_that_is_no_real_number_is_ignored():
    control = FakeControl()
    guard = _guard(control)
    assert guard.run(_rate_limited_with("inf", "nan", "soon")) == "ok"
    assert control.waits == [2.0, 4.0, 8.0]  # the usual backoff


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Rate limit reached. Please try again in 7.66s. Visit ...", 7.66),
        ("Please try again in 1m2.5s.", 62.5),
        ("Please try again in 14m24s.", 864),
        ("Please try again in 1h12m3.5s.", 4323.5),
        ("Please try again in 2h0m0s.", 7200),
        ("please TRY AGAIN IN 520ms", 0.52),
        ("rate limited", None),
    ],
)
def test_retry_hint_is_parsed_from_provider_message(message, expected):
    result = _retry_after_seconds(Exception(message))
    assert result == (pytest.approx(expected) if expected is not None else None)


def test_message_hint_extends_the_backoff():
    class HintedRateLimit(RateLimited):
        def __str__(self):
            return "Please try again in 7.66s."

    assert _guard(rng=lambda: 0.0).delay_for(1, HintedRateLimit()) == pytest.approx(7.66)


def test_exhausted_transient_becomes_provider_unavailable():
    with pytest.raises(ProviderUnavailableError):
        _guard(max_retries=1).run(lambda: (_ for _ in ()).throw(Transient("down")))


def test_fatal_errors_are_not_retried():
    guard = _guard()
    with pytest.raises(ProviderUnavailableError) as exc:
        guard.run(lambda: (_ for _ in ()).throw(Fatal("model_not_found")))
    assert guard.calls == 1
    assert "invalid API key or unavailable model" in exc.value.public_message


def test_unexpected_errors_propagate_untouched():
    with pytest.raises(KeyError):
        _guard().run(lambda: {}["missing"])


def test_cancellation_is_checked_before_each_call():
    control = FakeControl()
    control.cancel()
    called = []
    with pytest.raises(WorkflowCancelledError):
        _guard(control).run(lambda: called.append(1))
    assert called == []


# --------------------------------------------------------------------------- #
# Provider resolution
# --------------------------------------------------------------------------- #
def test_resolve_primary_with_model_override(base_config):
    specs = resolve_providers(base_config, "openai/gpt-oss-20b")
    assert [s.name for s in specs] == ["groq"]
    assert specs[0].model == "openai/gpt-oss-20b"
    assert specs[0].api_key == "test-groq-key"


def test_same_provider_model_fallback():
    """Free-tier token limits are per model, so another Groq model is a real fallback."""
    config = AppConfig(
        groq_api_key="gk",
        serper_api_key="sk",
        fallback_providers=("groq:openai/gpt-oss-20b", "groq:openai/gpt-oss-120b"),
    )
    specs = resolve_providers(config)
    assert [(s.name, s.model) for s in specs] == [
        ("groq", "openai/gpt-oss-120b"),
        ("groq", "openai/gpt-oss-20b"),  # the duplicate of the primary is skipped
    ]


def test_fallbacks_without_credentials_are_skipped():
    config = AppConfig(
        groq_api_key="gk",
        serper_api_key="sk",
        fallback_providers=("gemini", "openrouter", "groq"),
        openrouter_api_key="ok",
    )
    specs = resolve_providers(config)
    assert [s.name for s in specs] == ["groq", "openrouter"]


def test_provider_spec_repr_hides_credentials(base_config):
    assert "test-groq-key" not in repr(provider_spec("groq", base_config))


def test_provider_spec_requires_credentials(base_config):
    with pytest.raises(ConfigError):
        provider_spec("gemini", base_config)


def test_openai_compatible_and_ollama_specs():
    config = AppConfig(
        llm_provider="openai_compatible",
        openai_compatible_base_url="http://localhost:1234/v1",
        openai_compatible_model="local-model",
        serper_api_key="sk",
    )
    spec = provider_spec("openai_compatible", config)
    assert spec.model == "local-model"
    assert spec.base_url == "http://localhost:1234/v1"
    ollama = provider_spec("ollama", config)
    assert ollama.model == "llama3.1"
    assert ollama.api_key is None


def test_guard_trips_after_terminal_error_until_next_stage():
    guard = _guard(max_retries=0, rate_limit_budget=0)
    calls = []

    def call():
        calls.append(1)
        raise RateLimited()

    with pytest.raises(RateLimitExceededError):
        guard.run(call)
    # The rest of the stage sends nothing more to a provider that has given up.
    with pytest.raises(RateLimitExceededError):
        guard.run(call)
    assert len(calls) == 1
    guard.stage = Stage.CODING
    assert guard.run(lambda: "ok") == "ok"


# --------------------------------------------------------------------------- #
# Time limit of a single request
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("settings", "provider", "seconds"),
    [
        ({}, "groq", HOSTED_TIMEOUT_SECONDS),
        ({"request_timeout": 30}, "groq", 30.0),
        ({"request_timeout": 30}, "ollama", 30.0),
        # A model on the user's own machine may need minutes for one answer.
        ({}, "ollama", None),
    ],
)
def test_a_stalled_request_cannot_hold_a_run_forever(settings, provider, seconds):
    config = AppConfig(groq_api_key="gk", serper_api_key="sk", **settings)

    assert request_timeout(provider_spec(provider, config), config) == seconds
