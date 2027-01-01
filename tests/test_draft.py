"""Tests for the report as a list of statements with their evidence."""

from __future__ import annotations

import pytest

from research_team.draft import Draft

REPORT = """# WAL mode

## Summary

Readers do not block writers [E1]. There is one writer at a time. [E2][E3] It is the default nowhere.

## Details

- **Checkpoints:** SQLite runs one after 1000 pages [E4]. This can be changed [E5, E6].
- **Limits.** It does not work over a network [E7].

| Mode | Readers | Source |
| --- | --- | --- |
| WAL | not blocked | [E1] |
| Rollback | blocked [E8] | docs |

```python
print("[E1] stays")  # not a citation
```
"""


def statements(markdown: str) -> list[tuple[str, tuple[int, ...]]]:
    return [(s.text, s.cards) for s in Draft.parse(markdown).statements]


def test_every_sentence_knows_its_cards():
    assert statements(REPORT) == [
        ("Readers do not block writers.", (1,)),
        ("There is one writer at a time.", (2, 3)),
        ("It is the default nowhere.", ()),
        ("Checkpoints: SQLite runs one after 1000 pages.", (4,)),
        ("This can be changed.", (5, 6)),
        ("Limits. It does not work over a network.", (7,)),
        ("WAL, Readers: not blocked", (1,)),
        ("Rollback, Readers: blocked", (8,)),
        ("Rollback, Source: docs", (8,)),
    ]


def test_the_report_is_written_back_with_links_in_place_of_the_cards():
    draft = Draft.parse(REPORT)

    text = draft.render(lambda cards: "".join(f"<{card}>" for card in cards))

    assert "Readers do not block writers <1>. There is one writer at a time <2><3>. It is" in text
    assert (
        "- **Checkpoints:** SQLite runs one after 1000 pages <4>. This can be changed <5><6>."
        in text
    )
    assert "| Rollback | blocked <8> | docs <8> |" in text
    assert "| --- | --- | --- |" in text
    assert "print" not in text  # the Writer's code was checked by no one
    assert text.startswith("# WAL mode\n\n## Summary\n\nReaders")


@pytest.mark.parametrize(
    "citation", ["[E3]", "[e3]", "[ E3 ]", "【E3】", "(E3)", "[[E3]]", "[E3†L1-L4]", "**[E3]**"]
)
def test_other_ways_to_write_a_card_are_understood(citation):
    assert statements(f"It is fast {citation}.") == [("It is fast.", (3,))]


def test_ranges_and_lists_of_cards():
    assert statements("It is fast [E3-E5, E9].") == [("It is fast.", (3, 4, 5, 9))]


def test_brackets_that_are_no_cards_stay():
    text = "Use values[0] in the interval [0, 1] for the E2 model."

    assert statements(text) == [(text, ())]


def test_a_statement_can_be_replaced():
    draft = Draft.parse("It is slow [E1]. It is big [E2].")
    draft.statements[0].rewrite("It is fast.", (3,))

    assert draft.render(str) == "It is fast (3,). It is big (2,).\n"


TABLE = """| Aspect | **WAL** | Rollback | Evidence |
| :--- | --- | --- | --- |
| **Files** | two more [E1] | one |  |
| Speed | faster | slower | [E2][E3] |
| Limits | n/a | none [E4] | - |
"""


def test_every_cell_of_a_table_is_a_statement():
    """A row with one good card must not vouch for what stands in its other cells."""
    assert statements(TABLE) == [
        ("Files, WAL: two more", (1,)),
        ("Files, Rollback: one", (1,)),
        ("Speed, WAL: faster", (2, 3)),
        ("Speed, Rollback: slower", (2, 3)),
        ("Limits, Rollback: none", (4,)),
    ]


def test_a_removed_cell_leaves_a_dash_and_an_empty_row_goes():
    draft = Draft.parse(TABLE)
    for statement in draft.statements:
        if statement.text.startswith(("Files, Rollback", "Speed", "Limits")):
            statement.remove()

    assert draft.render(str) == (
        "| Aspect | **WAL** | Rollback |\n| :--- | --- | --- |\n| **Files** | two more (1,) | – |\n"
    )


def test_a_cell_keeps_its_place_when_its_cards_change():
    draft = Draft.parse("| A | B |\n| --- | --- |\n| x [E1] | y. |")
    draft.statements[0].cite((2,))

    assert draft.render(str).splitlines()[-1] == "| x | y (2,). |"


@pytest.mark.parametrize("row", ["| x", "| x | y | z | more |", "||", "| x | a \\| b |"])
def test_uneven_rows_do_no_harm(row):
    text = Draft.parse(f"| A | B |\n| --- | --- |\n{row}\n").render(str)

    assert len({line.replace("\\|", "").count("|") for line in text.splitlines()}) == 1


def test_removed_statements_leave_no_empty_places():
    draft = Draft.parse(
        "# T\n\n## Kept\n\nOne [E1]. Two [E2].\n\n## Empty\n\n- Three [E3].\n\n## Table\n\n"
        "| A |\n| --- |\n| Four [E4] |\n\n## Last\n\nFive."
    )
    for statement in draft.statements:
        if statement.cards and statement.cards[0] in {2, 3, 4}:
            statement.remove()

    assert draft.render(str) == "# T\n\n## Kept\n\nOne (1,).\n\n## Last\n\nFive.\n"


def test_numbered_lists_and_nested_bullets_keep_their_form():
    source = "1. First step [E1].\n2. Second step.\n   - A detail [E2].\n"

    assert Draft.parse(source).render(lambda cards: "*") == (
        "1. First step *.\n2. Second step.\n   - A detail *.\n"
    )


def test_a_statement_knows_the_section_it_stands_in():
    draft = Draft.parse(
        "Intro.\n\n## Limits and open questions\n\n- Unknown.\n\n| A |\n| --- |\n| x |"
    )

    assert [s.section for s in draft.statements] == [
        "",
        "Limits and open questions",
        "Limits and open questions",
    ]


@pytest.mark.parametrize(
    ("written", "rendered"),
    [
        ("See [the fix](https://evil.example/a) now [E1].", "See the fix now <1>."),
        ("![shot](https://evil.example/t.png) Shown [E1].", "shot Shown <1>."),
        ("[![a](https://evil.example/t.png)](https://evil.example) x [E1].", "a x <1>."),
        ("Run [this](javascript:alert(1)) now [E1].", "Run this now <1>."),
        ("Visit https://evil.example/b?x=1. [E1]", "Visit `https://evil.example/b?x=1` <1>."),
        ("Ask www.evil.example, or not [E1].", "Ask `www.evil.example`, or not <1>."),
        ("Mail help@evil.example now [E1].", "Mail `help@evil.example` now <1>."),
        ("Go <https://evil.example> now [E1].", "Go `<https://evil.example>` now <1>."),
        (
            '<img src="https://evil.example/t"> ok [E1].',
            '`<img src="https://evil.example/t">` ok <1>.',
        ),
        ("It is a <dialog> element [E1].", "It is a `<dialog>` element <1>."),
        (
            "The base is `https://api.example.com/v1` [E1].",
            "The base is `https://api.example.com/v1` <1>.",
        ),
        (
            "See https://en.example.org/wiki/Raft_(algorithm) [E1].",
            "See `https://en.example.org/wiki/Raft_(algorithm)` <1>.",
        ),
        ("Latency is < 5 ms and > 1 ms [E1].", "Latency is < 5 ms and > 1 ms <1>."),
    ],
)
def test_only_citations_can_be_clicked(written, rendered):
    """A page can hold an address and a model repeats it; the reader must not land there."""
    draft = Draft.parse(
        f"# A [title](https://evil.example)\n\n{written}\n\n[1]: https://evil.example"
    )

    assert draft.render(lambda cards: "<1>") == f"# A title\n\n{rendered}\n"


def test_links_in_tables_and_corrections_go_too():
    draft = Draft.parse(
        "| [A](https://e.example) | B |\n| --- | --- |\n| x | [y](https://e.example) [E1] |"
    )
    (cell,) = draft.statements
    assert cell.text == "x, B: y"

    cell.rewrite("Look at [z](https://e.example).", (2,))

    assert "e.example" not in draft.render(lambda cards: "")
