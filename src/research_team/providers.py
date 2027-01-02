"""The model providers, retries of single requests, and cancellation.

Providers
---------
Groq (the default), Google Gemini, OpenRouter, any OpenAI-compatible endpoint and a
self-hosted Ollama server all speak the same chat API (:mod:`research_team.llm`). A
:class:`ProviderSpec` says which one a request goes to. Credentials are passed explicitly
and never written to ``os.environ``.

Retries
-------
:class:`CallGuard` wraps each *single* request. A transient failure (rate limit, timeout,
connection error, 5xx) repeats only that request, with exponential backoff and jitter, and
honours the provider's ``Retry-After``. If the retries are used up, or the provider asks for
a longer wait than the run may spend (a used-up daily quota), the next configured model
takes over for the rest of the run.

Cancellation
------------
Before every request the guard checks the run's :class:`RunControl`, so a cancelled or
timed-out run stops at the next request.
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .config import AppConfig
from .exceptions import (
    ConfigError,
    ProviderUnavailableError,
    RateLimitExceededError,
)
from .logging_config import get_logger
from .progress import EventType, ProgressCallback, ProgressEvent, RunControl, Stage, emit

log = get_logger("providers")

_BASE_RETRY_DELAY = 2.0
_MAX_RETRY_DELAY = 60.0
#: A hosted model answers within seconds; a self-hosted one may need minutes.
HOSTED_TIMEOUT_SECONDS = 90.0
_SELF_HOSTED = {"ollama", "openai_compatible"}
_REASONING_MODEL_MARKERS = ("gpt-oss", "qwen3", "deepseek-r1", "o3", "o4")


@dataclass(frozen=True)
class ProviderSpec:
    """One model of one provider, and how to reach it."""

    name: str
    label: str
    model: str
    api_key: str | None = None
    base_url: str | None = None

    def __repr__(self) -> str:  # never leak credentials into logs
        return f"ProviderSpec(name={self.name!r}, model={self.model!r})"


_LABELS = {
    "groq": "Groq",
    "gemini": "Google Gemini",
    "openrouter": "OpenRouter",
    "openai_compatible": "OpenAI-compatible endpoint",
    "ollama": "Ollama (self-hosted)",
}


def is_reasoning_model(model: str) -> bool:
    """Whether ``model`` takes a reasoning effort."""
    return any(marker in model.lower() for marker in _REASONING_MODEL_MARKERS)


def provider_spec(name: str, config: AppConfig, model: str | None = None) -> ProviderSpec:
    """Build the :class:`ProviderSpec` for provider ``name``."""
    missing = config.missing_credentials(name)
    if missing:
        raise ConfigError(missing)
    label = _LABELS[name]
    chosen = model or config.model_for(name)
    keys = {
        "groq": config.groq_api_key,
        "gemini": config.gemini_api_key,
        "openrouter": config.openrouter_api_key,
        "openai_compatible": config.openai_compatible_api_key,
    }
    addresses = {
        "openai_compatible": config.openai_compatible_base_url,
        "ollama": config.ollama_base_url,
    }
    return ProviderSpec(name, label, chosen, keys.get(name) or None, addresses.get(name))


def resolve_providers(config: AppConfig, model: str | None = None) -> list[ProviderSpec]:
    """Primary provider (optionally with a model override) followed by usable fallbacks.

    Fallbacks without credentials are skipped with a warning rather than
    failing the run: they are an optional safety net.
    """
    specs = [provider_spec(config.llm_provider, config, model)]
    seen = {(specs[0].name, specs[0].model)}
    for entry in config.fallback_providers:
        # "provider" or "provider:model" — e.g. "groq:openai/gpt-oss-20b". Free-tier
        # token-per-minute limits are per model, so another model on the same
        # provider is a genuine, free fallback.
        name, _, fallback_model = entry.partition(":")
        if config.missing_credentials(name):
            log.warning("Skipping fallback provider %s: not configured", name)
            continue
        spec = provider_spec(name, config, fallback_model or None)
        if (spec.name, spec.model) in seen:
            continue
        seen.add((spec.name, spec.model))
        specs.append(spec)
    return specs


# --------------------------------------------------------------------------- #
# Retries
# --------------------------------------------------------------------------- #
_TRY_AGAIN_IN = re.compile(
    r"try again in\s+(?:(?P<h>\d+)h)?(?:(?P<m>\d+)m)?(?P<n>\d+(?:\.\d+)?)(?P<unit>ms|s)\b",
    re.IGNORECASE,
)


def _retry_after_seconds(exc: BaseException) -> float | None:
    """Extract the provider's wait hint (seconds) from a rate-limit error.

    Uses the ``Retry-After`` header when the response carries one, otherwise the
    provider's message (Groq: "Please try again in 7.66s" / "in 1h2m3.5s" /
    "in 520ms").
    """
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers:
        try:
            value = headers.get("retry-after")
            if value is not None and math.isfinite(seconds := float(value)):
                return max(0.0, seconds)
        except Exception:  # not a number, or a response object with other headers
            pass
    match = _TRY_AGAIN_IN.search(str(exc))
    if match is None:
        return None
    amount = float(match.group("n"))
    seconds = amount / 1000 if match.group("unit").lower() == "ms" else amount
    return int(match.group("h") or 0) * 3600 + int(match.group("m") or 0) * 60 + seconds


def _rate_limit_message(hint: float | None) -> str | None:
    """What a visitor reads: the wait the provider asks for, rounded up, if it gave one."""
    if hint is None:
        return None
    minutes = math.ceil(hint / 60)
    if minutes <= 1:
        wait = "a minute"
    elif minutes < 120:
        wait = f"{minutes} minutes"
    else:
        wait = f"{math.ceil(minutes / 60)} hours"
    return (
        "The AI provider's free-tier rate limit was reached. "
        f"The provider asks for a wait of about {wait}."
    )


class CallGuard:
    """Retries one LLM call with backoff + jitter and enforces cancellation.

    It knows no provider: the client tells it which exceptions mean what.
    """

    def __init__(
        self,
        *,
        control: RunControl | None = None,
        max_retries: int = 3,
        on_progress: ProgressCallback | None = None,
        provider: str = "",
        base_delay: float = _BASE_RETRY_DELAY,
        max_delay: float = _MAX_RETRY_DELAY,
        rng: Callable[[], float] = random.random,
        transient: tuple[type[BaseException], ...] = (),
        rate_limit: type[BaseException] | None = None,
        fatal: tuple[type[BaseException], ...] = (),
        rate_limit_budget: float = 60.0,
    ) -> None:
        self.control = control or RunControl()
        self.max_retries = max_retries
        #: Total seconds one request may spend waiting out rate limits. Free-tier
        #: token-per-minute windows need up to a minute to clear, so rate limits
        #: are retried against a time budget rather than a fixed attempt count.
        self.rate_limit_budget = rate_limit_budget
        self.on_progress = on_progress
        self.provider = provider
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._rng = rng
        self._transient = transient
        self._rate_limit = rate_limit
        self._fatal = fatal
        self._stage: Stage | None = None
        self.calls = 0
        #: The error that ended the last request for good. Further requests of the same stage
        #: fail with it at once instead of asking an exhausted provider again.
        self._tripped: BaseException | None = None

    @property
    def stage(self) -> Stage | None:
        """The stage currently executing; set by the engine before each stage."""
        return self._stage

    @stage.setter
    def stage(self, value: Stage | None) -> None:
        self._stage = value
        self._tripped = None  # a new stage (or a fallback attempt) starts clean

    def delay_for(self, attempt: int, exc: BaseException | None = None) -> float:
        """Backoff for retry ``attempt`` (1-based): exponential, capped, jittered."""
        exponential = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        delay = exponential * (0.5 + self._rng() / 2)  # "equal jitter"
        hint = _retry_after_seconds(exc) if exc is not None else None
        if hint is not None:
            delay = max(delay, min(hint, self.max_delay))
        return delay

    def run(self, call: Callable[[], Any]) -> Any:
        if self._tripped is not None:
            raise self._tripped
        try:
            return self._run(call)
        except (RateLimitExceededError, ProviderUnavailableError) as exc:
            self._tripped = exc
            raise

    def _run(self, call: Callable[[], Any]) -> Any:
        attempt = 0
        transient_failures = 0
        rate_limit_waited = 0.0
        while True:
            self.control.check()
            self.calls += 1
            emit(
                self.on_progress,
                ProgressEvent(
                    EventType.LLM_CALL,
                    self.stage,
                    "Model request sent",
                    {"provider": self.provider, "attempt": attempt + 1},
                ),
            )
            try:
                return call()
            except self._fatal as exc:
                # Not retryable: bad key, unknown model, or no access. Surface a clear
                # error; the engine may still switch to a fallback provider.
                raise ProviderUnavailableError(
                    f"{self.provider} rejected the request ({type(exc).__name__}): {exc}",
                    public_message=(
                        "The AI provider rejected the request (invalid API key or unavailable "
                        "model). The server operator needs to update its configuration."
                    ),
                ) from exc
            except self._transient as exc:
                attempt += 1
                is_rate_limit = self._rate_limit is not None and isinstance(exc, self._rate_limit)
                delay = self.delay_for(attempt, exc)
                if is_rate_limit:
                    # The whole hint counts, not the capped pause: a retry before the provider
                    # is ready costs time and gets the same answer.
                    hint = _retry_after_seconds(exc)
                    if rate_limit_waited + max(delay, hint or 0.0) > self.rate_limit_budget:
                        raise RateLimitExceededError(
                            f"{self.provider} rate-limited the request (waited "
                            f"{rate_limit_waited:.0f}s of at most {self.rate_limit_budget:.0f}s): "
                            f"{exc}",
                            public_message=_rate_limit_message(hint),
                        ) from exc
                    rate_limit_waited += delay
                else:
                    transient_failures += 1
                    if transient_failures > self.max_retries:
                        raise ProviderUnavailableError(
                            f"{self.provider} failed after {self.max_retries} retries: {exc}"
                        ) from exc
                reason = "rate limited" if is_rate_limit else type(exc).__name__
                log.warning(
                    "Transient %s error (%s); retry #%d in %.1fs",
                    self.provider,
                    reason,
                    attempt,
                    delay,
                )
                emit(
                    self.on_progress,
                    ProgressEvent(
                        EventType.RETRY,
                        self.stage,
                        f"Provider {reason}; retrying in {delay:.0f}s",
                        {
                            "provider": self.provider,
                            "attempt": attempt,
                            "max_retries": self.max_retries,
                            "delay_seconds": round(delay, 1),
                            "rate_limited": is_rate_limit,
                        },
                    ),
                )
                self.control.wait(delay)


def request_timeout(spec: ProviderSpec, config: AppConfig) -> float | None:
    """Seconds before a single request counts as failed and is retried.

    The run's own time limit is only checked between requests, so without this a
    stalled connection would hold a job for good.
    """
    if config.request_timeout is not None:
        return float(config.request_timeout)
    return None if spec.name in _SELF_HOSTED else HOSTED_TIMEOUT_SECONDS
