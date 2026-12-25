"""Tests for the start of the web server: the options given to Uvicorn."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from uvicorn.logging import AccessFormatter

from research_team.exceptions import ConfigError
from research_team.web import server

VARIABLES = (
    "HOST",
    "PORT",
    "FORWARDED_ALLOW_IPS",
    "GRACEFUL_SHUTDOWN_SECONDS",
    "LOG_LEVEL",
    "ACCESS_LOG",
)


@pytest.fixture
def uvicorn_options(monkeypatch, clean_env) -> dict[str, Any]:
    """The options of the last ``uvicorn.run`` call, which does not start a server."""
    options: dict[str, Any] = {}
    monkeypatch.setattr("uvicorn.run", lambda _app, **kwargs: options.update(kwargs))
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return options


def test_defaults(uvicorn_options):
    server.main()
    assert (uvicorn_options["host"], uvicorn_options["port"]) == ("0.0.0.0", 8000)
    assert uvicorn_options["forwarded_allow_ips"] == "127.0.0.1"
    assert uvicorn_options["timeout_graceful_shutdown"] == 5
    assert uvicorn_options["log_level"] == "info"
    assert uvicorn_options["access_log"] is True


def test_the_env_file_can_set_the_address(monkeypatch, uvicorn_options):
    def load_dotenv(**_: Any) -> None:
        monkeypatch.setenv("HOST", "127.0.0.1")
        monkeypatch.setenv("PORT", "9000")

    monkeypatch.setattr("dotenv.load_dotenv", load_dotenv)
    server.main()
    assert (uvicorn_options["host"], uvicorn_options["port"]) == ("127.0.0.1", 9000)


def test_an_empty_variable_counts_as_not_set(monkeypatch, uvicorn_options):
    for name in VARIABLES:
        monkeypatch.setenv(name, "")
    server.main()
    assert (uvicorn_options["host"], uvicorn_options["port"]) == ("0.0.0.0", 8000)
    assert uvicorn_options["forwarded_allow_ips"] == "127.0.0.1"
    assert uvicorn_options["timeout_graceful_shutdown"] == 5
    assert uvicorn_options["log_level"] == "info"
    assert uvicorn_options["access_log"] is True


@pytest.mark.parametrize(("value", "expected"), [("on", True), ("TRUE", True), ("false", False)])
def test_the_access_log_can_be_switched(monkeypatch, uvicorn_options, value, expected):
    monkeypatch.setenv("ACCESS_LOG", value)
    server.main()
    assert uvicorn_options["access_log"] is expected


def test_the_access_log_does_not_name_the_client(uvicorn_options):
    server.main()
    access_format = uvicorn_options["log_config"]["formatters"]["access"]["fmt"]
    formatter = AccessFormatter(access_format, use_colors=False)
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("203.0.113.9:0", "GET", "/api/health", "1.1", 200),
        exc_info=None,
    )
    line = formatter.format(record)
    assert '"GET /api/health HTTP/1.1" 200 OK' in line
    assert "203.0.113.9" not in line


def test_an_invalid_port_is_named_in_the_error(monkeypatch, uvicorn_options):
    monkeypatch.setenv("PORT", "http")
    with pytest.raises(ConfigError, match="PORT must be a valid integer"):
        server.main()
