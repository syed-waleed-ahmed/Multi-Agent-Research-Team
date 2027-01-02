"""Tests for going on with a run that stopped."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from research_team import pipeline
from research_team.exceptions import RateLimitExceededError, UnusableAnswerError
from research_team.journal import Journal
from research_team.verification import Outcome
from tests.test_pipeline import Models, Reader, Search, links, start

USED_UP = httpx.Response(
    429,
    headers={"retry-after": "900"},
    json={"error": {"message": "Rate limit reached: requests per day (RPD)"}},
)


class Store:
    """What a database would keep."""

    def __init__(self) -> None:
        self.entries: dict[str, str] = {}

    def load(self) -> dict[str, str]:
        return dict(self.entries)

    def save(self, key: str, value: str) -> None:
        self.entries[key] = value

    def forget(self, prefix: str) -> None:
        self.entries = {k: v for k, v in self.entries.items() if not k.startswith(prefix)}


def test_a_run_goes_on_at_the_first_question_without_an_answer(monkeypatch):
    store = Store()
    first = start(Models(write=USED_UP), journal=Journal(store))
    with pytest.raises(RateLimitExceededError):
        first.run()

    class Tomorrow(date):
        @classmethod
        def today(cls) -> date:
            return date(2030, 1, 1)

    monkeypatch.setattr(pipeline, "date", Tomorrow)
    models, search = Models(), Search()
    reader = Reader({})  # every page is gone by now
    second = start(models, search=search, reader=reader, journal=Journal(store))
    research = second.run()

    assert models.kinds() == ["write", "check"]
    assert search.queries == reader.read_urls == []
    assert "The default of ef_search is 40 (https://docs.a.example/guide)." in links(second)
    assert [s.outcome for s in research.verification.statements] == [Outcome.SUPPORTED]
    # The report cost five requests, whenever they were sent.
    assert second.team.usage.total_tokens == 5 * 110


def test_an_answer_that_ended_the_run_is_not_used_again():
    store = Store()
    with pytest.raises(UnusableAnswerError):
        start(Models(write=""), journal=Journal(store)).run()

    models = Models()
    start(models, journal=Journal(store)).run()

    assert models.kinds() == ["write", "check"]


def test_a_question_that_is_asked_twice_on_purpose_keeps_both_answers():
    store = Store()
    journal = Journal(store)
    for answer in ("one", "two"):
        journal.put(journal.key("chat", {"q": 1}), answer)

    again = Journal(store)

    assert [again.get(again.key("chat", {"q": 1})) for _ in range(3)] == ["one", "two", None]
