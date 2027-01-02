"""Tests for the cited pages as BibTeX."""

from __future__ import annotations

import re
from typing import Any

import pytest

from research_team.bibtex import entry_key, write_bibtex
from research_team.search import Paper

PAPER = Paper(
    title="Effect of exemplin on resting pulse",
    doi="10.1000/ex_2019(3)",
    authors=("de la Cruz, Ana M", "B Okafor"),
    groups=("Exemplin Study Group",),
    year="2019",
    journal="Heart & Examples",
    volume="12",
    issue="3",
    pages="854-865",
)


def page(url: str = "https://docs.example.org/guide", **more: Any) -> dict[str, Any]:
    return {"number": 1, "url": url, "title": "Guide", "published": None, **more}


def written(**more: Any) -> str:
    return write_bibtex([page(**more)], accessed="2027-01-02")


def test_a_paper_is_an_article_with_what_is_known_about_it():
    url = "https://pubmed.ncbi.nlm.nih.gov/1234567/"

    assert write_bibtex(
        [page(url, title="Effect of ex... - PubMed", paper=PAPER.to_dict(), accessed="2027-01-01")],
        accessed="2027-01-02",
    ) == (
        f"@article{{{entry_key(url)},\n"
        "  author = {de la Cruz, Ana M and B Okafor and {Exemplin Study Group}},\n"
        "  title = {{Effect of exemplin on resting pulse}},\n"
        "  journal = {Heart \\& Examples},\n"
        "  year = {2019},\n"
        "  volume = {12},\n"
        "  number = {3},\n"
        "  pages = {854--865},\n"
        "  doi = {10.1000/ex_2019(3)},\n"
        "  url = {https://pubmed.ncbi.nlm.nih.gov/1234567/},\n"
        "  urldate = {2027-01-01},\n"
        "}\n"
    )


def test_a_page_has_no_field_that_nobody_stated():
    assert written() == (
        f"@misc{{{entry_key(page()['url'])},\n"
        "  title = {{Guide}},\n"
        "  url = {https://docs.example.org/guide},\n"
        "  urldate = {2027-01-02},\n"
        "}\n"
    )


@pytest.mark.parametrize("missing", ["journal", "year"])
def test_a_paper_without_what_an_article_needs_is_not_called_one(missing):
    text = written(paper={**PAPER.to_dict(), missing: ""})

    assert text.startswith("@misc{")
    assert "doi = {10.1000/ex_2019(3)}" in text


def test_an_article_whose_authors_nobody_stated_has_no_author():
    text = written(paper={**PAPER.to_dict(), "authors": [], "groups": []})

    assert text.startswith("@article{")
    assert "author" not in text


@pytest.mark.parametrize(
    ("published", "year"),
    [
        ("2026-03-01", "2026"),
        ("Jan 5, 2024", "2024"),
        ("3 days ago", None),
        ("12024", None),
        (None, None),
    ],
)
def test_the_year_of_a_page_comes_from_its_date(published, year):
    found = re.search(r"year = \{(.*?)\}", written(published=published))

    assert (found.group(1) if found else None) == year


def test_signs_with_a_meaning_are_escaped_in_text():
    text = written(title="50% of C# & R_x {a \\b} ~x^2 $5\n  costs")

    assert (
        "title = {{50\\% of C\\# \\& R\\_x \\textbraceleft{}a \\textbackslash{}b"
        "\\textbraceright{} \\textasciitilde{}x\\textasciicircum{}2 \\$5 costs}}" in text
    )


def test_an_address_stays_as_it_is_and_cannot_end_its_field():
    url = "https://a.example/x_y%20z?a=1&b=#}, note = {evil} \\"

    (line,) = [line for line in written(url=url).splitlines() if line.startswith("  url =")]

    assert line == (
        "  url = {https://a.example/x_y%20z?a=1&b=#%7D,%20note%20=%20%7Bevil%7D%20%5C},"
    )


@pytest.mark.parametrize("title", ["a } b", "{{{", "\\}", "}@misc{x, title={"])
def test_no_title_can_break_the_file(title):
    text = written(title=title)

    depth = 0
    for sign in text:
        depth += {"{": 1, "}": -1}.get(sign, 0)
        assert depth >= 0
    assert depth == 0
    assert len(re.findall(r"^@", text, re.M)) == 1


def test_names_with_a_meaning_for_bibtex_are_protected():
    authors = ["Smith and Sons", "Doe, Jane", "Lee, A, MD", "Anders Sandberg", "others"]

    text = written(paper={**PAPER.to_dict(), "authors": authors})

    assert (
        "author = {{Smith and Sons} and Doe, Jane and {Lee, A, MD} and Anders Sandberg and "
        "{Exemplin Study Group} and others}" in text
    )


def test_the_key_depends_on_the_address_alone():
    key = entry_key("https://docs.example.org/guide")

    assert re.fullmatch(r"example-[0-9a-f]{8}", key)
    assert entry_key("http://www.docs.example.org/guide/?utm_source=x") == key
    assert entry_key("https://docs.example.org/other") != key
    assert re.fullmatch(r"page-[0-9a-f]{8}", entry_key("https://例え.example/"))
    assert re.fullmatch(r"[a-z0-9]+-[0-9a-f]{8}", entry_key("https://bücher.de/"))


def test_entries_keep_the_order_of_the_report():
    text = write_bibtex([page("https://b.example/"), page("https://a.example/")], accessed="x")

    assert text.index("b.example") < text.index("a.example")
    assert write_bibtex([], accessed="x").startswith("%")
