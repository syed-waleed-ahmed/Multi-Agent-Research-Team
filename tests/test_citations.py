"""Tests for linking a report's numbered citations and for adding missing ones."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

import pytest

from research_team.citations import add_missing_citations, link_source_numbers
from research_team.exceptions import RateLimitExceededError, WorkflowCancelledError
from research_team.search import SearchResult

SOURCES = [
    SearchResult("PostgreSQL vs SQLite | Better Stack", "https://betterstack.example/pg", "s"),
    SearchResult("SQLite for side projects", "https://substack.example/sqlite", "s"),
    SearchResult("Migrate chat storage", "https://github.example/issues/55", "s"),
]
ONE, TWO, THREE = (f"[[{n}]]({source.url})" for n, source in enumerate(SOURCES, start=1))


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
