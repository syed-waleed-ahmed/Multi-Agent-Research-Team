"""The logs of the package: who writes them, in which form, and what they may hold.

Everything is logged through the standard :mod:`logging` module under the name
``research_team``, so a host application can attach handlers of its own. The CLI writes for
a person at a terminal (``rich``), the server writes lines for a log search (``text``) or
for a machine (``json``).

**What a log line must not hold:** a topic, a query, text of a report, a page or a prompt, a
key, or the whole id of a run, because whoever has the id can read the run.
"""

from __future__ import annotations

import contextvars
import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, TypeVar

LOGGER_NAME = "research_team"

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
LOG_STYLES = ("rich", "text", "json")

#: The HTTP request that is being answered.
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
#: The run that is being worked on, as :func:`short_id` gives it.
run_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("run_id", default="-")

_Result = TypeVar("_Result")


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a package logger, optionally namespaced by ``name``."""
    if name:
        return logging.getLogger(f"{LOGGER_NAME}.{name}")
    return logging.getLogger(LOGGER_NAME)


def short_id(run_id: str) -> str:
    """Enough of a run's id to find its lines in the log, and too little to open the run."""
    return run_id[:8]


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    """Log ``message`` with named values, which stay separate in JSON."""
    logger.log(level, message, extra={"fields": fields})


def in_context(function: Callable[..., _Result]) -> Callable[..., _Result]:
    """``function`` for another thread, which then logs the run and the request of this one."""
    context = contextvars.copy_context()
    # A context can be entered once at a time, so every call gets a copy.
    return lambda *args: context.copy().run(function, *args)


def normalize_level(level: str | int) -> int:
    """Coerce a level name or number to a :mod:`logging` level integer."""
    if isinstance(level, int):
        return level
    candidate = str(level).strip().upper()
    if candidate not in LOG_LEVELS:
        return logging.INFO
    return getattr(logging, candidate)


def _ids() -> dict[str, str]:
    ids = {"request_id": request_id_var.get(), "run_id": run_id_var.get()}
    return {name: value for name, value in ids.items() if value != "-"}


class TextFormatter(logging.Formatter):
    """The message, followed by its values as ``name=value``."""

    def __init__(self, fmt: str = "%(message)s", *, ids: bool = False) -> None:
        super().__init__(fmt)
        self._with_ids = ids

    def formatMessage(self, record: logging.LogRecord) -> str:  # noqa: N802 - name of logging
        values = {**getattr(record, "fields", {}), **(_ids() if self._with_ids else {})}
        return " ".join([super().formatMessage(record), *(f"{k}={v}" for k, v in values.items())])


class JsonFormatter(logging.Formatter):
    """One JSON object for each line."""

    def format(self, record: logging.LogRecord) -> str:
        written = datetime.fromtimestamp(record.created, timezone.utc)
        line: dict[str, Any] = {
            "time": written.isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            **_ids(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


def formatter_for(style: str) -> logging.Formatter:
    """The formatter of the styles ``text`` and ``json``."""
    if style == "json":
        return JsonFormatter()
    return TextFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s", ids=True)


def _handler(style: str) -> logging.Handler:
    if style == "rich":
        from rich.console import Console
        from rich.logging import RichHandler

        # Logs go to stderr so stdout stays reserved for the report.
        handler: logging.Handler = RichHandler(
            console=Console(stderr=True), rich_tracebacks=True, show_time=False, show_path=False
        )
        handler.setFormatter(TextFormatter())
    else:
        handler = logging.StreamHandler()  # stderr
        handler.setFormatter(formatter_for(style))
    handler.set_name(f"{LOGGER_NAME}.{style}")
    return handler


def configure_logging(
    level: str | int = "INFO", *, quiet: bool = False, style: str = "rich"
) -> None:
    """Configure the package logger; a second call changes the level and the style.

    ``quiet`` suppresses everything below ``ERROR`` regardless of ``level``. The single
    requests to models, search and pages are shown on a terminal from ``DEBUG`` on: there
    the run already reports its progress.
    """
    logger = get_logger()
    effective = logging.ERROR if quiet else normalize_level(level)
    logger.setLevel(effective)
    hidden = style == "rich" and effective > logging.DEBUG
    get_logger("calls").setLevel(logging.WARNING if hidden else logging.NOTSET)

    own = [h for h in logger.handlers if (h.get_name() or "").startswith(f"{LOGGER_NAME}.")]
    if own or not logger.handlers:
        for handler in own:
            logger.removeHandler(handler)
        logger.addHandler(_handler(style))
        # Prevent double emission if the root logger is also configured.
        logger.propagate = False
    for handler in logger.handlers:
        handler.setLevel(effective)
