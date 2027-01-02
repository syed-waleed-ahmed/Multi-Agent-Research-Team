"""What the route modules share: errors, process-wide objects and who is asking.

A **workspace** belongs to whoever holds its key, a 256-bit random value that the browser
creates and sends as ``X-Workspace-Key``. The server stores only its SHA-256 hash. A
workspace comes into being when something is first saved under its key.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from ..config import AppConfig
from ..roles import Plan
from . import workspaces as store
from .db import Database
from .health import ProviderHealth
from .jobs import JobManager
from .live import LiveEvents
from .models import ResearchJob, Workspace
from .ratelimit import ConcurrencyLimiter, client_ip, hash_client
from .repository import utcnow
from .settings import WebSettings

#: 32 random bytes as base64url without padding.
_WORKSPACE_KEY = re.compile(r"^[A-Za-z0-9_-]{43}$")


#: Signature of the function that makes a plan without a run (injectable for tests).
Planner = Callable[..., Plan]


class ApiError(Exception):
    """An error rendered as ``{"error": {...}}`` with a stable code."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


@dataclass
class WebState:
    """Process-wide objects shared by request handlers."""

    settings: WebSettings
    db: Database
    jobs: JobManager
    streams: ConcurrencyLimiter
    live: LiveEvents
    provider_health: ProviderHealth
    planner: Planner
    config: AppConfig | None
    config_error: str | None

    def require_config(self) -> AppConfig:
        if self.config is None:
            raise ApiError(
                503,
                "not_configured",
                "The research engine is not configured on this server yet.",
            )
        return self.config


def get_state(request: Request) -> WebState:
    state: WebState = request.app.state.web
    return state


def client_hash(request: Request, state: WebState) -> str:
    ip = client_ip(
        request.client.host if request.client else None,
        request.headers.get,
        trusted_hops=state.settings.trusted_proxy_hops,
        ip_headers=state.settings.client_ip_headers,
    )
    return hash_client(ip, state.settings.ip_hash_salt)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class WorkspaceAccess:
    """The workspace whose key came with a request; ``key_hash`` is empty without one."""

    key_hash: str
    client: str

    @property
    def given(self) -> bool:
        return bool(self.key_hash)

    def find(self, session: Session) -> Workspace | None:
        """The workspace, or ``None`` if nothing was saved under this key yet."""
        return store.find_workspace(session, self.key_hash) if self.key_hash else None

    def open(self, session: Session, settings: WebSettings) -> Workspace:
        """The workspace, created if this is the first thing it stores."""
        found = self.find(session)
        if found is not None:
            return found
        since = utcnow() - timedelta(days=1)
        if store.count_new_workspaces(session, self.client, since) >= settings.workspaces_per_ip:
            raise ApiError(
                429,
                "too_many_workspaces",
                "Too many new workspaces from your network today. Please use an existing one.",
                retry_after=86400,
            )
        return store.create_workspace(session, self.key_hash, self.client)

    def may_manage(self, session: Session, job: ResearchJob, owner_token: str | None) -> bool:
        """Whether the caller started this run: by its own token or by its workspace."""
        if owner_token and hmac.compare_digest(sha256(owner_token), job.owner_token_hash):
            return True
        workspace = self.find(session) if job.workspace_id else None
        return workspace is not None and workspace.id == job.workspace_id


def optional_workspace(
    request: Request,
    key: Annotated[
        str | None,
        Header(alias="X-Workspace-Key", description="Key of the caller's workspace."),
    ] = None,
) -> WorkspaceAccess:
    if key is not None and not _WORKSPACE_KEY.match(key):
        raise ApiError(401, "invalid_workspace_key", "This is not a valid workspace key.")
    return WorkspaceAccess(sha256(key) if key else "", client_hash(request, get_state(request)))


def required_workspace(
    access: Annotated[WorkspaceAccess, Depends(optional_workspace)],
) -> WorkspaceAccess:
    if not access.given:
        raise ApiError(401, "workspace_required", "This needs the key of a workspace.")
    return access


OptionalWorkspace = Annotated[WorkspaceAccess, Depends(optional_workspace)]
RequiredWorkspace = Annotated[WorkspaceAccess, Depends(required_workspace)]
