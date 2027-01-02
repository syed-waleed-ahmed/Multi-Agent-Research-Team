"""Tests for the text around a report: links, references, example, methodology, evidence."""

from __future__ import annotations

import json
from urllib.parse import unquote

import pytest

from research_team.assembly import (
    Bibliography,
    evidence_data,
    insert_example,
    quote_link,
    source_list,
    write_evidence,
    write_example,
    write_methodology,
    write_open_questions,
)
from research_team.evidence import Card, Quote
from research_team.pipeline import Research
from research_team.retrieval import Source, SourceKind
from research_team.roles import CodeExample, Plan, Question, _clean_comments
from research_team.search import Paper, SearchResult
from research_team.verification import CheckedStatement, Outcome, Verification


def page(url: str, *sentences: str, title: str = "Guide", published: str | None = None) -> Source:
    return Source(
        SearchResult(title=title, url=url, snippet="", published=published),
        SourceKind.DOCUMENTATION,
        sentences,
    )


def quote(source: Source, place: int) -> Quote:
    return Quote(source, place, place + 1, source.sentences[place])


A = page("https://a.example/guide", "The default is 40.", "Higher values are slower.")
B = page("https://b.example/post", "It was released in 2023.", title="News *today*")


def directive(link: str) -> str:
    return unquote(link.partition("#:~:")[2])


def test_a_link_opens_the_page_at_the_quoted_sentence():
    assert quote_link(A.url, [quote(A, 0)]) == (
        "https://a.example/guide#:~:text=The%20default%20is%2040."
    )


def test_a_long_quote_is_found_by_its_first_and_last_words():
    long = page("https://a.example/", " ".join(f"w{n}" for n in range(40)))

    assert directive(quote_link(long.url, [quote(long, 0)])) == (
        "text=w0 w1 w2 w3 w4,w35 w36 w37 w38 w39"
    )


def test_signs_with_a_meaning_in_the_link_are_escaped():
    odd = page("https://a.example/x#part", "Read-only, (fast) & 1-2% [3].")

    link = quote_link(odd.url, [quote(odd, 0)])

    assert link == (
        "https://a.example/x#:~:text=Read%2Donly%2C%20%28fast%29%20%26%201%2D2%25%20%5B3%5D."
    )


def test_sources_are_numbered_in_the_order_of_their_citation():
    books = Bibliography()

    assert books.cite([quote(B, 0)]).startswith("[[1]](https://b.example/post#")
    # Two quotes of one page are one link that marks both.
    both = books.cite([quote(A, 0), quote(A, 1), quote(B, 0)])
    assert both.count("](") == 2
    assert directive(both.split(")")[0]) == (
        "text=The default is 40.&text=Higher values are slower."
    )
    assert books.references({}) == (
        "## References\n\n"
        "- [[1]](https://b.example/post) News \\*today\\*\n"
        "- [[2]](https://a.example/guide) Guide"
    )


def test_references_say_what_kind_of_source_it_is_and_when_it_appeared():
    dated = page("https://www.a.example/guide/", "Text.", published="2026-03-01")
    books = Bibliography()
    books.cite([quote(dated, 0)])

    assert books.references({"a.example/guide": SourceKind.DOCUMENTATION}).endswith(
        "Guide (documentation, 2026-03-01)"
    )


def test_a_report_without_citations_gets_no_empty_list():
    assert Bibliography().references({}) == ""


def research() -> Research:
    cards = [
        Card(1, 0, "The default is 40.", (quote(A, 0),)),
        Card(2, 1, "It is from 2023.", (quote(B, 0),)),
    ]
    return Research(
        plan=Plan((Question("What is the default?", "default"), Question("When?", "release"))),
        queries=["default", "release"],
        sources=[B, A],
        unread=[(SearchResult(title="Lost", url="https://c.example/", snippet=""), "HTTP 404")],
        cards=cards,
        gaps={1: "release notes"},
        verification=Verification(
            [
                CheckedStatement("The default is 40.", Outcome.SUPPORTED, (1,), "Summary"),
                CheckedStatement("It is the best.", Outcome.REMOVED, (2,), problem="not stated"),
                CheckedStatement("It is new.", Outcome.UNCHECKED, (2,)),
            ],
            {card.number: card for card in cards},
        ),
    )


def test_the_evidence_can_be_read_by_question():
    text = write_evidence(research())

    assert text.startswith(
        "### What is the default?\n\n- The default is 40.\n  > The default is 40."
    )
    assert "([News \\*today\\*](https://b.example/post#:~:text=" in text
    assert text.endswith("- Not found: release notes")


def test_the_evidence_as_data_connects_statements_findings_and_pages():
    books = Bibliography()
    books.cite([quote(A, 0)])

    data = evidence_data(research(), books)

    assert json.loads(json.dumps(data)) == data
    statement = data["statements"][0]
    assert (statement["outcome"], statement["section"]) == ("supported", "Summary")
    (found,) = [f for f in data["findings"] if f["id"] in statement["findings"]]
    assert found["quotes"][0]["url"] == A.url
    assert {source["url"]: source["number"] for source in data["sources"]} == {
        A.url: 1,
        B.url: None,
        "https://c.example/": None,
    }
    assert data["sources"][-1]["problem"] == "HTTP 404"
    assert data["questions"][1] == {
        "text": "When?",
        "query": "release",
        "asked_by": "",
        "gap": "release notes",
        "asked_on": None,
    }
    # The sentences next to a quote are kept for a run that builds on this one.
    assert (found["quotes"][0]["before"], found["quotes"][0]["after"]) == (
        "",
        "Higher values are slower.",
    )
    assert found["found_on"] is None
    assert {(source["accessed"], source["reused"]) for source in data["sources"]} == {(None, False)}


def test_the_evidence_says_what_was_read_of_a_paper():
    found = research()
    details = Paper(title="Trial", doi="10.1/x", authors=("Wu, L",), year="2020")
    result = SearchResult("Trial", "https://doi.org/10.1/x", "", paper=details)
    found.sources.append(Source(result, SourceKind.PAPER, ("It fell.",), True, "2027-01-01"))

    data = evidence_data(found, Bibliography())

    assert json.loads(json.dumps(data)) == data
    page_of_guide, paper = data["sources"][1], data["sources"][2]
    assert (page_of_guide["abstract"], page_of_guide["paper"]) == (False, None)
    assert (paper["abstract"], paper["accessed"]) == (True, "2027-01-01")
    assert (paper["paper"]["doi"], paper["paper"]["authors"]) == ("10.1/x", ["Wu, L"])
    assert paper["paper"]["journal"] == ""


def labels_of(*statements: CheckedStatement) -> list[list[str]]:
    """What the evidence says about statements that cite the cards of ``sources``."""
    site = [page(f"https://{name}.a.example/", "It is 40.") for name in ("docs", "www2")]
    forum, blog = (
        Source(SearchResult("T", url, ""), kind, ("It is 40.",))
        for url, kind in (
            ("https://reddit.com/r/x", SourceKind.FORUM),
            ("https://someone.medium.com/x", SourceKind.BLOG),
        )
    )
    sources = [*site, B, forum, blog]
    cards = {n: Card(n, 0, "It is 40.", (quote(s, 0),)) for n, s in enumerate(sources, start=1)}
    found = Research(sources=sources, verification=Verification(list(statements), cards))
    return [one["labels"] for one in evidence_data(found, Bibliography())["statements"]]


@pytest.mark.parametrize(
    ("cards", "labels"),
    [
        ((1,), ["single_source"]),
        ((1, 2), ["single_source"]),  # two pages of one site
        ((1, 3), []),
        ((4,), ["single_source", "forum_or_blog"]),
        ((4, 5), ["forum_or_blog"]),
        ((3, 5), []),
        ((), []),
        ((99,), []),
    ],
)
def test_a_statement_says_if_one_source_or_only_a_forum_stands_behind_it(cards, labels):
    statement = CheckedStatement("It is 40.", Outcome.SUPPORTED, cards, "Key findings")

    assert labels_of(statement) == [labels]


def test_only_the_message_of_a_report_gets_labels():
    sections = ["Zusammenfassung", "Index types", "Key Findings", "Limits"]
    kept = [CheckedStatement("It is 40.", Outcome.SUPPORTED, (1,), name) for name in sections]
    removed = CheckedStatement("It is 41.", Outcome.REMOVED, (1,), "Key Findings")

    # The first section is the summary in every outline, also in another language.
    assert labels_of(*kept, removed) == [["single_source"], [], ["single_source"], [], []]


def test_every_statement_says_who_stands_behind_it():
    data = evidence_data(research(), Bibliography())

    assert [one["origins"] for one in data["statements"]] == [
        ["a.example"],
        ["b.example"],
        ["b.example"],
    ]


def test_cited_pages_come_first_in_the_source_list():
    books = Bibliography()
    books.cite([quote(A, 0)])

    assert [source.url for source in source_list(research(), books)] == [A.url, B.url]


def test_the_methodology_counts_what_happened():
    text = write_methodology(
        research(), models=["m-120b", "m-20b"], search_provider="serper", stage_durations={"a": 2.4}
    )

    assert "- **Models:** `m-120b`, `m-20b`" in text
    assert "- **Web searches:** 2 with serper" in text
    assert "- **Pages:** 2 of 3 could be read" in text
    assert "2 statements compared with their sources: 1 supported, 0 corrected, 1 removed" in text
    assert "- **Not checked:** 1 statement, marked in the report" in text
    assert "1. What is the default? (`default`)" in text


def test_the_methodology_credits_where_papers_come_from():
    found = research()
    assert "papers" not in write_methodology(
        found, models=["m"], search_provider="serper", paper_provider="openalex", stage_durations={}
    )

    found.paper_queries = ["default", "release"]
    for url in ("https://pubmed.ncbi.nlm.nih.gov/1/", "https://doi.org/10.1/x"):
        found.sources.append(
            Source(SearchResult("T", url, ""), SourceKind.PAPER, ("It fell.",), True)
        )
    text = write_methodology(
        found, models=["m"], search_provider="serper", paper_provider="openalex", stage_durations={}
    )

    assert "- **Searches for papers:** 2 with openalex (openalex.org, data under CC0)" in text
    assert (
        "- **Read as an abstract only:** 2 of these pages; PubMed: courtesy of the U.S. National "
        "Library of Medicine" in text
    )


@pytest.mark.parametrize(
    ("language", "tested"),
    [("python", "Its syntax was checked; it was not run."), ("sql", "It was not run.")],
)
def test_a_code_example_says_that_it_was_not_run(language, tested):
    found = research()
    found.example = CodeExample(language, "x = 1", "Sets the default.", (1, 7))

    section = write_example(found, Bibliography())

    assert section.startswith("## Code example\n\nSets the default. [[1]](https://a.example/guide#")
    assert f"```{language}\nx = 1\n```" in section
    assert tested in section


def test_the_example_stands_before_the_limits_at_the_end():
    report = "# T\n\n## Size limits\n\nA.\n\n## Findings\n\nA.\n\n## Limits\n\n- B.\n"

    text = insert_example(report, "## Code example\n\nC.")

    assert text.index("Findings") < text.index("Code example") < text.index("## Limits")
    assert insert_example("# T\n\nA.\n", "## Code example").endswith("A.\n\n## Code example\n")
    assert insert_example(report, "") == report


def test_open_questions_are_what_the_researcher_did_not_find():
    found = research()
    found.gaps = {1: "release [notes](https://evil.example)", 0: "default before 0.5"}

    assert write_open_questions(found) == (
        "## Open questions\n\nThe pages that were read did not answer this:\n\n"
        "- Default before 0.5\n- Release notes"
    )
    found.gaps = {}
    assert write_open_questions(found) == ""


@pytest.mark.parametrize(
    ("line", "shown"),
    [
        ("token = new()  # unique token (E27)", "token = new()  # unique token"),
        ("// SameSite (E2) and Secure (E6, E11) help", "// SameSite and Secure help"),
        ("# Optimal size in bits (m) – from E10", "# Optimal size in bits (m)"),
        ("-- E3: a partial index", "-- a partial index"),
        ("    run()  # (see card E2)", "    run()"),
        # Names and numbers of the code itself, and a number that no card has.
        ("E1 = rows[E2]  # E1 is the first error", "E1 = rows[E2]  # E1 is the first error"),
        ("limit = 1E27", "limit = 1E27"),
        ("# the additive (E951) is a sweetener", "# the additive (E951) is a sweetener"),
    ],
)
def test_the_numbers_of_the_cards_do_not_reach_a_code_example(line, shown):
    assert _clean_comments(line, known=set(range(1, 31))) == shown
