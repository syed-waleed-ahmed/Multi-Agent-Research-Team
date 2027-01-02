"""End-to-end test server: the real web app and the real pipeline in a scripted world.

Only what lies outside the project is replaced: the answers of the models, the web search and
the pages. So the browser tests see the events, the checks and the evidence that a real run
produces. The script lives under ``tests/`` and never ships in the package. Playwright starts
this file via ``frontend/playwright.config.ts``.

A marker in the topic selects what happens:

* default: a report in which one statement is corrected and one removed
* ``[code]``: the plan asks for a code example, so the Coder works too
* ``[slow]``: every model request takes more than a second (lets tests cancel a running job)
* ``[rate-limit]``: a short wait, then a used-up daily quota
* ``[provider-down]``: the provider answers every request with a server error
* ``[stops-once]``: the provider is down when the Writer asks first, and back when the run goes on
* ``[no-verdict]``: the Fact-checker says nothing about one statement

A preview of the plan asks the same Planner. Notes, own Researchers, sites and a changed plan
reach the real pipeline, so their effect can be tested.

Usage: ``python tests/e2e/server.py``. Environment: ``E2E_PORT`` (default 8765), ``E2E_MODEL_SECONDS``
(how long a model takes to answer) and the limits ``E2E_JOBS_PER_HOUR``, ``E2E_JOBS_PER_DAY`` and
``E2E_PLANS_PER_HOUR``, which are out of the way unless they are set.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from research_team.config import AppConfig  # noqa: E402
from research_team.journal import Journal  # noqa: E402
from research_team.llm import ChatClient, QuotaMeter  # noqa: E402
from research_team.pages import Page  # noqa: E402
from research_team.pipeline import ResearchRun, Team  # noqa: E402
from research_team.progress import ProgressCallback, RunControl  # noqa: E402
from research_team.roles import Plan  # noqa: E402
from research_team.search import SearchResult  # noqa: E402
from research_team.workflow import ResearchOptions, ResearchResult, complete  # noqa: E402

GUIDE = "https://docs.example.org/guide"
BLOG = "https://blog.example.com/post"
CLOSED = "https://closed.example.net/page"

STORES = "A vector database stores embeddings and returns the ones closest to a query."
DEFAULT = "The setting ef_search has a default of 40."
HIGHER = "A higher ef_search gives better recall and slower queries."
FASTER = "IVFFlat indexes build faster than HNSW indexes and use less memory."
FEWER = "A filter that runs after the index scan can leave fewer rows than the limit asks for."
FACTS = (STORES, DEFAULT, HIGHER, FASTER, FEWER)

PAGES = {
    GUIDE: f"{STORES} {DEFAULT} {HIGHER} " + "This guide covers the basics. " * 20,
    BLOG: f"{FASTER} {FEWER} " + "These notes come from our own servers. " * 20,
}
RESULTS = [
    SearchResult("Official documentation", GUIDE, "An overview.", published="2026-03-01"),
    SearchResult("Engineering blog post", BLOG, "Practical lessons."),
    SearchResult("A page behind a login", CLOSED, "Members only."),
]
#: How long a model takes to answer.
MODEL_SECONDS = float(os.getenv("E2E_MODEL_SECONDS", "0.15"))
GAP = "What an index costs at a billion rows"
PLAN = [
    {"question": "How does a vector database find similar passages?", "search_query": "overview"},
    {"question": "Which index should be used?", "search_query": "best practices"},
]


class Search:
    name = "serper"

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        return RESULTS[:num_results]


class Reader:
    def read(self, url: str) -> Page:
        text = PAGES.get(url)
        return Page(url, text=text) if text else Page(url, error="HTTP 403")


class Models:
    """Answers every role's request with what the script says for it."""

    def __init__(self, topic: str, control: RunControl, *, resumed: bool = False) -> None:
        self.topic = topic
        self.control = control
        self.resumed = resumed
        self.delay = 1.2 if "[slow]" in topic else MODEL_SECONDS
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if "[provider-down]" in self.topic:
            return httpx.Response(503, json={"error": {"message": "scripted outage"}})
        if "[rate-limit]" in self.topic:
            wait = "1" if self.requests == 1 else "7200"
            return httpx.Response(
                429, json={"error": {"message": "scripted limit"}}, headers={"retry-after": wait}
            )
        self.control.wait(self.delay)
        body = json.loads(request.content)
        schema = body.get("response_format", {}).get("json_schema", {}).get("name", "")
        prompt = body["messages"][-1]["content"]
        roles = {
            "_PlanAnswer": self.plan,
            "_FindingsAnswer": self.research,
            "_CodeAnswer": self.code,
            "_CheckAnswer": self.check,
            "_CorrectionsAnswer": self.repair,
        }
        if schema not in roles and "[stops-once]" in self.topic and not self.resumed:
            return httpx.Response(503, json={"error": {"message": "scripted outage"}})
        text = json.dumps(roles[schema](prompt)) if schema in roles else self.write(prompt)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 100},
            },
        )

    def plan(self, prompt: str) -> dict[str, Any]:
        return {
            "questions": PLAN,
            "code_example_helps": "[code]" in self.topic,
        }

    def research(self, prompt: str) -> dict[str, Any]:
        question = _between(prompt, "question")
        if question == GAP:
            return {"findings": [], "missing": GAP}
        first, second = (planned["question"] for planned in PLAN)
        # A question that a visitor wrote gets everything that the pages say.
        wanted = {first: FACTS[:3], second: FACTS[3:]}.get(question, FACTS)
        return {
            "findings": [
                {"sentences": [number], "statement": fact}
                for fact in wanted
                if (number := _number_of(fact, prompt))
            ],
            "missing": GAP if question == second else "",
        }

    def code(self, prompt: str) -> dict[str, Any]:
        return {
            "language": "python",
            "code": 'print("SET hnsw.ef_search = 100;")',
            "explanation": "Prints the statement that raises ef_search for a session.",
            "findings": [_card_of(HIGHER, prompt)],
        }

    def write(self, prompt: str) -> str:
        """The report, without the sentences for which the pages that were read have no fact."""
        cite = {fact: f"[E{card}]" for fact in FACTS if (card := _card_of(fact, prompt))}
        sections = {
            "## Summary": [(STORES, f"{STORES[:-1]} {{}}."), (FASTER, f"{FASTER[:-1]} {{}}.")],
            "## Key findings": [
                (DEFAULT, "- ef_search has a default of 400 {}."),
                (HIGHER, f"- {HIGHER[:-1]} {{}}."),
                (HIGHER, "- Every cloud provider recommends HNSW {}."),
            ],
            "## Recommended approach": [
                (FASTER, "| Index | Property |\n| --- | --- |\n| IVFFlat | Builds faster {} |"),
                (HIGHER, "| HNSW | Better recall with a higher ef_search {} |"),
                (FEWER, f"\n{FEWER[:-1]} {{}}."),
            ],
        }
        if not {FASTER, HIGHER} <= cite.keys():  # a table needs both of its rows
            sections["## Recommended approach"][:2] = []
        text = [f"# {_between(prompt, 'topic')}"]
        for heading, lines in sections.items():
            known = [line.format(cite[fact]) for fact, line in lines if fact in cite]
            if known:
                text.append(f"{heading}\n\n" + "\n".join(known))
        return "\n\n".join(text) + "\n"

    def check(self, prompt: str) -> dict[str, Any]:
        found = {"400": "contradicted", "Every cloud": "not stated"}
        return {
            "claims": [
                {
                    "statement": int(number),
                    "claim": statement,
                    "sentences": [1],
                    "found": next((v for sign, v in found.items() if sign in statement), "stated"),
                }
                for number, statement in _statements(prompt)
                if not ("[no-verdict]" in self.topic and statement.startswith("IVFFlat indexes"))
            ]
        }

    def repair(self, prompt: str) -> dict[str, Any]:
        corrections = []
        for (number, statement), sheet in zip(
            _statements(prompt), prompt.split("<sources>")[1:], strict=True
        ):
            right = "400" in statement
            corrections.append(
                {
                    "id": int(number),
                    "sentences": [_number_of(DEFAULT, sheet)] if right else [],
                    "statement": DEFAULT if right else "",
                }
            )
        return {"corrections": corrections}


def _between(prompt: str, tag: str) -> str:
    found = re.search(rf"<{tag}>(.*?)</{tag}>", prompt, re.S)
    return found.group(1).strip() if found else ""


def _statements(prompt: str) -> list[tuple[str, str]]:
    return re.findall(r"<statement id=(\d+)>(.*?)</statement>", prompt, re.S)


def _number_of(sentence: str, sheet: str) -> int:
    """The number a sentence has in a list of sentences; 0 if it is not there."""
    found = re.search(rf"^\[(\d+)\] {re.escape(sentence)}", sheet, re.M)
    return int(found.group(1)) if found else 0


def _card_of(fact: str, prompt: str) -> int:
    found = re.search(rf"\[E(\d+)\][^\n]*?{re.escape(fact[:-1])}", prompt)
    return int(found.group(1)) if found else 0


def _scripted_run(
    topic: str,
    config: AppConfig,
    options: ResearchOptions,
    *,
    control: RunControl,
    on_progress: ProgressCallback | None = None,
    journal: Journal | None = None,
) -> ResearchRun:
    """The run that the engine would prepare, with the scripted world around it."""
    resumed = journal is not None and len(journal) > 0
    http = httpx.Client(transport=httpx.MockTransport(Models(topic, control, resumed=resumed)))
    team = Team(
        config,
        options.model,
        control=control,
        on_progress=on_progress,
        journal=journal,
        make_client=lambda spec, settings, **more: ChatClient(
            spec, settings, http=http, meter=QuotaMeter(), **more
        ),
    )
    return ResearchRun(
        topic,
        config,
        depth=options.depth,
        style=options.report_style,
        instructions=options.instructions,
        model=options.model,
        plan=options.plan,
        settings=options.team,
        on_progress=on_progress,
        control=control,
        search=Search(),
        reader=Reader(),
        team=team,
        journal=journal,
        plan=options.plan,
        settings=options.team,
        continues=options.continues,
        memory=options.memory,
    )


def scripted_runner(
    topic: str,
    config: AppConfig,
    options: ResearchOptions,
    *,
    on_progress: ProgressCallback,
    control: RunControl,
    max_report_chars: int,
    journal: Journal | None = None,
) -> ResearchResult:
    run = _scripted_run(
        topic, config, options, control=control, on_progress=on_progress, journal=journal
    )
    return complete(run, options, on_progress=on_progress, max_report_chars=max_report_chars)


def scripted_planner(
    topic: str, config: AppConfig, options: ResearchOptions, *, control: RunControl
) -> Plan:
    return _scripted_run(topic, config, options, control=control).make_plan()


def main() -> None:
    import uvicorn

    from research_team.web.app import create_app
    from research_team.web.settings import WebSettings

    dist = ROOT / "frontend" / "dist"
    settings = WebSettings(
        database_url="sqlite://",
        static_dir=dist if (dist / "index.html").is_file() else None,
        jobs_per_ip_per_hour=int(os.getenv("E2E_JOBS_PER_HOUR", "1000")),
        jobs_per_ip_per_day=int(os.getenv("E2E_JOBS_PER_DAY", "1000")),
        global_jobs_per_day=10_000,
        api_requests_per_ip_per_minute=10_000,
        # Every test is a new visitor with a workspace of its own, all from one address.
        workspaces_per_ip=10_000,
        plans_per_ip_per_hour=int(os.getenv("E2E_PLANS_PER_HOUR", "1000")),
        plans_per_day=10_000,
        max_queued_jobs=20,
        result_cache_ttl_hours=0,
        ip_hash_salt="e2e",
    )
    config = AppConfig(
        groq_api_key="e2e-not-a-real-key", serper_api_key="e2e-not-a-real-key", max_retries=1
    )
    app = create_app(settings, config=config, runner=scripted_runner, planner=scripted_planner)
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("E2E_PORT", "8765")), log_level="warning")


if __name__ == "__main__":
    main()
