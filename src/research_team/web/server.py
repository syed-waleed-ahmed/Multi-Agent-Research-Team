"""``research-team-web`` — run the web application with Uvicorn.

Reads these variables from the environment or a local ``.env`` file:

* ``HOST`` (default ``0.0.0.0``) and ``PORT`` (default ``8000``; Render and most
  PaaS hosts set it);
* ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``): proxies trusted for
  ``X-Forwarded-Proto``;
* ``LOG_LEVEL`` (default ``info``) and ``ACCESS_LOG`` (default ``true``: one log
  line per request);
* ``GRACEFUL_SHUTDOWN_SECONDS`` (default ``5``): how long open connections, such
  as live progress streams, may stay open after SIGTERM before the app's own job
  drain runs. Browsers reconnect event streams automatically.
"""

from __future__ import annotations

import copy
import os
from typing import Any

from ..config import load_environment, parse_bool, parse_int


def _log_config() -> dict[str, Any]:
    """Uvicorn's log settings with an access log that leaves out the client's address."""
    from uvicorn.config import LOGGING_CONFIG

    config = copy.deepcopy(LOGGING_CONFIG)
    config["formatters"]["access"]["fmt"] = '%(levelprefix)s "%(request_line)s" %(status_code)s'
    return config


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
        log_config=_log_config(),
        log_level=(env("LOG_LEVEL", "").strip() or "info").lower(),
        access_log=parse_bool(env("ACCESS_LOG"), True),
        server_header=False,
    )


if __name__ == "__main__":
    main()
