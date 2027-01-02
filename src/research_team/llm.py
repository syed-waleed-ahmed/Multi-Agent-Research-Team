"""One small client for every model provider: the OpenAI-compatible chat API over httpx.

Groq, Gemini, OpenRouter, Ollama and self-hosted servers all speak this API, so a request
is one POST and an answer is one JSON object. The client adds what the engine needs and
nothing else:

* **typed failures**, so :class:`~research_team.providers.CallGuard` knows what to retry;
* **answers that fit a schema** (:meth:`ChatClient.ask`). Where the provider can, it
  constrains the decoding; everywhere, the answer is validated here;
* **pacing** (:class:`QuotaMeter`): Groq reports in every answer how many tokens of the
  current minute are left, so the client waits for them instead of running into a 429;
* **usage** per request, for the run's own accounts.

No agent has tools, so there is no tool calling here. Model output is untrusted text: it
is parsed and validated, never executed.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .calls import outgoing
from .config import AppConfig
from .exceptions import ResearchTeamError, UnusableAnswerError, WorkflowError
from .journal import Journal
from .logging_config import get_logger
from .progress import EventType, ProgressEvent, RunControl, emit
from .providers import CallGuard, ProviderSpec, is_reasoning_model, request_timeout
from .text import visible

log = get_logger("llm")

Message = Mapping[str, str]
Answer = TypeVar("Answer", bound=BaseModel)

_BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
}
_INVALID_JSON = re.compile(r"json_validate_failed|does not match|validate[ _]json", re.I)
#: Groq could not take the output of the model apart (seen with gpt-oss on 2027-01-02). It
#: says so with a 400, but the request is fine and is answered the next time.
_GARBLED_OUTPUT = re.compile(r"output_parse_failed|output that could not be parsed", re.I)
_THINKING = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL)
#: Groq books about this much output when it admits a request, whatever its token budget
#: is (measured on 2027-01-01), and the rest once the answer is written.
_BOOKED_OUTPUT_TOKENS = 400
#: English text has about four characters per token; a little less keeps a reserve.
_CHARS_PER_TOKEN = 3.6
#: Shorter waits are left to the provider: it admits most of these requests.
_MIN_WAIT_SECONDS = 1.0


# --------------------------------------------------------------------------- #
# Failures of one request (CallGuard turns them into the engine's exceptions)
# --------------------------------------------------------------------------- #
class RequestError(Exception):
    """A request that got no usable answer. ``response`` carries the headers, if any came."""

    def __init__(self, message: str, response: httpx.Response | None = None) -> None:
        super().__init__(message)
        self.response = response


class TransientError(RequestError):
    """The same request can succeed later: no connection, a timeout or a server error."""


class RateLimitedError(TransientError):
    """The provider's limit is used up for now."""


class RejectedError(RequestError):
    """No retry helps: a wrong key, an unknown model or no credit."""


class InvalidRequestError(RequestError):
    """The provider did not accept this request (400, 413 or 422)."""


_REJECTED = frozenset({401, 402, 403, 404})
_INVALID = frozenset({400, 405, 409, 411, 413, 415, 422})


def _failure(status: int, message: str, response: httpx.Response) -> RequestError:
    text = f"HTTP {status}: {message}"
    if status == 429:
        return RateLimitedError(text, response)
    if status in _REJECTED:
        return RejectedError(text, response)
    if status in _INVALID and not _GARBLED_OUTPUT.search(message):
        return InvalidRequestError(text, response)
    return TransientError(text, response)


# --------------------------------------------------------------------------- #
# Usage and pacing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Usage:
    """Tokens of one request, as the provider counted them."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
            self.cached_tokens + other.cached_tokens,
        )


def estimate_tokens(text: str) -> int:
    """About how many tokens ``text`` has; slightly more than most tokenizers count."""
    return int(len(text) / _CHARS_PER_TOKEN) + 1


@dataclass
class _Window:
    limit: float
    available: float
    updated: float

    def refill(self, now: float) -> None:
        """The limit of a minute comes back continuously, a sixtieth of it each second."""
        self.available = min(self.limit, self.available + (now - self.updated) * self.limit / 60)
        self.updated = now


class QuotaMeter:
    """How many tokens a model still accepts this minute, as the provider last reported.

    One meter serves all runs of a process, because they share the account. Without a
    report (another provider, the first request) nothing waits.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: dict[str, _Window] = {}
        self._requests_left: dict[str, int] = {}

    def requests_left(self, model: str) -> int | None:
        """Requests the provider still accepts today, as far as it has said so."""
        with self._lock:
            return self._requests_left.get(model)

    def reserve(self, model: str, tokens: int) -> float:
        """Book ``tokens`` and return the seconds to wait until they are available."""
        with self._lock:
            window = self._windows.get(model)
            if window is None:
                return 0.0
            window.refill(self._clock())
            # A request above the whole limit cannot be waited for; the provider decides.
            needed = min(float(tokens), window.limit)
            wait = max(0.0, needed - window.available) * 60 / window.limit
            window.available -= needed
            return wait

    def update(self, model: str, headers: Mapping[str, str], completion_tokens: int = 0) -> None:
        """Take over what the provider reports; the written tokens are booked after it."""
        remaining_requests = headers.get("x-ratelimit-remaining-requests", "")
        if remaining_requests.isdigit():
            with self._lock:
                self._requests_left[model] = int(remaining_requests)
        try:
            limit = float(headers["x-ratelimit-limit-tokens"])
            remaining = float(headers["x-ratelimit-remaining-tokens"])
        except (KeyError, ValueError):
            return
        if limit <= 0:
            return
        unbooked = max(0, completion_tokens - _BOOKED_OUTPUT_TOKENS)
        with self._lock:
            self._windows[model] = _Window(limit, remaining - unbooked, self._clock())


#: Shared by all runs of this process.
METER = QuotaMeter()


# --------------------------------------------------------------------------- #
# The client
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Completion:
    """One answer of a model."""

    text: str
    usage: Usage
    #: ``stop`` for a complete answer, ``length`` for one that hit its token budget.
    finish_reason: str
    seconds: float


@dataclass(frozen=True)
class Attempt:
    """One request as it happened, for the run's trace. It never holds any prompt text."""

    provider: str
    model: str
    purpose: str
    seconds: float
    #: ``ok`` or the name of the failure.
    outcome: str
    usage: Usage = Usage()


class ChatClient:
    """Sends chat requests to one model of one provider."""

    def __init__(
        self,
        spec: ProviderSpec,
        config: AppConfig,
        *,
        control: RunControl | None = None,
        guard: CallGuard | None = None,
        http: httpx.Client | None = None,
        meter: QuotaMeter | None = None,
        on_attempt: Callable[[Attempt], None] | None = None,
        journal: Journal | None = None,
    ) -> None:
        self.spec = spec
        self.config = config
        self.guard = guard or CallGuard(
            control=control,
            max_retries=config.max_retries,
            provider=spec.label,
            rate_limit_budget=float(config.rate_limit_max_wait),
            **guard_errors(),
        )
        self._http = http or httpx.Client()
        self._owns_http = http is None
        self._meter = meter or METER
        self._on_attempt = on_attempt
        self._journal = journal
        self._url = f"{base_url(spec)}/chat/completions"
        #: How this model takes a schema; lowered once the provider refuses the better way.
        self._schema_mode = "strict" if spec.name in {"groq", "openrouter"} else "schema"

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def chat(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int,
        purpose: str = "",
        temperature: float | None = None,
        expected_tokens: int = _BOOKED_OUTPUT_TOKENS,
        response_format: Mapping[str, Any] | None = None,
    ) -> Completion:
        """Send one request, with the guard's retries, and return the answer.

        ``expected_tokens`` is a guess of the answer's length for the pacing; ``max_tokens``
        is the hard limit.
        """
        body = self._body(messages, max_tokens, temperature, response_format)
        key = self._journal.key("chat", body) if self._journal else ""
        kept = self._journal.get(key) if self._journal else None
        if kept is not None:
            usage = Usage(**kept["usage"])  # the report did cost this, if not today
            self._record(purpose, 0.0, "ok", usage)
            return Completion(kept["text"], usage, kept["finish_reason"], 0.0)
        prompt = sum(estimate_tokens(message["content"]) for message in messages)
        if response_format is not None:
            prompt += estimate_tokens(json.dumps(response_format))
        needed = prompt + min(expected_tokens, max_tokens)
        try:
            result = self.guard.run(lambda: self._send(body, needed, purpose))
        except ResearchTeamError:
            raise
        except RequestError as exc:
            raise WorkflowError(f"{self.spec.label} refused the request: {exc}") from exc
        assert isinstance(result, Completion)
        if self._journal:
            answer = {"text": result.text, "finish_reason": result.finish_reason}
            self._journal.put(key, {**answer, "usage": asdict(result.usage)})
        return result

    def ask(
        self,
        messages: Sequence[Message],
        answer: type[Answer],
        *,
        max_tokens: int,
        purpose: str = "",
        temperature: float = 0.0,
        expected_tokens: int = _BOOKED_OUTPUT_TOKENS,
    ) -> Answer:
        """An answer that fits the model class ``answer``, asked for at most twice.

        The fields of ``answer`` must not carry limits such as ``max_length``. Groq's strict
        mode decodes the structure only, checks limits on the finished answer and throws it
        away if one is broken (4 of 4 times in a test on 2027-01-01). So the prompt states
        the limits, and the caller cuts what is too long.

        Other providers can answer in a wrong shape; the second request says what was wrong.
        """
        conversation = list(messages)
        problem = ""
        for _ in range(2):
            try:
                completion = self._ask_once(
                    conversation,
                    answer,
                    max_tokens=max_tokens,
                    purpose=purpose,
                    temperature=temperature,
                    expected_tokens=expected_tokens,
                )
                try:
                    return parse_answer(completion.text, answer)
                except InvalidAnswerError as exc:
                    if completion.finish_reason != "length":
                        raise
                    raise InvalidAnswerError("it was cut off at its limit, write less") from exc
            except InvalidAnswerError as exc:
                problem = str(exc)
                log.warning("%s answered %s in a wrong shape: %s", self.spec.model, purpose, exc)
            note = f"Your last answer could not be used: {problem}. Answer with the JSON only."
            conversation = [*messages, {"role": "user", "content": note}]
        raise UnusableAnswerError(
            f"{self.spec.model} gave no valid answer for {purpose}: {problem}"
        )

    # -- internals ---------------------------------------------------------
    def _ask_once(
        self, messages: Sequence[Message], answer: type[BaseModel], **options: Any
    ) -> Completion:
        schema = answer.model_json_schema()
        while True:
            mode = self._schema_mode
            sent = list(messages)
            if mode == "json":
                # The provider guarantees JSON at most, so the prompt has to name the shape.
                shape = f"Answer with one JSON object that fits this schema:\n{json.dumps(schema)}"
                sent.append({"role": "user", "content": shape})
                wanted: dict[str, Any] = {"type": "json_object"}
            else:
                wanted = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": answer.__name__,
                        "strict": mode == "strict",
                        "schema": schema,
                    },
                }
            try:
                return self.chat(sent, response_format=wanted, **options)
            except WorkflowError as exc:
                cause = exc.__cause__
                if not isinstance(cause, InvalidRequestError):
                    raise
                if _INVALID_JSON.search(str(cause)):
                    reason = re.search(r"\bError: (.+)", str(cause))
                    detail = f": {reason.group(1)}" if reason else ""
                    raise InvalidAnswerError(f"it did not fit the schema{detail}") from exc
                if mode == "json" or not re.search(
                    r"response_format|json_schema|schema|structured", str(cause), re.I
                ):
                    raise
                log.info("%s takes no JSON schema; asking for plain JSON", self.spec.model)
                self._schema_mode = "json"

    def _body(
        self,
        messages: Sequence[Message],
        max_tokens: int,
        temperature: float | None,
        response_format: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        groq = self.spec.name == "groq"
        body: dict[str, Any] = {
            "model": self.spec.model,
            "messages": [dict(message) for message in messages],
            "temperature": self.config.temperature if temperature is None else temperature,
            # Groq deprecates the older name; the other servers all know it.
            "max_completion_tokens" if groq else "max_tokens": max_tokens,
        }
        if response_format is not None:
            body["response_format"] = dict(response_format)
            if self.spec.name == "openrouter":
                # Without this, OpenRouter may pick a host that ignores the schema.
                body["provider"] = {"require_parameters": True}
        if is_reasoning_model(self.spec.model):
            # Qwen can answer without reasoning, and on Groq's free tier it has to: 1,000
            # output tokens a minute (seen 2026-12-23) are gone after a few thoughts.
            qwen = "qwen3" in self.spec.model.lower()
            body["reasoning_effort"] = "none" if qwen else self.config.reasoning_effort
            if groq and not qwen:
                body["include_reasoning"] = False
        return body

    def _send(self, body: Mapping[str, Any], needed: int, purpose: str) -> Completion:
        key = meter_key(self.spec)
        self._wait_for_quota(key, needed)
        started = time.perf_counter()
        outcome, usage = "ok", Usage()
        try:
            with outgoing("model", key, purpose=purpose) as call:
                response = self._post(body)
                completion = self._read(response, started)
                usage = completion.usage
                call.details.update(
                    prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens
                )
            self._meter.update(key, response.headers, usage.completion_tokens)
            return completion
        except RequestError as exc:
            outcome = type(exc).__name__
            if exc.response is not None:
                self._meter.update(key, exc.response.headers)
            raise
        finally:
            self._record(purpose, round(time.perf_counter() - started, 3), outcome, usage)

    def _record(self, purpose: str, seconds: float, outcome: str, usage: Usage) -> None:
        if self._on_attempt is not None:
            self._on_attempt(
                Attempt(self.spec.name, self.spec.model, purpose, seconds, outcome, usage)
            )

    def _wait_for_quota(self, key: str, needed: int) -> None:
        wait = self._meter.reserve(key, needed)
        if wait < _MIN_WAIT_SECONDS:
            return
        log.info("Waiting %.1fs for the token quota of %s", wait, self.spec.model)
        emit(
            self.guard.on_progress,
            ProgressEvent(
                EventType.QUOTA_WAIT,
                self.guard.stage,
                f"Waiting {wait:.0f}s for the free-tier quota of {self.spec.model}",
                {
                    "provider": self.spec.name,
                    "model": self.spec.model,
                    "delay_seconds": round(wait, 1),
                },
            ),
        )
        self.guard.control.wait(wait)

    def _post(self, body: Mapping[str, Any]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.spec.api_key}"} if self.spec.api_key else {}
        try:
            response = self._http.post(
                self._url,
                json=body,
                headers=headers,
                timeout=request_timeout(self.spec, self.config),
            )
        except httpx.TimeoutException as exc:
            raise TransientError(f"no answer in time ({type(exc).__name__})") from exc
        except httpx.TransportError as exc:
            raise TransientError(f"no connection ({type(exc).__name__})") from exc
        if response.status_code != 200:
            raise _failure(response.status_code, _error_text(response), response)
        return response

    @staticmethod
    def _read(response: httpx.Response, started: float) -> Completion:
        try:
            data = response.json()
            # OpenRouter reports a failure of the host behind it inside a 200.
            choice = (data.get("choices") or [{}])[0]
            error = data.get("error") or choice.get("error")
            if error:
                code = error.get("code")
                status = code if isinstance(code, int) else 502
                raise _failure(status, str(error.get("message", "")), response)
            text = visible(choice["message"].get("content") or "").replace("\x00", "")
            usage = data.get("usage") or {}
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            return Completion(
                text=_THINKING.sub("", text).strip(),
                usage=Usage(
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                    int(cached),
                ),
                finish_reason=str(choice.get("finish_reason") or ""),
                seconds=time.perf_counter() - started,
            )
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise TransientError("the answer is not a chat completion", response) from exc


def meter_key(spec: ProviderSpec) -> str:
    """The name of a model's quota: a provider counts every model on its own."""
    return f"{spec.name}:{spec.model}"


def base_url(spec: ProviderSpec) -> str:
    """The address below which ``/chat/completions`` is found."""
    if spec.name in _BASE_URLS:
        return _BASE_URLS[spec.name]
    url = (spec.base_url or "").rstrip("/")
    return url if spec.name != "ollama" or url.endswith("/v1") else f"{url}/v1"


def guard_errors() -> dict[str, Any]:
    """The failures of this client in the terms of :class:`CallGuard`."""
    return {
        "transient": (TransientError,),
        "rate_limit": RateLimitedError,
        "fatal": (RejectedError,),
    }


def _error_text(response: httpx.Response) -> str:
    """The provider's own words. They go to the log and never to a visitor."""
    try:
        error = response.json()["error"]
        code = f" ({error['code']})" if isinstance(error, dict) and error.get("code") else ""
        message = error["message"] if isinstance(error, dict) else error
        return f"{message}{code}"[:500]
    except (ValueError, KeyError, TypeError):
        return response.text[:200]


def complete(
    spec: ProviderSpec,
    config: AppConfig,
    system: str,
    user: str,
    *,
    max_tokens: int,
    json_mode: bool = False,
    guard: CallGuard | None = None,
    http: httpx.Client | None = None,
) -> str:
    """One request outside a run, for the check of a finished report and the evaluation.

    Temperature is 0, so that repeating a check gives the same answer as far as the
    provider allows. An answer that the provider threw away because it was not valid JSON
    comes back as an empty string.
    """
    client = ChatClient(spec, config, guard=guard, http=http)
    try:
        return client.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max_tokens,
            temperature=0.0,
            response_format={"type": "json_object"} if json_mode else None,
        ).text
    except WorkflowError as exc:
        if json_mode and _INVALID_JSON.search(str(exc.__cause__)):
            log.warning("%s did not answer in valid JSON", spec.model)
            return ""
        raise
    finally:
        client.close()


# --------------------------------------------------------------------------- #
# Structured answers
# --------------------------------------------------------------------------- #
class InvalidAnswerError(Exception):
    """An answer that is no JSON object of the wanted shape."""


def parse_answer(text: str, answer: type[Answer]) -> Answer:
    """Validate a model's JSON answer; text around the object is ignored."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise InvalidAnswerError("it contains no complete JSON object")
    try:
        return answer.model_validate_json(text[start : end + 1])
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "the object"
        raise InvalidAnswerError(f"{where}: {first['msg']}") from exc
