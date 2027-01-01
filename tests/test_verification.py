"""Tests for the check of a draft and its one repair pass (scripted models)."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from research_team.draft import Draft
from research_team.evidence import Card, Quote
from research_team.retrieval import PassageIndex, Source, SourceKind
from research_team.roles import CheckItem, CheckResult, Correction, RepairItem
from research_team.search import SearchResult
from research_team.verification import CHECK_BATCH, Outcome, Verification, verify_draft

PAGE = Source(
    SearchResult(title="Guide", url="https://a.example/", snippet=""),
    SourceKind.DOCUMENTATION,
    (
        "The default of ef_search is 40.",
        "Higher values are slower.",
        "The index needs no training data.",
        "It was released in 2023.",
    ),
)


def card(number: int, place: int) -> Card:
    text = PAGE.sentences[place]
    return Card(number, 0, text, (Quote(PAGE, place, place + 1, text),))


CARDS = (card(1, 0), card(2, 1))


class Checker:
    """Accepts statements that stand word for word in their evidence."""

    def __init__(self, silent: bool = False) -> None:
        self.batches: list[list[CheckItem]] = []
        self.silent = silent

    def __call__(self, items: Sequence[CheckItem]) -> list[CheckResult | None]:
        self.batches.append(list(items))
        if self.silent:
            return [None] * len(items)
        return [
            CheckResult(True)
            if item.statement in item.sheet.text
            else CheckResult(False, "says more")
            for item in items
        ]


class Editor:
    """Answers with the sentence of its sheet that holds the wanted words."""

    def __init__(self, *wanted: str | None) -> None:
        self.wanted = list(wanted)
        self.items: list[RepairItem] = []

    def __call__(self, items: Sequence[RepairItem]) -> list[Correction | None]:
        self.items += items
        answers: list[Correction | None] = []
        for item in items:
            words = self.wanted.pop(0)
            quotes = item.sheet.quotes(range(1, len(item.sheet) + 1)) if words else ()
            match = [q for q in quotes if words and words in q.text]
            answers.append(Correction(words, tuple(match)) if words else None)
        return answers


def verify(markdown: str, check: Checker, correct: Editor) -> tuple[str, Verification]:
    draft = Draft.parse(markdown)
    result = verify_draft(draft, CARDS, PassageIndex([PAGE]), check=check, correct=correct)
    return draft.render(lambda cards: f"<{','.join(map(str, cards))}>"), result


def test_supported_statements_stay_as_they_are():
    text, result = verify("The default of ef_search is 40 [E1].", Checker(), Editor())

    assert text == "The default of ef_search is 40 <1>.\n"
    assert [s.outcome for s in result.statements] == [Outcome.SUPPORTED]


def test_a_failed_statement_is_corrected_from_the_pages_and_checked_again():
    checker, editor = Checker(), Editor("The index needs no training data.")

    text, result = verify("The index needs lots of training data [E2].", checker, editor)

    assert text == "The index needs no training data <3>.\n"
    (statement,) = result.statements
    assert statement.outcome is Outcome.CORRECTED
    assert statement.before == "The index needs lots of training data."
    assert result.cards[3].quotes[0].source is PAGE
    assert len(checker.batches) == 2
    # The editor sees what was cited and what the pages say about the subject.
    assert "Higher values are slower." in editor.items[0].sheet.text
    assert editor.items[0].problem == "says more"


def test_a_statement_that_fails_twice_is_removed():
    text, result = verify(
        "The default of ef_search is 40 [E1]. It is the best index [E2].",
        Checker(),
        Editor("It is a good index."),
    )

    assert text == "The default of ef_search is 40 <1>.\n"
    assert result.statements[1].outcome is Outcome.REMOVED
    assert result.statements[1].text == "It is the best index."


def test_a_statement_the_editor_gives_up_is_removed():
    text, result = verify("It is the best index [E2].", Checker(), Editor(None))

    assert text == ""
    assert result.count(Outcome.REMOVED) == 1


def test_a_statement_without_a_source_needs_one():
    """What a model knows by heart gets a source from the pages, or it goes."""
    text, result = verify("It was released in 2023.", Checker(), Editor("It was released in 2023."))

    assert text == "It was released in 2023 <3>.\n"
    assert result.statements[0].problem == "it cites no source"


@pytest.mark.parametrize("heading", ["Performance limits", "Limits and open questions"])
def test_no_section_is_exempt(heading):
    """Code writes what stayed open; whatever a model says about it has to have a source."""
    text, result = verify(
        f"Higher values are slower [E2].\n\n## {heading}\n\n- More research is needed.",
        Checker(),
        Editor(None),
    )

    assert text == "Higher values are slower <2>.\n"
    assert result.statements[1].problem == "it cites no source"


def test_cards_that_do_not_exist_are_dropped():
    text, _ = verify("The default of ef_search is 40 [E1][E99].", Checker(), Editor())

    assert text == "The default of ef_search is 40 <1>.\n"


def test_without_a_verdict_a_statement_stays_and_is_marked():
    """A checker that does not answer must not empty the report."""
    text, result = verify("Higher values are slower [E2].", Checker(silent=True), Editor())

    assert text == "Higher values are slower <2>. *(not checked)*\n"
    assert result.statements[0].outcome is Outcome.UNCHECKED


def test_a_wrong_row_of_a_table_is_removed_not_rewritten():
    table = "| A | B |\n| --- | --- |\n| x | wrong [E1] |\n| y | wrong [E2] |"
    editor = Editor()

    text, result = verify(f"Higher values are slower [E2].\n\n{table}", Checker(), editor)

    assert text == "Higher values are slower <2>.\n"
    assert result.count(Outcome.REMOVED) == 2
    assert editor.items == []


def test_long_reports_are_checked_in_parts():
    checker = Checker()

    verify("\n".join(["- Higher values are slower [E2]."] * (CHECK_BATCH + 1)), checker, Editor())

    assert [len(batch) for batch in checker.batches] == [CHECK_BATCH, 1]


def test_the_checker_sees_the_sentences_around_a_quote():
    """A page can take back in the next sentence what it says in this one."""
    checker = Checker()

    verify("Higher values are slower [E2].", checker, Editor())

    assert checker.batches[0][0].sheet.text == (
        '<source title="Guide" type="documentation">\n'
        "[1] The default of ef_search is 40.\n"
        "[2] Higher values are slower.\n"
        "[3] The index needs no training data.\n"
        "</source>"
    )
