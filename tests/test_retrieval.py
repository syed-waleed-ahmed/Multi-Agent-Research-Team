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
    Passage,
    PassageIndex,
    Source,
    SourceKind,
    merge_rankings,
    origin_of,
    read_leads,
    reading_order,
    search_all,
    site_of,
    source_kind,
)
from research_team.search import Paper, SearchResult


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


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://docs.example.com/a", "example.com"),
        ("https://arxiv.org/abs/2403.17104", "arxiv.org/2403.17104"),
        ("https://arxiv.org/pdf/2403.17104v2.pdf", "arxiv.org/2403.17104"),
        ("https://doi.org/10.1000/Ab.1", "doi.org/10.1000/ab.1"),
        ("https://pubmed.ncbi.nlm.nih.gov/123/", "pubmed.ncbi.nlm.nih.gov/123"),
        ("https://www.nih.gov/news", "nih.gov"),
    ],
)
def test_each_paper_in_an_archive_is_a_source_of_its_own(url, origin):
    assert origin_of(source("Text.", url=url)) == origin


def test_a_paper_at_two_addresses_is_one_source():
    details = Paper(doi="10.1000/AB.1")
    pages = [
        Source(SearchResult("T", url, "", paper=details), SourceKind.PAPER, ("Text.",))
        for url in ("https://pubmed.ncbi.nlm.nih.gov/123/", "https://doi.org/10.1000/ab.1")
    ]

    assert {origin_of(one) for one in pages} == {"doi.org/10.1000/ab.1"}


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
def select(question: str, *sources: Source, **options) -> list[Passage]:
    return PassageIndex(sources).select(question, **options)


def test_passages_answer_the_question_and_know_where_they_stand():
    page = source(
        *["The weather was pleasant and the meeting went on for hours."] * 12,
        "The default value of ef_search is 40.",
        "Higher values give better recall and slower queries.",
        *["Lunch was served in the garden behind the main building."] * 12,
    )

    (found,) = select("What is the default ef_search value?", page)

    assert "The default value of ef_search is 40." in found.sentences
    assert page.sentences[found.start : found.start + len(found.sentences)] == found.sentences


def test_a_weak_match_is_left_out_next_to_a_strong_one():
    strong = source("The IVFFlat index needs training data before lists are built.")
    weak = source("An index of all our blog posts.", url="https://b.example/")

    passages = select("When does an IVFFlat index need training data?", strong, weak)

    assert [found.source for found in passages] == [strong]


@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("index row", "Build indexes after loading the rows."),
        ("concurrent reads", "Concurrency is high because readers never wait."),
        ("how queries are cached", "The cache keeps the last query."),
    ],
)
def test_other_forms_of_a_word_match(question, text):
    assert select(question, source(text))


def test_the_budget_holds_and_one_page_does_not_take_all_of_it():
    def page(name: str) -> Source:
        sentences = [f"Vector index recall figure {name}{n} was measured again." for n in range(80)]
        return source(*sentences, url=f"https://{name}.example/")

    passages = select("vector index recall", page("a"), page("b"), max_chars=3_000)

    assert sum(len(" ".join(found.sentences)) for found in passages) <= 3_000
    assert {found.source.url for found in passages} == {"https://a.example/", "https://b.example/"}


def test_neighbouring_passages_are_joined():
    sentences = [f"Vector index recall figure {n} was measured again here." for n in range(30)]

    assert len(select("vector index recall", source(*sentences), max_chars=1_500)) == 1


def test_nothing_is_selected_when_no_page_mentions_the_question():
    assert select("quantum chromodynamics", source("Lunch was served.")) == []
    assert select("anything") == []


def test_the_next_question_gets_other_passages():
    sentences = [f"Vector index recall figure {n} was measured again here." for n in range(60)]
    index = PassageIndex([source(*sentences)])

    first = index.select("vector index recall", max_chars=1_500)
    second = index.select("vector index recall", max_chars=1_500)

    shown = [{line for found in part for line in found.sentences} for part in (first, second)]
    assert all(shown)
    assert not shown[0] & shown[1]
    assert index.select("vector index recall", max_chars=1_500, again=True) == first


def test_a_table_of_contents_ranks_below_the_text_it_lists():
    contents = ["WAL concurrency", "WAL limits", "WAL checkpoint", "WAL limits and concurrency"] * 8
    text = "The limits of WAL concurrency are one writer at a time and no network drives at all."
    page = source(*contents, text)

    found = select("WAL concurrency limits", page, max_chars=700)

    assert text in found[0].sentences


def test_the_page_a_search_engine_ranks_first_wins_between_equals():
    pages = [
        source(
            "A checkpoint runs after one thousand pages were written.", url=f"https://{n}.example/"
        )
        for n in "abc"
    ]

    passages = PassageIndex(pages).select(
        "When does a checkpoint run?", ranking=["https://c.example/"], max_chars=100
    )

    assert [found.source.url for found in passages] == ["https://c.example/"]


def test_pages_of_a_second_round_are_searched_too():
    index = PassageIndex([source("Lunch was served.")])
    index.add([source("A checkpoint runs after one thousand pages.", url="https://b.example/")])

    assert index.select("When does a checkpoint run?")[0].source.url == "https://b.example/"
