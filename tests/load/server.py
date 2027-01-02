"""The web app with an engine that only reports progress, for the load test.

No model, search or page is asked: what is measured is the server, its database and its
live streams.
"""

from __future__ import annotations

import os
import sys
import time

import uvicorn

from research_team.config import AppConfig
from research_team.progress import EventType, ProgressEvent
from research_team.web.app import create_app
from research_team.web.settings import WebSettings
from tests.web_helpers import FakeRunner

#: How long a run lasts, and how often it reports something.
RUN_SECONDS = 20.0
EVENT_SECONDS = 0.5


class SlowRunner(FakeRunner):
    """A run that reports an event now and then, like a real one."""

    def __call__(self, topic, config, options, *, on_progress, control, **rest):
        for _ in range(int(RUN_SECONDS / EVENT_SECONDS)):
            control.wait(EVENT_SECONDS)
            on_progress(ProgressEvent(EventType.LLM_CALL, None, "Model request sent"))
        return super().__call__(
            topic, config, options, on_progress=on_progress, control=control, **rest
        )


def memory_mb() -> float:
    """What the process holds in memory now."""
    if sys.platform != "win32":
        with open("/proc/self/statm", encoding="ascii") as file:
            return int(file.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            *[
                (name, ctypes.c_size_t)
                for name in ("PeakWorkingSetSize", "WorkingSetSize", *"abcdef")
            ],
        ]

    counters = Counters(cb=ctypes.sizeof(Counters))
    get_info = ctypes.windll.kernel32.K32GetProcessMemoryInfo
    get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_info(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.WorkingSetSize / 1e6


def main(port: int, database_url: str) -> None:
    settings = WebSettings(
        database_url=database_url,
        client_ip_headers=("x-visitor",),  # every visitor of the test has an address
        max_concurrent_jobs=4,
        max_queued_jobs=50,
        global_jobs_per_day=100_000,
        shutdown_drain_seconds=0,
        access_log=True,
    )
    config = AppConfig(groq_api_key="none", serper_api_key="none", log_level="WARNING")
    app = create_app(settings, config=config, runner=SlowRunner())

    @app.middleware("http")
    async def usage(request, call_next):
        if request.url.path != "/usage":
            return await call_next(request)
        from fastapi.responses import JSONResponse

        return JSONResponse({"cpu": time.process_time(), "memory_mb": memory_mb()})

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
