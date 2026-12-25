"""Turns the saved scores into the tables of docs/EVALUATION.md."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import mean
from typing import Any

from .scoring import MARKS, Interval, paired_interval

PIPELINE, BASELINE = SYSTEMS = ("three_agents", "single_agent")
Record = dict[str, Any]
Pair = tuple[Record, Record]


def load(folder: Path) -> dict[tuple[str, str], Pair]:
    """``(topic, system)`` to its run and its scores, for every scored report."""
    records: dict[tuple[str, str], Pair] = {}
    for path in sorted((folder / "scores").glob("*.json")):
        run_path = folder / "runs" / path.name
        if run_path.exists():
            run = json.loads(run_path.read_text(encoding="utf-8"))
            scores = json.loads(path.read_text(encoding="utf-8"))
            records[scores["topic_id"], scores["system"]] = (run, scores)
    return records


def topic_coverage(scores: Record) -> float:
    """Share of the topic's points in the report, as the mean over the judge's rounds."""
    return mean(MARKS.get(v, 0.0) for point in scores["points"] for v in point["verdicts"])


def _claims(scores: Record) -> Counter[str]:
    return Counter(claim["verdict"] for claim in scores["claims"])


def support(scores: Record) -> float | None:
    """Share of the claims with a readable page that the page supports in full."""
    counts = _claims(scores)
    readable = sum(counts.values()) - counts["unreadable"]
    return counts["supported"] / readable if readable else None


def _percent(value: float) -> str:
    return f"{100 * value:.0f}%"


def _of(part: int, whole: int) -> str:
    return f"{part} of {whole} ({_percent(part / whole)})" if whole else "none"


def _interval_row(label: str, interval: Interval | None) -> str:
    if interval is None:
        return f"| {label} | none | none | none |"
    return (
        f"| {label} | {interval.mean:+.3f} | {interval.low:+.3f} to {interval.high:+.3f} | "
        f"{interval.better} better, {interval.worse} worse, {interval.equal} equal |"
    )


def render(folder: Path) -> str:
    """Markdown tables comparing both systems on the topics both have finished."""
    records = load(folder)
    topics = [
        topic
        for topic in dict.fromkeys(topic for topic, _ in records)
        if (topic, PIPELINE) in records and (topic, BASELINE) in records
    ]
    if not topics:
        return "No topic has been scored for both systems yet.\n"

    def rows(system: str) -> list[Pair]:
        return [records[topic, system] for topic in topics]

    def both(value: Callable[[list[Pair]], str]) -> str:
        return f"{value(rows(PIPELINE))} | {value(rows(BASELINE))}"

    def claims(pairs: Sequence[Pair]) -> Counter[str]:
        return sum((_claims(scores) for _, scores in pairs), Counter())

    def share(verdict: str) -> Callable[[list[Pair]], str]:
        def value(pairs: list[Pair]) -> str:
            counts = claims(pairs)
            return _of(counts[verdict], sum(counts.values()) - counts["unreadable"])

        return value

    def average(key: str, digits: int = 0) -> Callable[[list[Pair]], str]:
        return lambda pairs: f"{mean(run[key] or 0 for run, _ in pairs):,.{digits}f}"

    def cited(pairs: list[Pair]) -> str:
        found = mean(len(scores["claims"]) + scores["claims_skipped"] for _, scores in pairs)
        return f"{found:.1f}"

    def point_total(verdict: str) -> Callable[[list[Pair]], str]:
        # A point counts when most rounds agree on the verdict.
        return lambda pairs: str(
            sum(
                2 * point["verdicts"].count(verdict) > len(point["verdicts"])
                for _, scores in pairs
                for point in scores["points"]
            )
        )

    models = sorted({run["model"] for run, _ in records.values()})
    judges = sorted({scores["judge"] for _, scores in records.values()})
    count = f"{len(topics)} topic{'' if len(topics) == 1 else 's'}"
    marked = [p["verdicts"] for t in topics for s in SYSTEMS for p in records[t, s][1]["points"]]
    steady = sum(len(set(verdicts)) == 1 for verdicts in marked)
    lines = [
        f"Both systems on {count}, written by {', '.join(models)} and judged by "
        f"{', '.join(judges)}. The judge marked the points of each report {len(marked[0])} times "
        f"and gave the same verdict in every round for {steady} of {len(marked)} points.",
        "",
        "| | Three agents | One agent |",
        "| --- | --- | --- |",
        f"| Points covered | {both(lambda p: _percent(mean(topic_coverage(s) for _, s in p)))} |",
        f"| Points contradicted | {both(point_total('contradicted'))} |",
        f"| Points without a confirmed verdict | {both(point_total('unconfirmed'))} |",
        f"| Statements with a citation, per report | {both(cited)} |",
        f"| Reports without any | {both(lambda p: str(sum(not s['claims'] for _, s in p)))} |",
        f"| Cited claims the page supports | {both(share('supported'))} |",
        f"| Supported in part | {both(share('partial'))} |",
        f"| Not found on the cited page | {both(share('unsupported'))} |",
        f"| No confirmed verdict | {both(share('unconfirmed'))} |",
        f"| Claims whose page could not be read | {both(lambda p: str(claims(p)['unreadable']))} |",
        f"| Links that were not in the search results | "
        f"{both(lambda p: str(sum(run['links']['unmatched'] for run, _ in p)))} |",
        f"| Tokens per report | {both(average('tokens'))} |",
        f"| Model requests per report | {both(average('requests', 1))} |",
        f"| Searches per report | {both(average('searches', 1))} |",
        f"| Seconds per report, without rate-limit pauses | {both(average('active_seconds'))} |",
        "",
        "Three agents minus one agent, per topic, with 95% bootstrap intervals:",
        "",
        "| | Difference | 95% interval | Topics |",
        "| --- | --- | --- | --- |",
    ]
    coverages = [
        topic_coverage(records[t, PIPELINE][1]) - topic_coverage(records[t, BASELINE][1])
        for t in topics
    ]
    supports = [
        first - second
        for t in topics
        if (first := support(records[t, PIPELINE][1])) is not None
        and (second := support(records[t, BASELINE][1])) is not None
    ]
    lines.append(_interval_row("Points covered", paired_interval(coverages)))
    lines.append(_interval_row("Claims supported", paired_interval(supports)))
    lines += [
        "",
        "Per topic (points covered; cited claims supported of those with a readable page):",
        "",
        "| Topic | Three agents | One agent |",
        "| --- | --- | --- |",
    ]
    for topic in topics:
        cells = []
        for system in (PIPELINE, BASELINE):
            scores = records[topic, system][1]
            counts = _claims(scores)
            readable = sum(counts.values()) - counts["unreadable"]
            cells.append(f"{_percent(topic_coverage(scores))}; {counts['supported']} of {readable}")
        lines.append(f"| {topic} | {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"
