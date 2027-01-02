"""The live stream of a run: everybody gets every event once, and the database is asked little."""

from __future__ import annotations

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from research_team.web.live import _KEPT, LiveEvents, News
from research_team.web.ratelimit import ConcurrencyLimiter
from tests.load.__main__ import main as load_test
from tests.test_workspaces import RESEARCH, new_key, start
from tests.web_helpers import FakeRunner, make_app, wait_for_status


class Run:
    """The events of a run as a database would give them."""

    def __init__(self, events: int = 0) -> None:
        self.ids = list(range(1, events + 1))
        self.status = "running"
        self.reads: list[int] = []

    def fetch(self, _: str, after: int) -> News:
        self.reads.append(after)
        return News([(i, f"event {i}") for i in self.ids if i > after], self.status)


def ids(news: News) -> list[int]:
    return [number for number, _ in news.events]


def test_many_followers_cost_one_read():
    run = Run(3)
    live = LiveEvents(run.fetch, seconds=60)

    async def follow() -> list[int]:
        with live.follow("a", 0):
            await asyncio.sleep(0)  # all are there before the first one reads
            return ids(await live.news("a", 0))

    async def everybody() -> list[list[int]]:
        return await asyncio.gather(*(follow() for _ in range(50)))

    assert asyncio.run(everybody()) == [[1, 2, 3]] * 50
    assert run.reads == [0]
    assert live._runs == {}


def test_a_follower_gets_what_is_new_to_them():
    run = Run(3)
    live = LiveEvents(run.fetch, seconds=0)

    async def scenario() -> None:
        with live.follow("a", 2):
            assert ids(await live.news("a", 2)) == [3]
            with live.follow("a", 0):  # came later and has seen nothing yet
                assert ids(await live.news("a", 0)) == [1, 2, 3]
            run.ids.append(4)
            assert ids(await live.news("a", 3)) == [4]
            assert ids(await live.news("a", 4)) == []

    asyncio.run(scenario())


def test_only_the_last_events_stay_in_memory_and_none_is_lost():
    run = Run()
    live = LiveEvents(run.fetch, seconds=0)

    async def scenario() -> None:
        with live.follow("a", 0):
            for _ in range(3):
                run.ids += range(len(run.ids) + 1, len(run.ids) + _KEPT)
                await live.news("a", len(run.ids))
            assert len(live._runs["a"].events) == _KEPT
            assert ids(await live.news("a", 0)) == run.ids
            assert ids(await live.news("a", run.ids[-10])) == run.ids[-9:]

    asyncio.run(scenario())


def test_a_follower_that_leaves_while_reading_stops_nobody():
    entered, go_on = threading.Event(), threading.Event()
    run = Run(1)

    def slow(job_id: str, after: int) -> News:
        entered.set()
        go_on.wait(timeout=5)
        return run.fetch(job_id, after)

    live = LiveEvents(slow, seconds=60)

    async def follow() -> list[int]:
        with live.follow("a", 0):
            return ids(await live.news("a", 0))

    async def scenario() -> None:
        first, second = asyncio.create_task(follow()), asyncio.create_task(follow())
        while not entered.is_set():
            await asyncio.sleep(0.001)
        first.cancel()
        await asyncio.sleep(0)
        go_on.set()
        assert await second == [1]
        with pytest.raises(asyncio.CancelledError):
            await first

    asyncio.run(scenario())


def test_all_visitors_together_have_a_limit():
    limiter = ConcurrencyLimiter(2, total=3)

    assert [limiter.acquire(name) for name in "aaabb"] == [True, True, False, True, False]
    limiter.release("a")
    assert limiter.acquire("b")


def test_two_streams_of_a_run_show_the_same():
    gate = threading.Event()
    with TestClient(make_app(FakeRunner(gate=gate))) as client:
        run = start(client, "followed by two", new_key())["id"]
        wait_for_status(client, run, {"running"})
        texts: list[str] = []
        readers = [
            threading.Thread(
                target=lambda: texts.append(client.get(f"{RESEARCH}/{run}/events").text)
            )
            for _ in range(2)
        ]
        for reader in readers:
            reader.start()
        gate.set()
        for reader in readers:
            reader.join(timeout=20)

    assert len(texts) == 2
    assert texts[0] == texts[1]
    assert texts[0].count("id: ") == len(
        {line for line in texts[0].splitlines() if line.startswith("id: ")}
    )
    assert 'event: end\ndata: {"status": "succeeded"}' in texts[0]


def test_the_load_test_works(capsys):
    """Small, so that it is known to run when somebody needs it; the numbers mean nothing here."""
    (result,) = load_test(["--followers", "3", "--readers", "1", "--seconds", "2"])

    assert not result["problems"]
    assert result["events"] > 0
    assert "3 followers, 1 readers" in capsys.readouterr().out
