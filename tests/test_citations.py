"""Tests for linking a report's numbered citations and for adding missing ones."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

import pytest

from research_team.citations import add_missing_citations, finish_report, link_source_numbers
from research_team.exceptions import RateLimitExceededError, WorkflowCancelledError
from research_team.search import SearchResult

SOURCES = [
    SearchResult("PostgreSQL vs SQLite | Better Stack", "https://betterstack.example/pg", "s"),
    SearchResult("SQLite for side projects", "https://substack.example/sqlite", "s"),
    SearchResult("Migrate chat storage", "https://github.example/issues/55", "s"),
]
ONE, TWO, THREE = (f"[[{n}]]({source.url})" for n, source in enumerate(SOURCES, start=1))


# --------------------------------------------------------------------------- #
# The reference list
# --------------------------------------------------------------------------- #
def _finished(report: str, max_chars: int = 10_000) -> str:
    return finish_report(report, SOURCES, max_chars)[0]


def test_the_reference_list_names_the_cited_sources_in_order():
    report = f"# T\n\nA fact {THREE}. Another {ONE} {THREE}."

    assert _finished(report) == (
        f"{report}\n\n## References\n\n"
        f"- {ONE} PostgreSQL vs SQLite | Better Stack\n- {THREE} Migrate chat storage"
    )


@pytest.mark.parametrize(
    "heading",
    ["## References", "## 7. References", "### Sources", "## **References**", "# Works cited:"]
    + ["## Sources and references", "## References & Further Reading"],
)
def test_a_list_the_model_wrote_is_replaced(heading):
    report = f"# T\n\nA fact {TWO}.\n\n{heading}\n\n1. An invented title, {SOURCES[1].url}\n"

    finished = _finished(report)

    assert "invented" not in finished
    assert finished.endswith(f"## References\n\n- {TWO} SQLite for side projects")


def test_only_the_list_is_replaced():
    report = (
        f"# T\n\n## Sources of error\nDrift {ONE}.\n\n## References\n- [1] Invented\n\n"
        "### Papers\n- More\n\n## Appendix\nKept.\n\n```md\n## References\nIn code.\n```"
    )

    finished = _finished(report)

    assert "Drift" in finished and "Kept." in finished and "In code." in finished
    assert "Invented" not in finished and "More" not in finished


def test_a_link_with_words_is_listed_without_a_number():
    finished = _finished(f"See [the post]({SOURCES[1].url}).")

    assert finished.endswith(f"- [SQLite for side projects]({SOURCES[1].url})")


def test_a_report_that_cites_no_source_gets_no_list():
    assert _finished("A fact. [x](https://invented.example)\n\n## References\n- [1] One") == (
        "A fact. [x](https://invented.example)"
    )


def test_a_title_cannot_change_the_list():
    odd = [SearchResult("[a](https://evil.example) __init__ <b>*x*", "https://ok.example/p", "s")]

    finished, _ = finish_report("A fact [[1]](https://ok.example/p).", odd, 10_000)

    assert finished.endswith(
        r"- [[1]](https://ok.example/p) \[a\](https://evil.example) \_\_init\_\_ \<b>\*x\*"
    )


def test_a_long_report_keeps_its_reference_list():
    report = f"# T\n\nA fact {ONE}.\n" + "More text here.\n" * 400

    finished, truncated = finish_report(report, SOURCES, 1_000)

    assert truncated
    assert finished.endswith(f"- {ONE} PostgreSQL vs SQLite | Better Stack")


# --------------------------------------------------------------------------- #
# Numbers become links
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("A fact [2].", f"A fact {TWO}."),
        ("A fact.[2]", f"A fact. {TWO}"),
        ("A fact [[2]].", f"A fact {TWO}."),
        ("A fact [1, 3].", f"A fact {ONE} {THREE}."),
        ("A fact [1][3].", f"A fact {ONE} {THREE}."),
        ("A fact [1] [3].", f"A fact {ONE} {THREE}."),
        ("A fact ([2]).", f"A fact ({TWO})."),
        ("According to [2]: a fact.", f"According to {TWO}: a fact."),
        ("- [2] SQLite for side projects", f"- {TWO} SQLite for side projects"),
        (f"One [1] and {TWO}.", f"One {ONE} and {TWO}."),
    ],
)
def test_the_number_of_a_source_becomes_its_link(written, expected):
    assert link_source_numbers(written, SOURCES) == expected


@pytest.mark.parametrize(
    "text",
    [
        "```python\nfirst = [1]\nprint(first, [2])\n```",
        "~~~\n[1]\n~~~",
        "Call `rows[1]` or `[2]`.",
        "The second value, values[1], is used.",
        "No such source [4], [0] or [1, 9].",
        f"Linked already {TWO} and [2](https://other.example/x).",
        "A step [2 minutes].",
        "[1]: https://betterstack.example/pg",
    ],
)
def test_other_brackets_stay_as_they_are(text):
    assert link_source_numbers(text, SOURCES) == text


def test_a_report_with_its_own_numbered_references_keeps_their_meaning():
    report = (
        "# T\n\nGitHub fact [1]. Stack fact [2].\n\n## References\n"
        "- [1] Migrate chat storage — https://github.example/issues/55\n"
        "- [2] PostgreSQL vs SQLite | Better Stack\n"
    )

    linked = link_source_numbers(report, SOURCES)

    assert "GitHub fact [[1]](https://github.example/issues/55)." in linked
    assert "Stack fact [[2]](https://betterstack.example/pg)." in linked


def test_a_plain_numbered_reference_list_does_not_redefine_source_numbers():
    # The body cites sources 2 and 3; the list below only counts its own lines.
    report = (
        "Side fact [2]. GitHub fact [3].\n\n## References\n"
        "1. SQLite for side projects\n2. Migrate chat storage\n"
    )

    linked = link_source_numbers(report, SOURCES)

    assert f"Side fact {TWO}. GitHub fact {THREE}." in linked


# --------------------------------------------------------------------------- #
# Intervals and other brackets that are no citation
# --------------------------------------------------------------------------- #
OWN_LIST = (
    "GitHub fact [1]. Stack fact [2].\n\n## References\n"
    "- [1] Migrate chat storage\n- [2] PostgreSQL vs SQLite | Better Stack\n"
)
OWN_LIST_LINKED = (
    "GitHub fact [[1]](https://github.example/issues/55). "
    "Stack fact [[2]](https://betterstack.example/pg).\n\n## References\n"
    "- [[1]](https://github.example/issues/55) Migrate chat storage\n"
    "- [[2]](https://betterstack.example/pg) PostgreSQL vs SQLite | Better Stack\n"
)


@pytest.mark.parametrize(
    "text",
    [
        "Scores are rescaled to [0, 1].",
        "Scores lie in [0,1].",
        "Percentages lie in [0, 100].",
        "The tensor [[0, 1]] has one row.",
        "Ranks run on a scale of [1, 5].",  # more than the three sources
        "Ranks run on a scale of [1, 3].",
        "Ranks use the Scale from [1, 3].",
        "It holds for x ∈ [1, 3].",
        "Latency stays in the range [1, 3] ms.",
        "Values within the interval [1,3] are valid.",
        "No such source [9].",
        "Written in [2024].",
        "Chapters [1-3] and [1–3].",
        "`[0, 1]`",
        "```\n[0, 1]\n```",
        "The [interval [0, 1]](https://math.example/interval).",
    ],
)
def test_an_interval_changes_neither_itself_nor_the_numbering(text):
    assert link_source_numbers(text, SOURCES) == text
    assert link_source_numbers(f"{text}\n\n{OWN_LIST}", SOURCES) == f"{text}\n\n{OWN_LIST_LINKED}"


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Scores lie in [0, 1] [2].", f"Scores lie in [0, 1] {TWO}."),
        ("Scores lie in [0, 1][2].", f"Scores lie in [0, 1] {TWO}."),
        ("Scores lie in [0, 1] [2][3].", f"Scores lie in [0, 1] {TWO} {THREE}."),
        ("A scale of [1, 3] [2].", f"A scale of [1, 3] {TWO}."),
        ("A fact [2][9].", f"A fact {TWO}[9]."),
        # Only the words that need an interval make one.
        ("The confidence interval [1, 3].", f"The confidence interval {ONE} {THREE}."),
        ("Tested at scale [1, 3].", f"Tested at scale {ONE} {THREE}."),
        ("In the range of 5 to 9 ms [1, 3].", f"In the range of 5 to 9 ms {ONE} {THREE}."),
        ("One of the scales [1].", f"One of the scales {ONE}."),
    ],
)
def test_a_citation_next_to_an_interval_is_still_linked(written, expected):
    assert link_source_numbers(written, SOURCES) == expected


def test_a_reference_list_longer_than_the_sources_keeps_its_numbers():
    entries = [f"- [{n}] Page {n} https://own.example/{n}" for n in range(1, 6)]
    report = "\n".join(["A fact [5]. Values in [0, 1] [4].", "", "## References", *entries])

    linked = link_source_numbers(report, SOURCES)

    assert linked.startswith(
        "A fact [[5]](https://own.example/5). Values in [0, 1] [[4]](https://own.example/4)."
    )


def test_a_reference_list_that_starts_at_zero_keeps_its_numbers():
    report = (
        "Fact [0]. Both [0, 1].\n\n## References\n"
        "- [0] Migrate chat storage\n- [1] SQLite for side projects\n"
    )

    linked = link_source_numbers(report, SOURCES)

    issue, blog = (
        "[[0]](https://github.example/issues/55)",
        "[[1]](https://substack.example/sqlite)",
    )
    assert linked.startswith(f"Fact {issue}. Both {issue} {blog}.")


def test_an_unexplained_number_of_a_source_still_means_the_order_of_the_run():
    # [3] is a source of the run, so the list of two entries only counts its own lines.
    linked = link_source_numbers(f"Side fact [3]. In [0, 1].\n\n{OWN_LIST}", SOURCES)

    assert linked.startswith(
        f"Side fact {THREE}. In [0, 1].\n\nGitHub fact {ONE}. Stack fact {TWO}."
    )


def test_a_number_that_only_the_ignored_list_explains_stays_as_it_is():
    report = f"Side fact [3]. Other [4].\n\n{OWN_LIST}- [4] More https://own.example/4\n"

    assert link_source_numbers(report, SOURCES).startswith(f"Side fact {THREE}. Other [4].")


# --------------------------------------------------------------------------- #
# Missing citations
# --------------------------------------------------------------------------- #
REPORT = """# When to leave SQLite

## Key Findings
- **Concurrency** – SQLite allows only one writer at a time.\x20\x20
- Real projects moved to get proper timestamp types.
- Prefer the simplest thing that works for your team.

```python
print("SQLite allows only one writer at a time")
```

## References
- Better Stack, "PostgreSQL vs SQLite"
"""


class Model:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, messages: list[dict[str, str]]) -> Any:
        self.prompts.append("\n".join(message["content"] for message in messages))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _answer(**sources_by_start: list[Any]) -> str:
    """Statements are numbered in the order they appear in the report."""
    entries = [{"id": int(key[1:]), "sources": value} for key, value in sources_by_start.items()]
    return json.dumps({"citations": entries})


def test_statements_without_a_source_get_the_links_the_model_names():
    model = Model(_answer(s1=[1], s2=[3, 2], s4=[1]))

    cited = add_missing_citations(REPORT, SOURCES, "The notes.", model)

    assert cited.splitlines() == [
        "# When to leave SQLite",
        "",
        "## Key Findings",
        f"- **Concurrency** – SQLite allows only one writer at a time. {ONE}  ",
        f"- Real projects moved to get proper timestamp types. {THREE} {TWO}",
        "- Prefer the simplest thing that works for your team.",
        "",
        "```python",
        'print("SQLite allows only one writer at a time")',
        "```",
        "",
        "## References",
        f'- Better Stack, "PostgreSQL vs SQLite" {ONE}',
    ]
    assert len(model.prompts) == 1
    assert "The notes." in model.prompts[0]
    assert "4: " in model.prompts[0] and "5: " not in model.prompts[0]
    assert "print(" not in model.prompts[0]


@pytest.mark.parametrize(
    ("report", "sources"),
    [
        (f"## Key Findings\n- SQLite allows only one writer at a time {ONE}.\n", SOURCES),
        (REPORT, []),
        ("# Title\n\n```python\nprint(1)\n```\n", SOURCES),
    ],
    ids=["cited already", "nothing retrieved", "no statements"],
)
def test_no_request_is_made_when_there_is_nothing_to_add(report, sources):
    model = Model(_answer(s1=[1]))

    assert add_missing_citations(report, sources, "", model) == report
    assert model.prompts == []


def test_links_that_are_only_in_the_reference_list_are_not_enough():
    report = (
        f"## Key Findings\n- SQLite allows only one writer at a time.\n\n## References\n- {ONE}\n"
    )
    model = Model(_answer(s1=[1]))

    cited = add_missing_citations(report, SOURCES, "", model)

    assert f"one writer at a time. {ONE}\n" in cited


@pytest.mark.parametrize(
    "answer",
    [
        "Sorry, I cannot do that.",
        "",
        None,
        json.dumps({"citations": "none"}),
        json.dumps({"citations": ["1", {"id": "x", "sources": [1]}, {"id": 1, "sources": 2.5}]}),
        _answer(s99=[1], s1=[7, 0, "x", True]),
        _answer(s1=["\u00b9", "1" * 5000]),
        json.dumps({"citations": [{"id": "\u00b2", "sources": [1]}]}),
        RateLimitExceededError("the free quota is used up"),
        ValueError("unexpected"),
    ],
)
def test_the_report_survives_a_useless_answer(answer):
    assert add_missing_citations(REPORT, SOURCES, "", Model(answer)) == REPORT


def test_cancelling_the_run_still_stops_it():
    with pytest.raises(WorkflowCancelledError):
        add_missing_citations(REPORT, SOURCES, "", Model(WorkflowCancelledError("stop")))


def test_the_server_does_not_load_the_code_that_opens_pages():
    """SECURITY.md: the server never opens addresses found in search results."""
    script = (
        "import sys, research_team.crew, research_team.web.app; "
        "print([name for name in ('claims', 'pages') if f'research_team.{name}' in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=120
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"
