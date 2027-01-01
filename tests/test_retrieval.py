"""Tests for searching, ranking, reading and passage selection (no network)."""

from __future__ import annotations

import threading
import time

import pytest

from research_team.exceptions import WorkflowCancelledError, WorkflowError
from research_team.pages import Page
from research_team.progress import RunControl
from research_team.retrieval import (
    Lead,
    Source,
    SourceKind,
    merge_rankings,
    read_leads,
    reading_order,
    relevant_passages,
    search_all,
    site_of,
    source_kind,
)
from research_team.search import SearchResult


def result(url: str, title: str = "Title") -> SearchResult:
    return SearchResult(title=title, url=url, snippet="snippet")


def lead(url: str) -> Lead:
    return Lead(result(url), score=1.0, kind=SourceKind.WEB)


def source(*sentences: str, url: str = "https://a.example/") -> Source:
    return Source(result(url), SourceKind.WEB, tuple(sentences))


FILLER = "This page says nothing about the matter at hand and goes on for a while. " * 6


class Provider:
    name = "fake"

    def __init__(self, answers):
        self.answers = answers

    def search(self, query, *, num_results):
        answer = self.answers[query]
        if isinstance(answer, Exception):
            raise answer
        return answer[:num_results]


class Reader:
    """Answers from a table; a string is the page's text, anything else an error."""

    def __init__(self, pages, delay=None):
        self.pages, self.delay, self.seen = pages, delay or {}, []

    def read(self, url: str) -> Page:
        self.seen.append(url)
        time.sleep(self.delay.get(url, 0))
        text = self.pages.get(url)
        return Page(url, text=text) if text else Page(url, error="HTTP 403")


# --- search ------------------------------------------------------------------- #
def test_every_query_keeps_its_own_ranking_in_the_order_asked():
    provider = Provider({"a": [result("https://a.example/")], "b": [result("https://b.example/")]})

    found = search_all(provider, ["a", "b"], num_results=5)

    assert [[r.url for r in ranking or []] for ranking in found] == [
        ["https://a.example/"],
        ["https://b.example/"],
    ]


def test_a_failed_search_is_told_apart_from_one_that_found_nothing():
    events = []
    provider = Provider({"a": WorkflowError("down"), "b": []})

    found = search_all(
        provider, ["a", "b"], num_results=5, on_search=lambda q, n: events.append((q, n))
    )

    assert found == [None, []]
    assert sorted(events) == [("a", -1), ("b", 0)]


def test_searches_run_at_the_same_time():
    together = threading.Barrier(3, timeout=5)

    class Waiting:
        name = "waiting"

        def search(self, query, *, num_results):
            together.wait()
            return []

    assert search_all(Waiting(), ["a", "b", "c"], num_results=5) == [[], [], []]


def test_no_search_starts_after_the_run_was_cancelled():
    control = RunControl()
    control.cancel()

    with pytest.raises(WorkflowCancelledError):
        search_all(Provider({}), ["a"], num_results=5, control=control)


# --- ranking ------------------------------------------------------------------ #
def test_a_page_found_by_several_queries_comes_first():
    both = result("https://both.example/page")
    rankings = [
        [result("https://one.example/"), both],
        [result("https://two.example/"), result("https://www.both.example/page/?utm_source=x")],
    ]

    leads = merge_rankings(rankings)

    assert leads[0].result is both
    assert len(leads) == 3


def test_forum_posts_rank_below_pages_found_as_often():
    leads = merge_rankings(
        [[result("https://www.reddit.com/r/x/1"), result("https://docs.example.org/guide")]]
    )

    assert [found.kind for found in leads] == [SourceKind.DOCUMENTATION, SourceKind.FORUM]


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("https://arxiv.org/abs/2403.17104", SourceKind.PAPER),
        ("https://pubmed.ncbi.nlm.nih.gov/123/", SourceKind.PAPER),
        ("https://www.fda.gov/news-events/x", SourceKind.GOVERNMENT),
        ("https://www.nhs.uk/conditions/x", SourceKind.GOVERNMENT),
        ("https://digital-strategy.ec.europa.eu/en", SourceKind.GOVERNMENT),
        ("https://www.legislation.gov.uk/x", SourceKind.GOVERNMENT),
        ("https://docs.python.org/3/", SourceKind.DOCUMENTATION),
        ("https://learn.microsoft.com/en-us/azure", SourceKind.DOCUMENTATION),
        ("https://kubernetes.io/docs/concepts/", SourceKind.DOCUMENTATION),
        ("https://github.com/pgvector/pgvector", SourceKind.CODE),
        ("https://en.wikipedia.org/wiki/X", SourceKind.REFERENCE),
        ("https://www.reuters.com/world/x", SourceKind.NEWS),
        ("https://medium.com/@a/b", SourceKind.BLOG),
        ("https://aws.amazon.com/blogs/database/x", SourceKind.BLOG),
        ("https://stackoverflow.com/questions/1", SourceKind.FORUM),
        ("https://news.ycombinator.com/item?id=1", SourceKind.FORUM),
        ("https://example.com/pricing", SourceKind.WEB),
        ("https://notarxiv.org/abs/1", SourceKind.WEB),
        ("https://arxiv.org.evil.example/abs/1", SourceKind.WEB),
    ],
)
def test_the_kind_of_a_source_comes_from_its_address(url, kind):
    assert source_kind(url) is kind


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://www.example.com/a", "example.com"),
        ("https://blog.example.com/a", "example.com"),
        ("https://news.bbc.co.uk/a", "bbc.co.uk"),
        ("https://alice.github.io/a", "alice.github.io"),
        ("https://github.com/pgvector/pgvector", "github.com/pgvector"),
        ("https://192.0.2.1/a", "192.0.2.1"),
    ],
)
def test_pages_are_counted_by_site(url, site):
    assert site_of(url) == site


def test_questions_take_turns_and_no_site_fills_the_list():
    first = [lead(f"https://a.example/{n}") for n in range(4)]
    second = [lead("https://a.example/0"), lead("https://b.example/"), lead("https://c.example/")]

    order = [found.result.url for found in reading_order([first, second], per_site=2)]

    assert order == [
        "https://a.example/0",
        "https://b.example/",
        "https://a.example/1",
        "https://c.example/",
    ]


def test_pages_that_were_read_before_are_not_read_again():
    order = reading_order(
        [[lead("https://a.example/1"), lead("https://a.example/2"), lead("https://b.example/")]],
        per_site=2,
        read=["https://www.a.example/1/", "https://a.example/3"],
    )

    assert [found.result.url for found in order] == ["https://b.example/"]


# --- reading ------------------------------------------------------------------ #
def test_pages_are_read_as_numbered_sentences():
    page = "Guide\nThe default is 40. Higher values are slower.\n" + FILLER
    reader = Reader({"https://a.example/": page})

    (read,) = read_leads(reader, [lead("https://a.example/")], wanted=1).sources

    assert read.sentences[:3] == ("Guide", "The default is 40.", "Higher values are slower.")
    assert read.url == "https://a.example/"


def test_a_page_that_cannot_be_read_is_replaced_by_the_next_one():
    leads = [lead(f"https://{name}.example/") for name in "abcd"]
    reader = Reader({"https://b.example/": "B. " + FILLER, "https://c.example/": "C! " + FILLER})
    events = []

    reading = read_leads(
        reader, leads, wanted=2, on_read=lambda found, error: events.append((found, error))
    )

    assert [read.url for read in reading.sources] == ["https://b.example/", "https://c.example/"]
    assert [(r.url, reason) for r, reason in reading.unread] == [("https://a.example/", "HTTP 403")]
    assert "https://d.example/" not in reader.seen
    assert len(events) == 3


def test_sources_keep_the_order_of_the_ranking_not_of_arrival():
    leads = [lead("https://slow.example/"), lead("https://fast.example/")]
    pages = {"https://slow.example/": "S. " + FILLER, "https://fast.example/": "F! " + FILLER}
    reader = Reader(pages, delay={"https://slow.example/": 0.2})

    reading = read_leads(reader, leads, wanted=2)

    assert [read.url for read in reading.sources] == [
        "https://slow.example/",
        "https://fast.example/",
    ]


def test_a_page_with_hardly_any_text_is_not_a_source():
    reader = Reader({"https://a.example/": "Please enable JavaScript to continue."})

    reading = read_leads(reader, [lead("https://a.example/")], wanted=1)

    assert reading.sources == ()
    assert reading.unread[0][1] == "hardly any text"


def test_the_same_article_on_two_sites_is_one_source():
    article = " ".join(f"Sentence number {n} of this article says something." for n in range(20))
    reader = Reader(
        {
            "https://a.example/": article,
            "https://b.example/": "Syndicated from A.\n" + article,
            "https://c.example/": "Something else entirely. " + FILLER,
        }
    )
    leads = [lead(f"https://{name}.example/") for name in "abc"]

    reading = read_leads(reader, leads, wanted=3)

    assert [read.url for read in reading.sources] == ["https://a.example/", "https://c.example/"]
    assert reading.unread[0][1] == "same text as https://a.example/"


def test_reading_stops_at_its_time_limit_with_what_it_has():
    leads = [lead("https://fast.example/"), lead("https://stuck.example/")]
    pages = {"https://fast.example/": FILLER, "https://stuck.example/": FILLER}
    reader = Reader(pages, delay={"https://stuck.example/": 2})
    started = time.monotonic()

    reading = read_leads(reader, leads, wanted=2, seconds=0.3)

    assert time.monotonic() - started < 1.5
    assert [read.url for read in reading.sources] == ["https://fast.example/"]
    assert [(r.url, reason) for r, reason in reading.unread] == [
        ("https://stuck.example/", "took too long")
    ]


def test_cancelling_a_run_stops_the_reading():
    control = RunControl()
    reader = Reader({"https://a.example/": FILLER}, delay={"https://a.example/": 2})
    threading.Timer(0.2, control.cancel).start()
    started = time.monotonic()

    with pytest.raises(WorkflowCancelledError):
        read_leads(reader, [lead("https://a.example/")], wanted=1, control=control)

    assert time.monotonic() - started < 1.5


# --- passages ----------------------------------------------------------------- #
def test_passages_answer_the_question_and_know_where_they_stand():
    page = source(
        *["The weather was pleasant and the meeting went on for hours."] * 12,
        "The default value of ef_search is 40.",
        "Higher values give better recall and slower queries.",
        *["Lunch was served in the garden behind the main building."] * 12,
    )

    passages = relevant_passages("What is the default ef_search value?", [page])

    assert len(passages) == 1
    found = passages[0]
    assert "The default value of ef_search is 40." in found.sentences
    assert page.sentences[found.start : found.start + len(found.sentences)] == found.sentences


def test_a_weak_match_is_left_out_next_to_a_strong_one():
    strong = source("The IVFFlat index needs training data before lists are built.")
    weak = source("An index of all our blog posts.", url="https://b.example/")

    passages = relevant_passages("When does an IVFFlat index need training data?", [strong, weak])

    assert [found.source for found in passages] == [strong]


def test_singular_and_plural_match():
    page = source("Build indexes after loading the rows.")

    assert relevant_passages("index row", [page])


def test_the_budget_holds_and_one_page_does_not_take_all_of_it():
    def page(name: str) -> Source:
        sentences = [f"Vector index recall figure {name}{n} was measured again." for n in range(80)]
        return source(*sentences, url=f"https://{name}.example/")

    passages = relevant_passages("vector index recall", [page("a"), page("b")], max_chars=3_000)

    size = sum(len(" ".join(found.sentences)) for found in passages)
    assert size <= 3_000
    assert {found.source.url for found in passages} == {"https://a.example/", "https://b.example/"}


def test_neighbouring_passages_are_joined():
    sentences = [f"Vector index recall figure {n} was measured again here." for n in range(30)]

    passages = relevant_passages("vector index recall", [source(*sentences)], max_chars=1_500)

    assert len(passages) == 1


def test_nothing_is_selected_when_no_page_mentions_the_question():
    assert relevant_passages("quantum chromodynamics", [source("Lunch was served.")]) == []
