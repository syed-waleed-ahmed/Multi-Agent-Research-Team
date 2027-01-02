"""Web-server settings: persistence, abuse limits, CORS, and static hosting.

Every limit that protects the shared free-tier quotas is configurable through
environment variables, with conservative defaults suitable for a single small
free instance. Settings are immutable and validated at startup so a bad value
fails fast instead of surfacing as a confusing runtime error.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ..config import parse_bool, parse_csv, parse_int
from ..exceptions import ConfigError

_PACKAGE_DIR = Path(__file__).resolve().parent
_HEADER_NAME = re.compile(r"^[a-z0-9-]{1,64}$")


def _find_static_dir() -> Path | None:
    """The built frontend: ``FRONTEND_DIST``, else ``frontend/dist`` of a source checkout."""
    configured = os.getenv("FRONTEND_DIST", "").strip()
    candidates = [
        _PACKAGE_DIR.parents[2] / "frontend" / "dist",
        Path.cwd() / "frontend" / "dist",
    ]
    if configured:
        candidates.insert(0, Path(configured))
    return next((path for path in candidates if (path / "index.html").is_file()), None)


def _parse_prices(value: str | None) -> dict[str, tuple[float, float]]:
    """``openai/gpt-oss-120b=0.15/0.60``: dollars per million input and output tokens."""
    prices: dict[str, tuple[float, float]] = {}
    for entry in parse_csv(value):
        model, _, both = entry.rpartition("=")
        try:
            paid_in, paid_out = (float(part) for part in both.split("/"))
        except ValueError:
            paid_in = paid_out = -1.0
        if not model.strip() or not 0 <= paid_in < float("inf") or not 0 <= paid_out < float("inf"):
            raise ConfigError(
                "MODEL_PRICES must be a comma-separated list like "
                "openai/gpt-oss-120b=0.15/0.60 (US dollars per million input/output tokens)."
            )
        prices[model.strip()] = (paid_in, paid_out)
    return prices


@dataclass(frozen=True)
class WebSettings:
    """Immutable configuration for the HTTP API and job runner."""

    database_url: str = "sqlite:///./data/research.db"
    #: The disk is gone after a restart, as in a container without a volume.
    ephemeral_disk: bool = False
    #: Browser origins allowed to call the API cross-origin. Empty = same-origin only.
    cors_origins: tuple[str, ...] = ()
    #: Number of reverse proxies in front of the app whose X-Forwarded-For can be trusted.
    trusted_proxy_hops: int = 0
    #: Headers (lower-case) that a trusted edge proxy overwrites with the client IP,
    #: e.g. ("cf-connecting-ip",) behind Cloudflare (as on Render).
    client_ip_headers: tuple[str, ...] = ()

    # --- job execution -----------------------------------------------------
    max_concurrent_jobs: int = 1
    max_queued_jobs: int = 5
    job_timeout_seconds: int = 600
    result_cache_ttl_hours: int = 24
    job_retention_days: int = 7
    #: Runs that belong to a workspace are kept longer, and pinned ones until it is deleted.
    workspace_retention_days: int = 90
    #: A workspace that nobody opens for this long is deleted with everything in it.
    workspace_idle_days: int = 180
    max_pinned_runs: int = 20
    max_projects: int = 50
    #: The memory of a workspace offers findings whose page was read within this time.
    memory_days: int = 30
    #: On shutdown, let running jobs finish for up to this many seconds before
    #: stopping them (keep below the host's SIGTERM-to-SIGKILL window).
    shutdown_drain_seconds: int = 25

    # --- logs --------------------------------------------------------------
    #: ``text`` for reading, ``json`` for a log service.
    log_format: str = "text"
    access_log: bool = True

    # --- request validation --------------------------------------------------
    max_topic_chars: int = 300
    max_instructions_chars: int = 1000
    max_request_bytes: int = 16_384
    max_report_chars: int = 60_000

    # --- abuse protection ----------------------------------------------------
    jobs_per_ip_per_hour: int = 5
    jobs_per_ip_per_day: int = 10
    global_jobs_per_day: int = 100
    api_requests_per_ip_per_minute: int = 300
    max_event_streams_per_ip: int = 4
    #: In all; each one costs memory. Without a stream the website asks for the status.
    max_event_streams: int = 200
    #: New workspaces that one visitor can create in a day.
    workspaces_per_ip: int = 20
    #: Plans that can be looked at without starting a run; each is one small model request.
    plans_per_ip_per_hour: int = 10
    plans_per_day: int = 30
    #: Secret used to pseudonymise client IPs before they are stored.
    ip_hash_salt: str = field(default_factory=lambda: secrets.token_hex(16), repr=False)

    # --- presentation --------------------------------------------------------
    allowed_models: tuple[str, ...] = ()
    #: US dollars per million input and output tokens, by model; for estimated costs.
    model_prices: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    enable_api_docs: bool = True
    static_dir: Path | None = None
    repository_url: str = "https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team"

    def __post_init__(self) -> None:
        errors: list[str] = []
        positive = {
            "MAX_CONCURRENT_JOBS": self.max_concurrent_jobs,
            "JOB_TIMEOUT_SECONDS": self.job_timeout_seconds,
            "MAX_TOPIC_CHARS": self.max_topic_chars,
            "MAX_INSTRUCTIONS_CHARS": self.max_instructions_chars,
            "MAX_REQUEST_BYTES": self.max_request_bytes,
            "MAX_REPORT_CHARS": self.max_report_chars,
            "JOBS_PER_IP_PER_HOUR": self.jobs_per_ip_per_hour,
            "JOBS_PER_IP_PER_DAY": self.jobs_per_ip_per_day,
            "GLOBAL_JOBS_PER_DAY": self.global_jobs_per_day,
            "API_REQUESTS_PER_IP_PER_MINUTE": self.api_requests_per_ip_per_minute,
            "MAX_EVENT_STREAMS_PER_IP": self.max_event_streams_per_ip,
            "MAX_EVENT_STREAMS": self.max_event_streams,
            "JOB_RETENTION_DAYS": self.job_retention_days,
            "WORKSPACE_RETENTION_DAYS": self.workspace_retention_days,
            "WORKSPACE_IDLE_DAYS": self.workspace_idle_days,
            "MAX_PROJECTS": self.max_projects,
            "MEMORY_DAYS": self.memory_days,
            "WORKSPACES_PER_IP": self.workspaces_per_ip,
            "PLANS_PER_IP_PER_HOUR": self.plans_per_ip_per_hour,
            "PLANS_PER_DAY": self.plans_per_day,
        }
        errors += [f"{name} must be a positive integer." for name, v in positive.items() if v < 1]
        non_negative = {
            "MAX_QUEUED_JOBS": self.max_queued_jobs,
            "MAX_PINNED_RUNS": self.max_pinned_runs,
            "TRUSTED_PROXY_HOPS": self.trusted_proxy_hops,
            "RESULT_CACHE_TTL_HOURS": self.result_cache_ttl_hours,
            "SHUTDOWN_DRAIN_SECONDS": self.shutdown_drain_seconds,
        }
        errors += [f"{name} must be zero or greater." for name, v in non_negative.items() if v < 0]
        if self.max_concurrent_jobs > 8:
            errors.append("MAX_CONCURRENT_JOBS above 8 is not supported on a single instance.")
        if any(not _HEADER_NAME.match(name) for name in self.client_ip_headers):
            errors.append("CLIENT_IP_HEADERS must be a comma-separated list of header names.")
        if "*" in self.cors_origins:
            errors.append("CORS_ORIGINS must list explicit origins; '*' is not allowed.")
        if self.log_format not in {"text", "json"}:
            errors.append("LOG_FORMAT must be text or json.")
        if not self.database_url.strip():
            errors.append("DATABASE_URL must not be empty.")
        if errors:
            raise ConfigError(" ".join(errors))

    @classmethod
    def from_env(cls) -> WebSettings:
        env = os.getenv

        def integer(name: str) -> int:
            """The value of a variable, or the default of the field it is named after."""
            return parse_int(env(name), getattr(cls, name.lower()), name)

        return cls(
            database_url=env("DATABASE_URL", "").strip() or cls.database_url,
            log_format=env("LOG_FORMAT", "").strip().lower() or cls.log_format,
            access_log=parse_bool(env("ACCESS_LOG"), cls.access_log),
            ephemeral_disk=parse_bool(env("EPHEMERAL_DISK"), cls.ephemeral_disk),
            cors_origins=parse_csv(env("CORS_ORIGINS")),
            trusted_proxy_hops=integer("TRUSTED_PROXY_HOPS"),
            client_ip_headers=tuple(name.lower() for name in parse_csv(env("CLIENT_IP_HEADERS"))),
            max_concurrent_jobs=integer("MAX_CONCURRENT_JOBS"),
            max_queued_jobs=integer("MAX_QUEUED_JOBS"),
            job_timeout_seconds=integer("JOB_TIMEOUT_SECONDS"),
            result_cache_ttl_hours=integer("RESULT_CACHE_TTL_HOURS"),
            job_retention_days=integer("JOB_RETENTION_DAYS"),
            workspace_retention_days=integer("WORKSPACE_RETENTION_DAYS"),
            workspace_idle_days=integer("WORKSPACE_IDLE_DAYS"),
            max_pinned_runs=integer("MAX_PINNED_RUNS"),
            max_projects=integer("MAX_PROJECTS"),
            memory_days=integer("MEMORY_DAYS"),
            shutdown_drain_seconds=integer("SHUTDOWN_DRAIN_SECONDS"),
            max_topic_chars=integer("MAX_TOPIC_CHARS"),
            max_instructions_chars=integer("MAX_INSTRUCTIONS_CHARS"),
            max_request_bytes=integer("MAX_REQUEST_BYTES"),
            max_report_chars=integer("MAX_REPORT_CHARS"),
            jobs_per_ip_per_hour=integer("JOBS_PER_IP_PER_HOUR"),
            jobs_per_ip_per_day=integer("JOBS_PER_IP_PER_DAY"),
            global_jobs_per_day=integer("GLOBAL_JOBS_PER_DAY"),
            api_requests_per_ip_per_minute=integer("API_REQUESTS_PER_IP_PER_MINUTE"),
            max_event_streams_per_ip=integer("MAX_EVENT_STREAMS_PER_IP"),
            max_event_streams=integer("MAX_EVENT_STREAMS"),
            workspaces_per_ip=integer("WORKSPACES_PER_IP"),
            plans_per_ip_per_hour=integer("PLANS_PER_IP_PER_HOUR"),
            plans_per_day=integer("PLANS_PER_DAY"),
            ip_hash_salt=env("IP_HASH_SALT", "").strip() or secrets.token_hex(16),
            allowed_models=parse_csv(env("ALLOWED_MODELS")),
            model_prices=_parse_prices(env("MODEL_PRICES")),
            enable_api_docs=parse_bool(env("ENABLE_API_DOCS"), cls.enable_api_docs),
            static_dir=_find_static_dir(),
        )
