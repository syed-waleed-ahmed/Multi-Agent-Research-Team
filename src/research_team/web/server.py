"""``research-team-web`` — run the web application with Uvicorn.

Reads these variables from the environment or a local ``.env`` file:

* ``HOST`` (default ``0.0.0.0``) and ``PORT`` (default ``8000``; Render and most
  PaaS hosts set it);
* ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``): proxies trusted for
  ``X-Forwarded-Proto``;
* ``LOG_LEVEL`` (default ``info``) and ``LOG_FORMAT`` (``text`` or ``json``), for
  Uvicorn's own lines as for those of the app;
* ``GRACEFUL_SHUTDOWN_SECONDS`` (default ``5``): how long open connections, such
  as live progress streams, may stay open after SIGTERM before the app's own job
  drain runs. Browsers reconnect event streams automatically.
"""

from __future__ import annotations

import os
from typing import Any

from ..config import load_environment, parse_int


def _log_config(style: str) -> dict[str, Any]:
    """Uvicorn's lines in the form of the app's.

    Its access log stays off: it writes the client's address and the whole path, which holds
    the secret link of a run. The app logs its requests itself (``ACCESS_LOG``).
    """
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {"()": "research_team.logging_config.formatter_for", "style": style}
        },
        "handlers": {"default": {"class": "logging.StreamHandler", "formatter": "default"}},
        "loggers": {"uvicorn": {"handlers": ["default"], "level": "INFO", "propagate": False}},
    }


def main() -> None:
    import uvicorn

    load_environment()
    env = os.getenv
    uvicorn.run(
        "research_team.web.app:create_app",
        factory=True,
        host=env("HOST", "").strip() or "0.0.0.0",
        port=parse_int(env("PORT"), 8000, "PORT"),
        proxy_headers=True,
        forwarded_allow_ips=env("FORWARDED_ALLOW_IPS", "").strip() or "127.0.0.1",
        timeout_graceful_shutdown=parse_int(
            env("GRACEFUL_SHUTDOWN_SECONDS"), 5, "GRACEFUL_SHUTDOWN_SECONDS"
        ),
        log_config=_log_config(env("LOG_FORMAT", "").strip().lower()),
        log_level=(env("LOG_LEVEL", "").strip() or "info").lower(),
        access_log=False,
        server_header=False,
    )


if __name__ == "__main__":
    main()
