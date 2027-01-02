"""Writes the reports and scores them, one file per report.

A finished file is never written again, so an evaluation that runs into a free
provider's daily quota goes on where it stopped when it is started again. What a report
and its judge had already asked and got waits in ``unfinished/`` until then.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from research_team.claims import check_claims
from research_team.exceptions import (
    ProviderUnavailableError,
    RateLimitExceededError,
    ResearchTeamError,
    WorkflowTimeoutError,
)
from research_team.journal import Journal
from research_team.pages import Page
from research_team.progress import EventType, ProgressCallback, ProgressEvent
from research_team.report import check_python_blocks
from research_team.workflow import ResearchResult

from .scoring import Ask, score_rounds
from .topics import Topic

System = Callable[[str, ProgressCallback, Journal], ResearchResult]
Log = Callable[[str], None]


@dataclass(frozen=True)
class Outcome:
    done: int
    #: Why the run ended early; empty when everything is finished.
    stopped: str = ""


def _silent(message: str) -> None:
    del message


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    partial.replace(path)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def schedule(topics: Sequence[Topic], systems: Sequence[str]) -> Iterator[tuple[Topic, str]]:
    """Every topic with every system; the system that goes first alternates."""
    for index, topic in enumerate(topics):
        order = list(systems) if index % 2 == 0 else list(reversed(systems))
        for system in order:
            yield topic, system


class _KeptWork:
    """What an unfinished report has asked and got, in one file (see ``JournalStore``).

    The daily tokens of a free plan can end in the middle of a report. Without this file,
    everything that the report had used until then would be paid for again.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        kept = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self._entries: dict[str, str] = kept.get("entries", {})
        #: Time and waiting time of the earlier parts, in seconds.
        self.seconds: float = kept.get("seconds", 0.0)
        self._waited: float = kept.get("waited", 0.0)
        self._waits: list[float] = []
        #: Which model took over for which; such a report measures another team.
        self.model_changes: list[str] = []
        self._started = time.perf_counter()
        self._lock = threading.Lock()  # searches and pages come from several threads

    @property
    def waited(self) -> float:
        return self._waited + sum(self._waits)

    def observe(self, event: ProgressEvent) -> None:
        if event.type in (EventType.RETRY, EventType.QUOTA_WAIT):
            self._waits.append(float(event.data.get("delay_seconds", 0)))
        elif event.type is EventType.PROVIDER_FALLBACK:
            self.model_changes.append(event.message)

    def load(self) -> dict[str, str]:
        return dict(self._entries)

    def save(self, key: str, value: str) -> None:
        with self._lock:
            # A page can hold half a surrogate pair, which no file can.
            self._entries[key] = value.encode("utf-8", "replace").decode("utf-8")
            self._write()

    def forget(self, prefix: str) -> None:
        with self._lock:
            self._entries = {k: v for k, v in self._entries.items() if not k.startswith(prefix)}
            self._write()

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)

    def _write(self) -> None:
        seconds = self.seconds + time.perf_counter() - self._started
        _save(self._path, {"seconds": seconds, "waited": self.waited, "entries": self._entries})


def generate(
    topics: Sequence[Topic],
    systems: Mapping[str, System],
    folder: Path,
    *,
    requests_left: Callable[[], int | None] = lambda: None,
    reserve: int = 0,
    log: Log = _silent,
) -> Outcome:
    """Let every system write its missing reports.

    Stops while ``reserve`` of the day's model requests are left: the public demo may
    share the quota.
    """
    done = 0
    for topic, name in schedule(topics, list(systems)):
        path = folder / "runs" / f"{topic.id}.{name}.json"
        if path.exists():
            continue
        left = requests_left()
        if left is not None and left < reserve:
            return Outcome(done, f"{left} model requests left, and {reserve} are kept in reserve")
        kept = _KeptWork(folder / "unfinished" / f"{path.stem}.journal.json")
        log(f"writing {path.stem}")
        try:
            result = systems[name](topic.topic, kept.observe, Journal(kept))
        except RateLimitExceededError as exc:
            return Outcome(done, f"quota reached at {path.stem}: {exc}")
        except (ProviderUnavailableError, WorkflowTimeoutError) as exc:
            return Outcome(done, f"{path.stem} stopped: {exc}")
        except ResearchTeamError as exc:
            kept.delete()  # the same answers would end it the same way
            return Outcome(done, f"{path.stem} failed: {exc}")
        result = replace(result, duration_seconds=kept.seconds + result.duration_seconds)
        record = _run_record(topic, name, result, kept.waited)
        _save(path, {**record, "model_changes": kept.model_changes})
        kept.delete()
        done += 1
    return Outcome(done)


def _run_record(topic: Topic, system: str, result: ResearchResult, waited: float) -> dict[str, Any]:
    return {
        "topic_id": topic.id,
        "system": system,
        "date": _today(),
        "provider": result.provider,
        "model": result.model,
        "tokens": result.total_tokens,
        "requests": result.token_usage.get("successful_requests"),
        "searches": len(result.search_queries),
        "queries": list(result.search_queries),
        "seconds": round(result.duration_seconds, 1),
        # Without the pauses a free tier's rate limit forces on both systems.
        "active_seconds": round(max(0.0, result.duration_seconds - waited), 1),
        "links": {
            "matched": len(result.citation_check.matched),
            "unmatched": len(result.citation_check.unmatched),
        },
        "python_blocks": list(check_python_blocks(result.report)),
        "truncated": result.truncated,
        # Titles and addresses only: the snippets are other people's text.
        "sources": [{"title": source.title, "url": source.url} for source in result.sources],
        "report": result.report,
        "research_notes": result.research_notes,
    }


class _KeptAnswers:
    """Asks the judge, and keeps its answers until the report has its scores.

    The same question is asked several times on purpose, so every time counts as a
    question of its own and gets its own answer.
    """

    def __init__(self, path: Path, ask: Ask, judge: str) -> None:
        self._path = path
        self._ask = ask
        self._judge = judge
        self._asked: Counter[str] = Counter()
        self._answers: dict[str, list[str]] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    def __call__(self, system: str, user: str) -> str:
        question = json.dumps([self._judge, system, user])
        key = hashlib.sha256(question.encode("utf-8")).hexdigest()
        answers = self._answers.setdefault(key, [])
        if self._asked[key] == len(answers):
            answers.append(self._ask(system, user))
            _save(self._path, self._answers)
        self._asked[key] += 1
        return answers[self._asked[key] - 1]

    def forget(self) -> None:
        self._path.unlink(missing_ok=True)


def score(
    topics: Sequence[Topic],
    folder: Path,
    *,
    ask: Ask,
    fetch: Callable[[str], Page],
    judge: str,
    log: Log = _silent,
) -> Outcome:
    """Score every report that has no scores yet."""
    by_id = {topic.id: topic for topic in topics}
    done = 0
    for run_path in sorted((folder / "runs").glob("*.json")):
        path = folder / "scores" / run_path.name
        run = json.loads(run_path.read_text(encoding="utf-8"))
        if path.exists() or run["topic_id"] not in by_id:
            continue
        log(f"scoring {run_path.stem}")
        kept = _KeptAnswers(folder / "unfinished" / run_path.name, ask, judge)
        try:
            rounds = score_rounds(run["report"], by_id[run["topic_id"]], kept)
            check = check_claims(run["report"], fetch=fetch, ask=kept)
        except RateLimitExceededError as exc:
            return Outcome(done, f"quota reached at {run_path.stem}: {exc}")
        except ResearchTeamError as exc:
            return Outcome(done, f"{run_path.stem} failed: {exc}")
        _save(
            path,
            {
                "topic_id": run["topic_id"],
                "system": run["system"],
                "date": _today(),
                "judge": judge,
                "points": [
                    {"id": marks[0].id, "verdicts": [mark.verdict for mark in marks]}
                    for marks in zip(*rounds, strict=True)
                ],
                "claims": [
                    {
                        "text": claim.text,
                        "urls": list(claim.urls),
                        "verdict": claim.verdict.value,
                        **({"note": claim.note} if claim.note else {}),
                    }
                    for claim in check.claims
                ],
                "claims_skipped": check.skipped,
            },
        )
        kept.forget()
        done += 1
    return Outcome(done)
