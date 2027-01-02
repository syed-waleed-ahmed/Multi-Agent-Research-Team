"""Every request that leaves the program: one log line, and whether it was answered.

The server reports from here how the providers are doing, without asking them anything:
a test search or a test prompt would spend the free quota that the next run needs.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import monotonic, perf_counter
from typing import Any

from .logging_config import get_logger, log_event

log = get_logger("calls")

ANSWERED = "ok"
# How many requests to a service are remembered.
_REMEMBERED = 20
# A service is called failing after this many requests in a row without an answer, and only
# for this long: nobody knows whether it has recovered until the next run asks it.
_FAILURES = 3
_FAILING_SECONDS = 900.0


@dataclass(frozen=True)
class ServiceState:
    """How the last requests to one service went."""

    kind: str
    name: str
    requests: int
    failed: int
    last_outcome: str
    seconds_ago: float
    failing: bool


class CallHistory:
    """The last requests to each service, kept in memory."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._calls: dict[tuple[str, str], deque[tuple[float, str]]] = {}

    def add(self, kind: str, name: str, outcome: str) -> None:
        with self._lock:
            calls = self._calls.setdefault((kind, name), deque(maxlen=_REMEMBERED))
            calls.append((self._clock(), outcome))

    def states(self) -> list[ServiceState]:
        with self._lock:
            known = [(key, list(calls)) for key, calls in sorted(self._calls.items())]
        states = []
        for (kind, name), calls in known:
            when, outcome = calls[-1]
            ago = self._clock() - when
            failures = [answer != ANSWERED for _, answer in calls]
            in_a_row = len(calls) >= _FAILURES and all(failures[-_FAILURES:])
            failing = in_a_row and ago < _FAILING_SECONDS
            states.append(
                ServiceState(kind, name, len(calls), sum(failures), outcome, ago, failing)
            )
        return states


HISTORY = CallHistory()


@dataclass
class Call:
    """A request on its way; whoever sends it adds what is worth knowing about the answer."""

    outcome: str = ANSWERED
    details: dict[str, Any] = field(default_factory=dict)


@contextmanager
def outgoing(kind: str, name: str, *, service: bool = True, **details: Any) -> Iterator[Call]:
    """Times a request and logs it, with the name of the error if it raises one.

    ``service=False`` is for a website: that one page cannot be read says nothing about us.
    """
    call = Call(details=details)
    started = perf_counter()
    try:
        yield call
    except BaseException as exc:
        call.outcome = type(exc).__name__
        raise
    finally:
        seconds = round(perf_counter() - started, 3)
        if service:
            HISTORY.add(kind, name, call.outcome)
        log_event(
            log,
            logging.INFO,
            f"{kind} request",
            to=name,
            outcome=call.outcome,
            seconds=seconds,
            **call.details,
        )
