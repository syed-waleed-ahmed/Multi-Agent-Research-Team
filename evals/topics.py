"""The topics, and the points a good report on each one has to make.

There are two sets. Prompts and limits may be tuned on the development topics only;
the test topics measure the result, so nothing may be fitted to them.

Every point names the page it was taken from and a few words that stand on it
(``anchor``). ``python -m evals check-topics`` reads the pages again and reports the
points whose words are gone, because documentation changes and an outdated point
would mark a correct report down.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from research_team.claims import quote_in_text
from research_team.pages import Page

TOPICS_FILE = Path(__file__).with_name("topics.json")
TOPIC_SETS = {"test": TOPICS_FILE, "dev": Path(__file__).with_name("dev_topics.json")}


@dataclass(frozen=True)
class Point:
    id: str
    text: str
    source: str
    anchor: str


@dataclass(frozen=True)
class Topic:
    id: str
    kind: str
    topic: str
    points: tuple[Point, ...]


def load_topics(path: Path = TOPICS_FILE) -> list[Topic]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Topic(
            id=item["id"],
            kind=item["kind"],
            topic=item["topic"],
            points=tuple(Point(**point) for point in item["points"]),
        )
        for item in data["topics"]
    ]


def find_missing_anchors(topics: Sequence[Topic], fetch: Callable[[str], Page]) -> list[str]:
    """One line per point whose source cannot be read or no longer has its words."""
    pages: dict[str, Page] = {}
    problems: list[str] = []
    for topic in topics:
        for point in topic.points:
            if point.source not in pages:
                pages[point.source] = fetch(point.source)
            page = pages[point.source]
            if not page.ok:
                problems.append(
                    f"{topic.id}/{point.id}: {point.source} could not be read ({page.error})"
                )
            elif not quote_in_text(point.anchor, page.text):
                problems.append(f"{topic.id}/{point.id}: the words are not on {point.source}")
    return problems
