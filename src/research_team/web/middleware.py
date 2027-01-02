"""Pure-ASGI middleware: request IDs, security headers, body limits, rate limits.

Written as raw ASGI (not ``BaseHTTPMiddleware``) so that streaming responses
(Server-Sent Events) pass through untouched and without buffering.
"""

from __future__ import annotations

import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from ..logging_config import get_logger, log_event, request_id_var
from .ratelimit import SlidingWindowLimiter, client_ip, hash_client

log = get_logger("web")

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_BODY_TOO_LARGE = "The request body is too large."

_APP_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
# Swagger UI / ReDoc are served from a CDN by FastAPI.
_DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; connect-src 'self'; "
    "object-src 'none'; frame-ancestors 'none'"
)


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers") or []:
        if key == name:
            return bytes(value).decode("latin-1")
    return None


def error_response(
    status: int, code: str, message: str, retry_after: int | None = None
) -> JSONResponse:
    """An error in the envelope that every endpoint shares."""
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id_var.get(),
                "retry_after_seconds": retry_after,
            }
        },
        status_code=status,
        headers=None if retry_after is None else {"Retry-After": str(retry_after)},
    )


class SecurityMiddleware:
    """Adds request IDs and security headers; enforces body size and API rate limits."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_body_bytes: int,
        limiter: SlidingWindowLimiter,
        trusted_proxy_hops: int,
        ip_salt: str,
        client_ip_headers: tuple[str, ...] = (),
        log_requests: bool = True,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.limiter = limiter
        self.trusted_proxy_hops = trusted_proxy_hops
        self.ip_salt = ip_salt
        self.client_ip_headers = client_ip_headers
        self.log_requests = log_requests

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = _header(scope, b"x-request-id")
        request_id = (
            incoming if incoming and _SAFE_REQUEST_ID.match(incoming) else secrets.token_hex(8)
        )
        token = request_id_var.set(request_id)
        path: str = scope.get("path", "")
        is_https = scope.get("scheme") == "https" or _header(scope, b"x-forwarded-proto") == "https"
        received = 0
        status = 0
        started = time.perf_counter()

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise HTTPException(413, _BODY_TOO_LARGE)
            return message

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers") or [])
                headers += _security_headers(path, request_id, is_https)
                message["headers"] = headers
            await send(message)

        try:
            app = self._refusal(scope, path) or self.app
            await app(scope, limited_receive, send_with_headers)
        except Exception:
            # Answered here because the app runs a handler for ``Exception`` outside this
            # middleware, where the request ID and the headers are missing.
            if status:
                raise
            log.exception("Unhandled error")
            response = error_response(500, "internal_error", "An unexpected server error occurred.")
            await response(scope, receive, send_with_headers)
        finally:
            if self.log_requests:
                _log_request(scope, path, status, time.perf_counter() - started)
            request_id_var.reset(token)

    def _refusal(self, scope: Scope, path: str) -> JSONResponse | None:
        """The answer to a request that must not reach the app, if there is one."""
        if "\x00" in path or b"%00" in scope.get("query_string", b""):
            # Neither a file nor a database takes this character; nobody types it.
            return error_response(400, "invalid_request", "The address contains a null character.")
        length = _header(scope, b"content-length")
        if length and length.isdecimal() and int(length) > self.max_body_bytes:
            return error_response(413, "payload_too_large", _BODY_TOO_LARGE)

        if path.startswith("/api/") and not path.startswith("/api/health"):
            ip = client_ip(
                _peer(scope),
                lambda name: _header(scope, name.encode("latin-1")),
                trusted_hops=self.trusted_proxy_hops,
                ip_headers=self.client_ip_headers,
            )
            allowed, retry_after = self.limiter.hit(hash_client(ip, self.ip_salt))
            if not allowed:
                return error_response(
                    429, "too_many_requests", "Too many requests. Please slow down.", retry_after
                )
        return None


def _log_request(scope: Scope, path: str, status: int, seconds: float) -> None:
    """One line for an answered request.

    It names the route and not the address, which holds the id of a run or the words that
    somebody searched for.
    """
    route = getattr(scope.get("route"), "path", "")
    if not path.startswith("/api/"):
        route = "website"
    quiet = route == "website" or path.startswith("/api/health")
    log_event(
        log,
        logging.DEBUG if quiet and status < 400 else logging.INFO,
        "HTTP request",
        method=scope.get("method"),
        route=route or "none",
        status=status,
        seconds=round(seconds, 3),
    )


def _peer(scope: Scope) -> str | None:
    client = scope.get("client")
    return client[0] if client else None


def _security_headers(path: str, request_id: str, is_https: bool) -> list[tuple[bytes, bytes]]:
    csp = _DOCS_CSP if path.startswith(("/api/docs", "/api/redoc")) else _APP_CSP
    headers = [
        (b"x-request-id", request_id.encode()),
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"strict-origin-when-cross-origin"),
        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
        (b"cross-origin-opener-policy", b"same-origin"),
        (b"content-security-policy", csp.encode()),
    ]
    if is_https:
        headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
    return headers
