"""Runtime configuration.

Design notes
------------
* Configuration is immutable (:class:`AppConfig` is a frozen dataclass) and is
  validated at construction time, so an invalid configuration fails fast with a
  clear :class:`~research_team.exceptions.ConfigError`.
* Credentials are passed *explicitly* to the model and search clients. They are
  never copied into ``os.environ``, so an ``AppConfig`` built in code always
  uses the keys it was given, even if different keys are exported.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from .exceptions import ConfigError
from .logging_config import LOG_LEVELS

# --------------------------------------------------------------------------- #
# Defaults
# --------------------------------------------------------------------------- #
# The model that collects evidence and writes. Groq's free tier gives every model a budget
# of its own (checked 2027-01-01: 100 requests and 200,000 tokens a day, 8,000 tokens a
# minute), so planning and checking go to openai/gpt-oss-20b; see pipeline.py.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GROQ_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
DEFAULT_OLLAMA_MODEL = "llama3.1"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_TEMPERATURE = 0.2
#: Output budget for the report (the longest answer of a run).
DEFAULT_SYNTHESIS_MAX_TOKENS = 5_000
DEFAULT_REASONING_EFFORT = "low"
DEFAULT_MAX_RETRIES = 3
DEFAULT_RATE_LIMIT_MAX_WAIT = 60
DEFAULT_LOG_LEVEL = "INFO"

#: Model providers the engine knows how to talk to.
SUPPORTED_PROVIDERS = ("groq", "gemini", "openrouter", "openai_compatible", "ollama")
#: Web-search providers, tried in this order when several keys are configured.
SUPPORTED_SEARCH_PROVIDERS = ("serper", "tavily")

# Guard rails so that misconfiguration is caught before an API call is ever made.
_MAX_TEMPERATURE = 2.0
_MAX_REASONABLE_TOKENS = 200_000


@dataclass(frozen=True)
class AppConfig:
    """Immutable, validated application configuration.

    Instances are typically created via :meth:`from_env`, but may also be built
    directly (useful for tests or for embedding the workflow in another system).
    The first two positional fields are kept for backward compatibility with
    1.x callers.
    """

    groq_api_key: str = ""
    serper_api_key: str = ""
    groq_model: str = DEFAULT_GROQ_MODEL
    #: For the Writer. The other agents select and compare, at temperature 0.
    temperature: float = DEFAULT_TEMPERATURE
    #: Output budget for the Writer's report.
    synthesis_max_tokens: int = DEFAULT_SYNTHESIS_MAX_TOKENS
    #: Retries for a *single* failed LLM call (never the whole pipeline).
    max_retries: int = DEFAULT_MAX_RETRIES
    #: Seconds one request may spend waiting out provider rate limits (free-tier
    #: token-per-minute windows reset within a minute). A longer wait is not started.
    rate_limit_max_wait: int = DEFAULT_RATE_LIMIT_MAX_WAIT
    #: Seconds one model request may take before it is repeated.
    request_timeout: int | None = None
    #: Wall-clock budget for a whole run in seconds (cooperative; checked per step).
    workflow_timeout: int | None = None
    log_level: str = DEFAULT_LOG_LEVEL
    #: Reasoning budget for reasoning models (gpt-oss, qwen3): low | medium | high.
    #: "low" keeps runs inside free-tier token-per-minute limits.
    reasoning_effort: str = DEFAULT_REASONING_EFFORT

    # --- provider selection ------------------------------------------------
    llm_provider: str = "groq"
    #: Providers tried, in order, when the current one is rate-limited/unavailable.
    fallback_providers: tuple[str, ...] = ()
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    openrouter_api_key: str = ""
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    openai_compatible_base_url: str = ""
    openai_compatible_api_key: str = ""
    openai_compatible_model: str = ""
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    tavily_api_key: str = ""
    search_providers: tuple[str, ...] = SUPPORTED_SEARCH_PROVIDERS
    #: Turns on the search for papers that runs next to the web search when the plan asks for it.
    openalex_api_key: str = ""
    #: Optional: PubMed is read without one too, at 3 instead of 10 requests a second.
    ncbi_api_key: str = ""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        errors: list[str] = []
        if self.llm_provider not in SUPPORTED_PROVIDERS:
            errors.append(
                f"LLM_PROVIDER must be one of {', '.join(SUPPORTED_PROVIDERS)} "
                f"(got {self.llm_provider!r})."
            )
        else:
            missing = self.missing_credentials(self.llm_provider)
            if missing:
                errors.append(missing)
        unknown_fallbacks = [
            entry
            for entry in self.fallback_providers
            if entry.partition(":")[0] not in SUPPORTED_PROVIDERS
            or (":" in entry and not entry.partition(":")[2].strip())
        ]
        if unknown_fallbacks:
            errors.append(
                "LLM_FALLBACK_PROVIDERS entries must be 'provider' or 'provider:model' with a "
                f"supported provider; invalid: {unknown_fallbacks}."
            )
        if not (self.serper_api_key or self.tavily_api_key):
            errors.append("SERPER_API_KEY is required (or set TAVILY_API_KEY).")
        unknown_search = [p for p in self.search_providers if p not in SUPPORTED_SEARCH_PROVIDERS]
        if unknown_search:
            errors.append(f"SEARCH_PROVIDERS contains unknown providers: {unknown_search}.")
        elif (self.serper_api_key or self.tavily_api_key) and not self.configured_search_providers:
            errors.append("SEARCH_PROVIDERS names no provider that has an API key.")
        if not self.groq_model.strip():
            errors.append("GROQ_MODEL must not be empty.")
        if not 0.0 <= self.temperature <= _MAX_TEMPERATURE:
            errors.append(f"GROQ_TEMPERATURE must be between 0.0 and {_MAX_TEMPERATURE}.")
        if not 1 <= self.synthesis_max_tokens <= _MAX_REASONABLE_TOKENS:
            errors.append(f"SYNTHESIS_MAX_TOKENS must be between 1 and {_MAX_REASONABLE_TOKENS}.")
        if self.rate_limit_max_wait < 0:
            errors.append("RATE_LIMIT_MAX_WAIT_SECONDS must be zero or greater.")
        if self.max_retries < 0:
            errors.append("GROQ_MAX_RETRIES must be zero or greater.")
        if self.request_timeout is not None and self.request_timeout < 1:
            errors.append("REQUEST_TIMEOUT must be a positive integer when set.")
        if self.workflow_timeout is not None and self.workflow_timeout < 1:
            errors.append("WORKFLOW_TIMEOUT must be a positive integer when set.")
        if self.reasoning_effort not in {"low", "medium", "high"}:
            errors.append("REASONING_EFFORT must be low, medium or high.")
        if self.log_level.strip().upper() not in LOG_LEVELS:
            errors.append(f"LOG_LEVEL must be one of {', '.join(sorted(LOG_LEVELS))}.")
        if errors:
            raise ConfigError(" ".join(errors))

    def missing_credentials(self, provider: str) -> str | None:
        """Return an error message if ``provider`` lacks required settings."""
        if provider == "groq" and not self.groq_api_key:
            return "GROQ_API_KEY is required."
        if provider == "gemini" and not self.gemini_api_key:
            return "GEMINI_API_KEY is required when using the gemini provider."
        if provider == "openrouter" and not self.openrouter_api_key:
            return "OPENROUTER_API_KEY is required when using the openrouter provider."
        if provider == "openai_compatible" and not (
            self.openai_compatible_base_url and self.openai_compatible_model
        ):
            return "OPENAI_COMPATIBLE_BASE_URL and OPENAI_COMPATIBLE_MODEL are required."
        if provider == "ollama" and not self.ollama_base_url:
            return "OLLAMA_BASE_URL is required when using the ollama provider."
        return None

    def model_for(self, provider: str) -> str:
        """The configured model of ``provider``."""
        return {
            "groq": self.groq_model,
            "gemini": self.gemini_model,
            "openrouter": self.openrouter_model,
            "openai_compatible": self.openai_compatible_model,
            "ollama": self.ollama_model,
        }[provider]

    @property
    def configured_search_providers(self) -> tuple[str, ...]:
        """The search providers that have an API key, in the order they are tried."""
        keys = {"serper": self.serper_api_key, "tavily": self.tavily_api_key}
        return tuple(name for name in self.search_providers if keys.get(name))

    @property
    def normalized_log_level(self) -> str:
        return self.log_level.strip().upper()

    def with_overrides(self, **overrides: Any) -> AppConfig:
        """Return a copy of this config with the given fields replaced.

        ``None`` values are ignored so callers can pass optional CLI overrides
        without having to branch on which flags were provided.
        """
        cleaned: dict[str, Any] = {k: v for k, v in overrides.items() if v is not None}
        return replace(self, **cleaned) if cleaned else self

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> AppConfig:
        """Build configuration from environment variables (and optional ``.env``)."""
        if load_dotenv_file:
            load_environment()

        env = os.getenv
        return cls(
            groq_api_key=env("GROQ_API_KEY", "").strip(),
            serper_api_key=env("SERPER_API_KEY", "").strip(),
            groq_model=(env("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL),
            temperature=_parse_float(
                env("GROQ_TEMPERATURE"), DEFAULT_TEMPERATURE, "GROQ_TEMPERATURE"
            ),
            synthesis_max_tokens=parse_int(
                env("SYNTHESIS_MAX_TOKENS"), DEFAULT_SYNTHESIS_MAX_TOKENS, "SYNTHESIS_MAX_TOKENS"
            ),
            max_retries=parse_int(env("GROQ_MAX_RETRIES"), DEFAULT_MAX_RETRIES, "GROQ_MAX_RETRIES"),
            rate_limit_max_wait=parse_int(
                env("RATE_LIMIT_MAX_WAIT_SECONDS"),
                DEFAULT_RATE_LIMIT_MAX_WAIT,
                "RATE_LIMIT_MAX_WAIT_SECONDS",
            ),
            request_timeout=_parse_optional_int(env("REQUEST_TIMEOUT"), "REQUEST_TIMEOUT"),
            workflow_timeout=_parse_optional_int(env("WORKFLOW_TIMEOUT"), "WORKFLOW_TIMEOUT"),
            log_level=(env("LOG_LEVEL", "").strip() or DEFAULT_LOG_LEVEL),
            reasoning_effort=(
                env("REASONING_EFFORT", "").strip().lower() or DEFAULT_REASONING_EFFORT
            ),
            llm_provider=(env("LLM_PROVIDER", "").strip().lower() or "groq"),
            fallback_providers=_parse_fallbacks(env("LLM_FALLBACK_PROVIDERS")),
            gemini_api_key=env("GEMINI_API_KEY", "").strip(),
            gemini_model=(env("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL),
            openrouter_api_key=env("OPENROUTER_API_KEY", "").strip(),
            openrouter_model=(env("OPENROUTER_MODEL", "").strip() or DEFAULT_OPENROUTER_MODEL),
            openai_compatible_base_url=env("OPENAI_COMPATIBLE_BASE_URL", "").strip(),
            openai_compatible_api_key=env("OPENAI_COMPATIBLE_API_KEY", "").strip(),
            openai_compatible_model=env("OPENAI_COMPATIBLE_MODEL", "").strip(),
            ollama_base_url=(env("OLLAMA_BASE_URL", "").strip() or DEFAULT_OLLAMA_BASE_URL),
            ollama_model=(env("OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL),
            tavily_api_key=env("TAVILY_API_KEY", "").strip(),
            search_providers=(
                parse_csv(env("SEARCH_PROVIDERS", "").lower()) or SUPPORTED_SEARCH_PROVIDERS
            ),
            openalex_api_key=env("OPENALEX_API_KEY", "").strip(),
            ncbi_api_key=env("NCBI_API_KEY", "").strip(),
        )


def load_environment() -> None:
    """Load a local ``.env`` file into the process environment (if present).

    Existing environment variables always win over values in ``.env``. The file is looked for
    in the working directory and above it, and then next to a source checkout.
    """
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv(usecwd=True), override=False)
    load_dotenv(override=False)


# --------------------------------------------------------------------------- #
# Parsing helpers (pure functions, trivially unit-testable)
# --------------------------------------------------------------------------- #
def _parse_float(value: str | None, default: float, name: str) -> float:
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid number.") from exc


def parse_int(value: str | None, default: int, name: str) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid integer.") from exc


def _parse_optional_int(value: str | None, name: str) -> int | None:
    return parse_int(value, 0, name) if value and value.strip() else None


def parse_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def parse_csv(value: str | None) -> tuple[str, ...]:
    return tuple(item.strip() for item in (value or "").split(",") if item.strip())


def _parse_fallbacks(value: str | None) -> tuple[str, ...]:
    """Parse ``provider[:model]`` entries; model names are case-sensitive."""
    entries = (entry.partition(":") for entry in parse_csv(value))
    return tuple(f"{provider.lower()}{colon}{model}" for provider, colon, model in entries)


# --------------------------------------------------------------------------- #
# Cached default configuration
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    """Return the process-wide default configuration built from the environment."""
    return AppConfig.from_env()
