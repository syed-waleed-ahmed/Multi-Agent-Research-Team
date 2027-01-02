"""FastAPI application factory.

``create_app()`` wires settings, the database, the job runner, middleware,
error handling, API routes, and (when built) the React frontend into one ASGI
app. A single process therefore serves both the website and its API, which is
the simplest deployment that fits a free hosting tier.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..config import AppConfig, load_environment
from ..exceptions import ConfigError
from ..logging_config import configure_logging, get_logger
from ..workflow import plan_topic
from .db import Database
from .health import ProviderHealth
from .insight_routes import router as insight_router
from .jobs import JobManager, Runner
from .live import LiveEvents
from .middleware import SecurityMiddleware, error_response
from .ratelimit import ConcurrencyLimiter, SlidingWindowLimiter
from .routes import health_router, read_news, router
from .settings import WebSettings
from .state import ApiError, Planner, WebState
from .team_routes import router as team_router
from .workspace_routes import router as workspace_router

log = get_logger("web")

_DESCRIPTION = """
Public API of the **Multi-Agent Research Team** platform.

Submit a topic, follow a team of AI agents in real time over Server-Sent Events, and get a
Markdown report together with its evidence: each statement with the quoted words on the page.

All limits are enforced per client IP and globally to protect shared free-tier
quotas; see `GET /api/v1/meta` for the active values.
"""


def _load_engine_config() -> tuple[AppConfig | None, str | None]:
    try:
        return AppConfig.from_env(load_dotenv_file=False), None
    except ConfigError as exc:
        log.error("Research engine is not configured: %s", exc)
        return None, str(exc)


def create_app(
    settings: WebSettings | None = None,
    *,
    config: AppConfig | None = None,
    runner: Runner | None = None,
    planner: Planner = plan_topic,
    config_factory: Callable[[], AppConfig] | None = None,
) -> FastAPI:
    """Build the ASGI application.

    Parameters are injectable for tests and embedding; by default everything is
    read from the environment (and a local ``.env`` file, if present).
    """
    load_environment()
    settings = settings or WebSettings.from_env()
    config_error: str | None = None
    if config is None:
        config, config_error = _load_engine_config()
    level = config.normalized_log_level if config is not None else "INFO"
    configure_logging(level, style=settings.log_format)

    db = Database(settings.database_url, ephemeral_disk=settings.ephemeral_disk)
    resolved_config = config

    def _config() -> AppConfig:
        if resolved_config is None:
            raise ConfigError(config_error or "The research engine is not configured.")
        return resolved_config

    jobs = JobManager(
        db,
        settings,
        config_factory or _config,
        **({"runner": runner} if runner is not None else {}),
    )
    state = WebState(
        settings=settings,
        db=db,
        jobs=jobs,
        streams=ConcurrencyLimiter(
            settings.max_event_streams_per_ip, total=settings.max_event_streams
        ),
        live=LiveEvents(partial(read_news, db)),
        provider_health=ProviderHealth(),
        planner=planner,
        config=config,
        config_error=config_error,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.migrate()
        jobs.start()
        log.info(
            "Web app ready (v%s, db=%s/%s, workers=%d)",
            __version__,
            db.dialect,
            db.persistence,
            settings.max_concurrent_jobs,
        )
        try:
            yield
        finally:
            log.info("Shutting down: stopping job runner")
            jobs.shutdown(drain_seconds=settings.shutdown_drain_seconds)
            db.dispose()

    docs = settings.enable_api_docs
    app = FastAPI(
        title="Multi-Agent Research Team API",
        version=__version__,
        description=_DESCRIPTION,
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url="/api/redoc" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.state.web = state

    # --- middleware (last added = outermost) ---------------------------------
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=[
                "Content-Type",
                "Idempotency-Key",
                "X-Owner-Token",
                "X-Workspace-Key",
                "Last-Event-ID",
            ],
            expose_headers=["X-Request-ID", "Retry-After", "Location"],
            max_age=600,
        )
    app.add_middleware(
        SecurityMiddleware,
        max_body_bytes=settings.max_request_bytes,
        limiter=SlidingWindowLimiter(settings.api_requests_per_ip_per_minute, 60.0),
        trusted_proxy_hops=settings.trusted_proxy_hops,
        client_ip_headers=settings.client_ip_headers,
        ip_salt=settings.ip_hash_salt,
        log_requests=settings.access_log,
    )

    # --- error handling: stable envelopes, never leak internals --------------
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message, exc.retry_after)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", ())[1:]) or "request"
        return error_response(
            422, "invalid_request", f"Invalid {field}: {first.get('msg', 'invalid')}"
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}
        code = codes.get(exc.status_code, "http_error")
        return error_response(exc.status_code, code, str(exc.detail))

    app.include_router(health_router)
    app.include_router(router)
    app.include_router(team_router)
    app.include_router(workspace_router)
    app.include_router(insight_router)
    _mount_frontend(app, settings.static_dir)
    return app


def _mount_frontend(app: FastAPI, static_dir: Path | None) -> None:
    """Serve the built single-page app, with history-API fallback to index.html."""

    if static_dir is None:

        @app.get("/", include_in_schema=False)
        def _no_frontend() -> JSONResponse:
            return JSONResponse(
                {
                    "name": "Multi-Agent Research Team API",
                    "version": __version__,
                    "docs": "/api/docs",
                    "note": "Frontend not built. Run `npm run build` in ./frontend.",
                }
            )

        return

    root = static_dir.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def _spa(path: str) -> Response:
        if path.startswith("api/") or path == "api":
            return error_response(404, "not_found", "Not found.")
        try:
            candidate = (root / path).resolve()
            # Path traversal guard: only files inside the build directory are served.
            found = bool(path) and candidate.is_relative_to(root) and candidate.is_file()
        except (OSError, ValueError):  # a name that no file can have, such as a very long one
            found = False
        if found:
            headers: dict[str, Any] = {}
            if candidate.parent.name == "assets":
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
