"""Many visitors at once: ``python -m tests.load --followers 100 --readers 20``.

Starts the real server on this computer with an engine that asks nobody anything. Followers
keep the live stream of a run open, readers open pages all the time. The result shows what
they had to wait for and what the server needed for it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

RUNS = 4


class Visitors:
    def __init__(self, address: str) -> None:
        self.address = address
        limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
        self.http = httpx.AsyncClient(base_url=address, timeout=30, limits=limits)
        self.waited: dict[str, list[float]] = {}
        self.problems: Counter[str] = Counter()
        self.delays: list[float] = []
        self.open = self.most_open = 0

    async def ask(self, name: str, method: str, path: str, visitor: str, **content) -> dict:
        started = time.perf_counter()
        headers = {"X-Visitor": visitor, **content.pop("headers", {})}
        try:
            answer = await self.http.request(method, path, headers=headers, **content)
        except httpx.HTTPError as exc:
            self.problems[f"{name}: {type(exc).__name__}"] += 1
            return {}
        self.waited.setdefault(name, []).append(time.perf_counter() - started)
        if answer.status_code >= 400:
            self.problems[f"{name}: HTTP {answer.status_code}"] += 1
            return {}
        return answer.json()

    async def start(self, number: int) -> str:
        key = {"X-Workspace-Key": secrets.token_urlsafe(32)}
        body = {"topic": f"Load test topic number {number}"}
        run = await self.ask(
            "start a run", "POST", "/api/v1/research", f"10.1.0.{number}", json=body, headers=key
        )
        return run["id"]

    async def follow(self, run: str, number: int, until: float) -> None:
        """Keep a stream open and note how old each event is when it arrives."""
        visitor = f"10.2.{number // 250}.{number % 250}"
        place = f"/api/v1/research/{run}/events"
        began = datetime.now(timezone.utc)
        try:
            async with self.http.stream("GET", place, headers={"X-Visitor": visitor}) as answer:
                if answer.status_code != 200:
                    self.problems[f"stream: HTTP {answer.status_code}"] += 1
                    return
                self.open += 1
                self.most_open = max(self.open, self.most_open)
                async for line in answer.aiter_lines():
                    if line.startswith("data: {") and "timestamp" in line:
                        written = datetime.fromisoformat(
                            json.loads(line[6:])["timestamp"].replace("Z", "+00:00")  # Python 3.10
                        )
                        if written > began:
                            now = datetime.now(timezone.utc)
                            self.delays.append((now - written).total_seconds())
                    if time.monotonic() > until:
                        break
                self.open -= 1
        except httpx.HTTPError as exc:
            self.problems[f"stream: {type(exc).__name__}"] += 1

    async def read(self, runs: list[str], number: int, until: float) -> None:
        visitor = f"10.3.0.{number}"
        key = {"X-Workspace-Key": secrets.token_urlsafe(32)}
        while time.monotonic() < until:
            run = runs[number % len(runs)]
            await self.ask("open a run", "GET", f"/api/v1/research/{run}", visitor)
            await self.ask("list runs", "GET", "/api/v1/research", visitor, headers=key)
            await self.ask("limits and models", "GET", "/api/v1/meta", visitor)
            await asyncio.sleep(0.5)


async def measure(address: str, followers: int, readers: int, seconds: float) -> dict:
    visitors = Visitors(address)
    runs = [await visitors.start(number) for number in range(RUNS)]
    before = (await visitors.http.get("/usage")).json()
    began, until = time.monotonic(), time.monotonic() + seconds
    await asyncio.gather(
        *(visitors.follow(runs[n % RUNS], n, until) for n in range(followers)),
        *(visitors.read(runs, n, until) for n in range(readers)),
    )
    took = time.monotonic() - began
    after = (await visitors.http.get("/usage")).json()
    await visitors.http.aclose()

    def spread(values: list[float]) -> str:
        if len(values) < 2:
            return "-"
        cuts = statistics.quantiles(values, n=20, method="inclusive")
        return (
            f"{cuts[9] * 1000:6.0f} {cuts[18] * 1000:6.0f} {max(values) * 1000:6.0f}"
            f"   {len(values)}"
        )

    print(f"\n{followers} followers, {readers} readers, {took:.0f} s")
    print(f"{'milliseconds':22} {'half':>6} {'95%':>6} {'worst':>6}   number")
    for name, waited in visitors.waited.items():
        print(f"{name:22} {spread(waited)}")
    print(f"{'age of a live event':22} {spread(visitors.delays)}")
    cpu = (after["cpu"] - before["cpu"]) / took
    print(f"open streams {visitors.most_open}, processor {cpu:.0%} of one core,", end=" ")
    print(f"memory {before['memory_mb']:.0f} -> {after['memory_mb']:.0f} MB")
    print("problems:", dict(visitors.problems) or "none")
    return {"cpu": cpu, "problems": visitors.problems, "events": len(visitors.delays)}


def main(arguments: list[str] | None = None) -> list[dict]:
    parser = argparse.ArgumentParser(prog="python -m tests.load", description=__doc__)
    parser.add_argument("--followers", type=int, nargs="+", default=[10, 100])
    parser.add_argument("--readers", type=int, default=10)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--database-url", help="default: a new SQLite file")
    options = parser.parse_args(arguments)
    results = []
    for followers in options.followers:
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            url = options.database_url or f"sqlite:///{(Path(folder) / 'load.db').as_posix()}"
            command = [sys.executable, "-m", "tests.load.server", str(port), url]
            server = subprocess.Popen(command)
            try:
                address = f"http://127.0.0.1:{port}"
                for _ in range(100):
                    try:
                        httpx.get(f"{address}/api/health", timeout=1)
                        break
                    except httpx.HTTPError:
                        time.sleep(0.2)
                results.append(
                    asyncio.run(measure(address, followers, options.readers, options.seconds))
                )
            finally:
                server.terminate()
                server.wait(timeout=20)
    return results


if __name__ == "__main__":
    main()
