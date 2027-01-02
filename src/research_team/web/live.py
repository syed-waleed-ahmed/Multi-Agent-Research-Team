"""The events of the runs that somebody follows live, read once for all who follow.

Each open page holds a stream, but only a few runs are at work at a time. So the database is
asked twice a second at most for each of those runs, however many people watch. It is asked at all,
instead of the worker telling the streams, because that also works for a run that another
instance has taken over.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import NamedTuple

from fastapi.concurrency import run_in_threadpool

#: How often a stream looks for something new.
POLL_SECONDS = 1.0
# How long what one stream has read is good for the others. They look at different moments,
# so with a whole second an event could be two seconds old when it arrives.
_SHARED_SECONDS = 0.5
# Events of a run that stay in memory. A follower who is further behind reads the database.
_KEPT = 200


class News(NamedTuple):
    """What a follower has not seen yet: events as (id, JSON), and the status of the run."""

    events: list[tuple[int, str]]
    status: str


#: The events of a run after an id, and its status.
Fetch = Callable[[str, int], News]


@dataclass
class _Followed:
    #: ``events`` holds all events after this id.
    since: int
    followers: int = 0
    events: list[tuple[int, str]] = field(default_factory=list)
    status: str = ""
    read_at: float = float("-inf")
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class LiveEvents:
    """Shares the reading of events among the followers of a run."""

    def __init__(self, fetch: Fetch, *, seconds: float = _SHARED_SECONDS) -> None:
        self._fetch = fetch
        self._seconds = seconds
        self._runs: dict[str, _Followed] = {}

    @contextmanager
    def follow(self, job_id: str, after: int) -> Iterator[None]:
        """Keeps the events of a run in memory while the block runs."""
        run = self._runs.setdefault(job_id, _Followed(since=after))
        run.followers += 1
        try:
            yield
        finally:
            run.followers -= 1
            if not run.followers:
                self._runs.pop(job_id, None)

    async def news(self, job_id: str, after: int) -> News:
        """The events after ``after``, at most ``seconds`` old. Call it inside ``follow``."""
        run = self._runs[job_id]
        async with run.lock:  # the first to come reads, the others wait for what it finds
            if time.monotonic() - run.read_at >= self._seconds:
                last = run.events[-1][0] if run.events else run.since
                found = await run_in_threadpool(self._fetch, job_id, last)
                run.events += found.events
                run.status = found.status
                run.read_at = time.monotonic()
                if len(run.events) > _KEPT:
                    run.since = run.events[-_KEPT - 1][0]
                    del run.events[:-_KEPT]
            if after >= run.since:
                return News([event for event in run.events if event[0] > after], run.status)
        return await run_in_threadpool(self._fetch, job_id, after)
