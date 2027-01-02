"""Helpers shared by the web tests: a scripted fake runner and app factory."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from research_team.config import AppConfig
from research_team.progress import STAGES, EventType, ProgressEvent, Stage
from research_team.roles import Plan
from research_team.search import SearchResult
from research_team.web.app import create_app
from research_team.web.settings import WebSettings
from research_team.workflow import ResearchResult

SOURCE = SearchResult(
    "Docs", "https://docs.example.org/guide", "snippet", provider="serper", query="q"
)

EVIDENCE = {
    "questions": [
        {"text": "What is it?", "query": "q", "asked_by": "", "gap": "", "asked_on": None}
    ],
    "sources": [
        {
            "number": 1,
            "url": SOURCE.url,
            "title": SOURCE.title,
            "kind": "documentation",
            "published": None,
            "problem": "",
            "accessed": "2026-12-30",
            "reused": False,
            "abstract": False,
            "paper": None,
        }
    ],
    "findings": [
        {
            "id": 1,
            "question": 0,
            "statement": "It is a guide.",
            "quotes": [
                {
                    "url": SOURCE.url,
                    "text": "A guide.",
                    "link": f"{SOURCE.url}#:~:text=A",
                    "before": "",
                    "after": "It is short.",
                }
            ],
            "found_on": None,
        }
    ],
    "statements": [
        {
            "text": "It is a guide.",
            "section": "Report",
            "outcome": "supported",
            "findings": [1],
            "before": "",
            "problem": "",
            "origins": ["example.org"],
            "labels": ["single_source"],
        }
    ],
}


def stage_of(job: dict[str, Any], name: str) -> dict[str, Any]:
    """One agent's entry in an answer of the API."""
    return next(stage for stage in job["stages"] if stage["stage"] == name)


class FakeRunner:
    """Emits realistic progress events; behaviour is controlled per test."""

    def __init__(
        self,
        *,
        error: BaseException | None = None,
        gate: threading.Event | None = None,
        on_call: Callable[[], None] | None = None,
    ) -> None:
        self.error = error
        self.gate = gate
        self.on_call = on_call
        self.calls: list[dict[str, Any]] = []
        #: What the journal of each call held when it started.
        self.journals: list[dict[str, str]] = []

    def __call__(self, topic, config, options, *, on_progress, control, max_report_chars, journal):
        self.calls.append(
            {"topic": topic, "options": options, "max_report_chars": max_report_chars}
        )
        self.journals.append(dict(journal._entries))
        if self.on_call:
            self.on_call()
        on_progress(ProgressEvent(EventType.RUN_STARTED, None, "Research run started"))
        for stage in STAGES:
            if stage is Stage.CODING:
                on_progress(ProgressEvent(EventType.STAGE_SKIPPED, stage, "No example needed"))
                continue
            on_progress(
                ProgressEvent(EventType.STAGE_STARTED, stage, f"{stage.agent_name} started")
            )
            on_progress(ProgressEvent(EventType.LLM_CALL, stage, "Model request sent"))
            if stage is Stage.RESEARCH:
                on_progress(
                    ProgressEvent(
                        EventType.SEARCH, stage, "Searched: q", {"query": "q", "results": 1}
                    )
                )
                for ok in (True, False):
                    on_progress(
                        ProgressEvent(EventType.PAGE_READ, stage, "Page", {"url": "u", "ok": ok})
                    )
                if self.gate is not None:
                    while not self.gate.wait(0.01):
                        control.check()
                if self.error is not None:
                    on_progress(
                        ProgressEvent(
                            EventType.STAGE_FAILED,
                            stage,
                            "stopped",
                            {"error_type": type(self.error).__name__},
                        )
                    )
                    raise self.error
            control.check()
            on_progress(ProgressEvent(EventType.STAGE_COMPLETED, stage, f"{stage.agent_name} done"))
        on_progress(ProgressEvent(EventType.RUN_COMPLETED, None, "Report ready"))
        return ResearchResult(
            topic=topic,
            report="# Report\n\n[docs](https://docs.example.org/guide)",
            model=options.model,
            duration_seconds=0.01,
            token_usage={"total_tokens": 99},
            provider="Groq",
            research_notes="notes",
            code_examples="code",
            sources=(SOURCE,),
            search_queries=("q",),
            methodology="## Research Methodology",
            document="# Report\n\n---\n\n## Sources Retrieved During Research",
            evidence=EVIDENCE,
        )


def make_settings(**overrides: Any) -> WebSettings:
    values: dict[str, Any] = {
        "database_url": "sqlite://",
        "static_dir": None,
        "ip_hash_salt": "test-salt",
        "result_cache_ttl_hours": 0,
        "shutdown_drain_seconds": 0,
    }
    values.update(overrides)
    return WebSettings(**values)


def no_planner(*_: Any, **__: Any) -> Plan:
    raise AssertionError("this test did not expect a request to the Planner")


def make_app(
    runner: FakeRunner | None = None,
    *,
    config: AppConfig | None = None,
    planner: Any = no_planner,
    **settings: Any,
):
    return create_app(
        make_settings(**settings),
        config=config or AppConfig(groq_api_key="gk", serper_api_key="sk"),
        runner=runner or FakeRunner(),
        planner=planner,
    )


def wait_for_status(client, job_id: str, statuses: set[str], timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/v1/research/{job_id}/status").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never reached {statuses}; last={body['status']}")
