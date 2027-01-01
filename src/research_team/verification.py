"""The check of a draft: every statement against the sentences it cites, and one repair.

The Fact-checker sees a statement and the words behind its cards, nothing else of the
report. What it does not accept gets one chance: the closest sentences of all pages that
were read are looked up, the Writer corrects the statement from them, and the
Fact-checker judges again. A statement that fails twice is removed. So a sentence in the
finished report has a card that an independent request confirmed, or it is marked as
unchecked because no check was possible.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TypeVar

from .draft import Draft, Statement
from .evidence import Card, Quote, Sheet
from .logging_config import get_logger
from .retrieval import Passage, PassageIndex, Source
from .roles import CheckItem, CheckResult, Correction, RepairItem

log = get_logger("verification")

#: Mark of a statement for which the Fact-checker gave no verdict.
NOT_CHECKED = "*(not checked)*"
CHECK_BATCH = 8
REPAIR_BATCH = 6
#: What one report may cost. A report has about 30 statements; these stop a runaway one.
MAX_CHECKED = 80
MAX_CORRECTED = 18
_REPAIR_CHARS = 1_500
# What is not known has no source. Statements in such a section may stand without one.
_OPEN_SECTION = re.compile(r"limit|open question|unknown|uncertain|gap", re.I)

Check = Callable[[Sequence[CheckItem]], "list[CheckResult | None]"]
Correct = Callable[[Sequence[RepairItem]], "list[Correction | None]"]
_Item = TypeVar("_Item")


class Outcome(str, Enum):
    #: The Fact-checker confirmed it at the first look.
    SUPPORTED = "supported"
    #: It was corrected, and the Fact-checker confirmed the new wording.
    CORRECTED = "corrected"
    #: The Fact-checker gave no verdict.
    UNCHECKED = "unchecked"
    #: Not confirmed, and no longer in the report.
    REMOVED = "removed"


@dataclass(frozen=True)
class CheckedStatement:
    """What happened to one statement of the draft."""

    text: str
    outcome: Outcome
    cards: tuple[int, ...] = ()
    #: The heading it stands under.
    section: str = ""
    #: The wording before the correction.
    before: str = ""
    problem: str = ""


@dataclass
class Verification:
    statements: list[CheckedStatement] = field(default_factory=list)
    #: Every card, with those that a correction added.
    cards: dict[int, Card] = field(default_factory=dict)

    def count(self, outcome: Outcome) -> int:
        return sum(statement.outcome is outcome for statement in self.statements)


@dataclass
class _Case:
    statement: Statement
    text: str
    problem: str = ""
    outcome: Outcome = Outcome.UNCHECKED
    before: str = ""


def verify_draft(
    draft: Draft,
    cards: Sequence[Card],
    index: PassageIndex,
    *,
    check: Check,
    correct: Correct,
) -> Verification:
    """Check the draft and change it in place."""
    known = {card.number: card for card in cards}
    cases: list[_Case] = []
    for statement in draft.statements:
        cited = tuple(number for number in statement.cards if number in known)
        if cited != statement.cards:
            statement.cite(cited)
        if cited or not _OPEN_SECTION.search(statement.section):
            cases.append(_Case(statement, statement.text))

    cited_cases = [case for case in cases if case.statement.cards][:MAX_CHECKED]
    for case, result in zip(cited_cases, _check(cited_cases, known, check), strict=True):
        if result is not None:
            case.problem = result.problem
            case.outcome = Outcome.SUPPORTED if result.supported else Outcome.REMOVED
    for case in cases:
        if not case.statement.cards:
            case.problem, case.outcome = "it cites no source", Outcome.REMOVED

    failed = [case for case in cases if case.outcome is Outcome.REMOVED]
    # A cell has no room for a sentence: it is right or it goes.
    repairable = [case for case in failed if not case.statement.is_cell][:MAX_CORRECTED]
    corrected = _correct(repairable, known, index, correct)
    for case, result in zip(corrected, _check(corrected, known, check), strict=True):
        if result is not None and result.supported:
            case.outcome = Outcome.CORRECTED
    for case in failed:
        if case.outcome is Outcome.REMOVED:
            case.statement.remove()
            log.info("Removed from the report: %s (%s)", case.text, case.problem)
    for case in cases:
        if case.outcome is Outcome.UNCHECKED:
            case.statement.note = NOT_CHECKED
    return Verification(
        [
            CheckedStatement(
                case.text if case.outcome is Outcome.REMOVED else case.statement.text,
                case.outcome,
                case.statement.cards,
                case.statement.section,
                case.before if case.outcome is Outcome.CORRECTED else "",
                case.problem,
            )
            for case in cases
        ],
        known,
    )


def _batches(items: Sequence[_Item], size: int) -> Iterator[Sequence[_Item]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _check(
    cases: Sequence[_Case], cards: dict[int, Card], check: Check
) -> list[CheckResult | None]:
    results: list[CheckResult | None] = []
    for batch in _batches(cases, CHECK_BATCH):
        results += check(
            [
                CheckItem(case.statement.text, _evidence([cards[n] for n in case.statement.cards]))
                for case in batch
            ]
        )
    return results


def _correct(
    cases: Sequence[_Case], cards: dict[int, Card], index: PassageIndex, correct: Correct
) -> list[_Case]:
    """Give the cases new wordings and cards; returns those that got one."""
    changed: list[_Case] = []
    for batch in _batches(cases, REPAIR_BATCH):
        items = [
            RepairItem(
                case.text,
                case.problem,
                Sheet(_candidates(case, [cards[n] for n in case.statement.cards], index)),
            )
            for case in batch
        ]
        for case, correction in zip(batch, correct(items), strict=True):
            if correction is None:
                continue
            number = max(cards, default=0) + 1
            cards[number] = Card(number, -1, correction.statement, correction.quotes)
            case.before = case.text
            case.statement.rewrite(correction.statement, (number,))
            changed.append(case)
    return changed


def _candidates(case: _Case, own: Sequence[Card], index: PassageIndex) -> list[Passage]:
    """The sentences a correction may use: those it cited, and the closest on all pages."""
    found = index.select(case.text, max_chars=_REPAIR_CHARS, again=True)
    shown = {
        (id(passage.source), passage.start + offset)
        for passage in found
        for offset in range(len(passage.sentences))
    }
    cited = [
        Passage(quote.source, quote.start, _sentences(quote))
        for card in own
        for quote in card.quotes
        if not all((id(quote.source), place) in shown for place in range(quote.start, quote.end))
    ]
    return [*cited, *found]


def _sentences(quote: Quote) -> tuple[str, ...]:
    return quote.source.sentences[quote.start : quote.end]


def _evidence(cards: Sequence[Card]) -> Sheet:
    """The quotes of the cards, each with the sentence before and after it.

    The neighbours can limit what the quote says ("but not since version 3.11").
    """
    places: dict[int, tuple[Source, set[int]]] = {}
    for card in cards:
        for quote in card.quotes:
            around = range(quote.start - 1, quote.end + 1)
            places.setdefault(id(quote.source), (quote.source, set()))[1].update(around)
    passages: list[Passage] = []
    for source, wanted in places.values():
        run: list[int] = []
        for place in [*sorted(wanted & set(range(len(source.sentences)))), -1]:
            if run and place != run[-1] + 1:
                passages.append(Passage(source, run[0], source.sentences[run[0] : run[-1] + 1]))
                run = []
            run.append(place)
    return Sheet(passages)
