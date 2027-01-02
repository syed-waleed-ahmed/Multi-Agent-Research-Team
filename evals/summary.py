"""Turns the saved scores into the tables of docs/EVALUATION.md."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import mean
from typing import Any

from .scoring import MARKS, Interval, paired_interval

#: The name under which the current engine's reports are saved.
CURRENT = "version_3"
#: Every system with saved reports, in the order of the columns.
SYSTEMS = {
    CURRENT: "Version 3",
    "three_agents": "Three agents (version 2)",
    "single_agent": "One agent (version 2)",
}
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


def render(*folders: Path) -> str:
    """Markdown tables comparing every system in the folders on the topics all have finished."""
    records: dict[tuple[str, str], Pair] = {}
    for folder in folders:
        records |= load(folder)
    systems = [name for name in SYSTEMS if any(system == name for _, system in records)]
    topics = [
        topic
        for topic in dict.fromkeys(topic for topic, _ in records)
        if all((topic, system) in records for system in systems)
    ]
    if not topics:
        return "No topic has been scored for every system yet.\n"

    columns = [[records[topic, system] for topic in topics] for system in systems]

    def row(label: str, value: Callable[[list[Pair]], str]) -> str:
        return f"| {label} | {' | '.join(value(pairs) for pairs in columns)} |"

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

    def heading(first: str, labels: Sequence[str]) -> list[str]:
        return [f"| {' | '.join([first, *labels])} |", f"|{' --- |' * (len(labels) + 1)}"]

    names = [SYSTEMS[system] for system in systems]
    pairs_used = [pair for pairs in columns for pair in pairs]
    models = sorted({run["model"] for run, _ in pairs_used})
    judges = sorted({scores["judge"] for _, scores in pairs_used})
    count = f"{len(topics)} topic{'' if len(topics) == 1 else 's'}"
    marked = [point["verdicts"] for _, scores in pairs_used for point in scores["points"]]
    steady = sum(len(set(verdicts)) == 1 for verdicts in marked)
    lines = [
        f"{', '.join(names)} on {count}, written by {', '.join(models)} and judged by "
        f"{', '.join(judges)}. The judge marked the points of each report {len(marked[0])} times "
        f"and gave the same verdict in every round for {steady} of {len(marked)} points.",
        "",
        *heading("", names),
        row("Points covered", lambda p: _percent(mean(topic_coverage(s) for _, s in p))),
        row("Points contradicted", point_total("contradicted")),
        row("Points without a confirmed verdict", point_total("unconfirmed")),
        row("Statements with a citation, per report", cited),
        row("Reports without any", lambda p: str(sum(not s["claims"] for _, s in p))),
        row("Cited claims the page supports", share("supported")),
        row("Supported in part", share("partial")),
        row("Not found on the cited page", share("unsupported")),
        row("No confirmed verdict", share("unconfirmed")),
        row("Claims whose page could not be read", lambda p: str(claims(p)["unreadable"])),
        row(
            "Links that were not in the search results",
            lambda p: str(sum(run["links"]["unmatched"] for run, _ in p)),
        ),
        row("Tokens per report", average("tokens")),
        row("Model requests per report", average("requests", 1)),
        row("Searches per report", average("searches", 1)),
        row("Seconds per report, without rate-limit pauses", average("active_seconds")),
    ]
    for name, other in zip(names[1:], columns[1:], strict=True):
        lines += [
            "",
            f"{names[0]} minus {name[0].lower()}{name[1:]}, per topic, with 95% bootstrap "
            "intervals:",
            "",
            *heading("", ["Difference", "95% interval", "Topics"]),
            *_differences(columns[0], other),
        ]
    lines += [
        "",
        "Per topic (points covered; cited claims supported of those with a readable page):",
        "",
        *heading("Topic", names),
    ]
    for position, topic in enumerate(topics):
        cells = []
        for pairs in columns:
            scores = pairs[position][1]
            counts = _claims(scores)
            readable = sum(counts.values()) - counts["unreadable"]
            cells.append(f"{_percent(topic_coverage(scores))}; {counts['supported']} of {readable}")
        lines.append(f"| {topic} | {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"


def _differences(first: Sequence[Pair], second: Sequence[Pair]) -> list[str]:
    coverages, supports = [], []
    for (_, one), (_, other) in zip(first, second, strict=True):
        coverages.append(topic_coverage(one) - topic_coverage(other))
        shares = support(one), support(other)
        if shares[0] is not None and shares[1] is not None:
            supports.append(shares[0] - shares[1])
    return [
        _interval_row("Points covered", paired_interval(coverages)),
        _interval_row("Claims supported", paired_interval(supports)),
    ]
