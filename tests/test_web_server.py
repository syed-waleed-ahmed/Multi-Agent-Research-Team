"""Tests for the start of the web server: the options given to Uvicorn."""

from __future__ import annotations

import logging
import logging.config
from typing import Any

import pytest

from research_team.exceptions import ConfigError
from research_team.web import server

VARIABLES = (
    "HOST",
    "PORT",
    "FORWARDED_ALLOW_IPS",
    "GRACEFUL_SHUTDOWN_SECONDS",
    "LOG_LEVEL",
    "LOG_FORMAT",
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
    assert uvicorn_options["access_log"] is False


def test_the_env_file_can_set_the_address(monkeypatch, uvicorn_options):
    def load_dotenv(*_: Any, **__: Any) -> None:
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
    assert uvicorn_options["access_log"] is False


@pytest.mark.parametrize("style", ["", "text", "JSON"])
def test_uvicorn_writes_its_lines_like_the_app(monkeypatch, uvicorn_options, style, capsys):
    monkeypatch.setenv("LOG_FORMAT", style)
    server.main()
    uvicorn = logging.getLogger("uvicorn")
    monkeypatch.setattr(uvicorn, "handlers", [])
    monkeypatch.setattr(uvicorn, "propagate", True)
    logging.config.dictConfig(uvicorn_options["log_config"])

    logging.getLogger("uvicorn.error").info("Started server process [%d]", 7)

    line = capsys.readouterr().err.strip()
    assert "Started server process [7]" in line
    assert line.startswith("{") is (style == "JSON")


def test_an_invalid_port_is_named_in_the_error(monkeypatch, uvicorn_options):
    monkeypatch.setenv("PORT", "http")
    with pytest.raises(ConfigError, match="PORT must be a valid integer"):
        server.main()
