"""What earlier runs found, for a run that builds on it.

There are two ways to build on earlier work. A run can **continue** a finished one: it keeps
all its findings and researches further questions (decision D24). Or it has a **memory**:
each question is offered the few findings of earlier runs that fit it (decision D25).

Both start from the evidence that a finished run stores (:func:`.assembly.evidence_data`).
It holds a finding with its quotes, and no page. So a finding of an earlier run rests on a
:class:`~research_team.retrieval.Source` that has only the quoted sentences and those next to
them, until this run reads the page itself (:func:`settle`).

Everything here is code. No model decides what is taken over, and the Fact-checker checks
every statement that rests on it like any other.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .evidence import Card, Quote
from .retrieval import Source, SourceKind, overlap, rank_texts, source_kind
from .roles import Question
from .search import Paper, SearchResult, normalize_url
from .verification import Outcome

#: Findings of earlier runs that one question is offered at most.
OFFERED_PER_QUESTION = 3
#: Share of the main words of a search that a finding must have to fit its question.
_LEAST_OVERLAP = 0.5
_KINDS = {kind.value: kind for kind in SourceKind}
_CONFIRMED = {Outcome.SUPPORTED.value, Outcome.CORRECTED.value}

#: The words of a quote and their page: the same for every run that quotes them.
Place = tuple[str, str]


@dataclass(frozen=True)
class KnownQuote:
    """Words that an earlier run copied from a page."""

    url: str
    title: str
    kind: str
    published: str | None
    #: The search that found the page.
    query: str
    #: Day on which the page was read.
    accessed: str
    text: str
    #: The sentences next to the quote: they can limit what it says.
    before: str = ""
    after: str = ""
    #: Whether it is from the abstract of a paper, and what is known about that paper.
    abstract: bool = False
    paper: dict[str, Any] | None = None

    @property
    def place(self) -> Place:
        return normalize_url(self.url), self.text

    def quote(self) -> Quote:
        page = SearchResult(
            self.title,
            self.url,
            "",
            published=self.published,
            query=self.query,
            paper=Paper.from_dict(self.paper),
        )
        source = Source(
            page,
            _KINDS.get(self.kind) or source_kind(self.url),
            tuple(filter(None, (self.before, self.text, self.after))),
            abstract=self.abstract,
            accessed=self.accessed,
            kept=True,
        )
        start = 1 if self.before else 0
        return Quote(source, start, start + 1, self.text)


@dataclass(frozen=True)
class KnownFinding:
    """A finding in the evidence of an earlier run. It holds plain values, for the journal."""

    statement: str
    found_on: str
    #: The question that it answered then.
    question: str
    quotes: tuple[KnownQuote, ...]

    @classmethod
    def restore(cls, kept: Mapping[str, Any]) -> KnownFinding:
        """The way back from :func:`dataclasses.asdict` and JSON."""
        return cls(**{**kept, "quotes": tuple(KnownQuote(**quote) for quote in kept["quotes"])})

    @property
    def accessed(self) -> str:
        return min(quote.accessed for quote in self.quotes)

    @property
    def text(self) -> str:
        """Everything that says what it is about."""
        words = (word for quote in self.quotes for word in (quote.title, quote.text))
        return " ".join((self.statement, self.question, *words))

    def card(self, number: int, question: int) -> Card:
        quotes = tuple(quote.quote() for quote in self.quotes)
        return Card(number, question, self.statement, quotes, self.found_on)


def _findings(
    evidence: Mapping[str, Any], day: str
) -> Iterator[tuple[int, int | None, KnownFinding]]:
    """Each finding with its number and the position of its question, if it has one."""
    pages = {normalize_url(page["url"]): page for page in evidence["sources"]}
    questions = evidence["questions"]
    for finding in evidence["findings"]:
        place = finding["question"]
        asked = questions[place] if place is not None else {"text": "", "query": ""}
        quotes = []
        for quote in finding["quotes"]:
            page = pages.get(normalize_url(quote["url"]), {})
            quotes.append(
                KnownQuote(
                    url=quote["url"],
                    title=page.get("title") or quote["url"],
                    kind=page.get("kind") or "",
                    published=page.get("published"),
                    query=asked["query"],
                    accessed=page.get("accessed") or day,
                    text=quote["text"],
                    before=quote.get("before", ""),
                    after=quote.get("after", ""),
                    abstract=bool(page.get("abstract")),
                    paper=page.get("paper"),
                )
            )
        if quotes:
            found_on = finding.get("found_on") or day
            known = KnownFinding(finding["statement"], found_on, asked["text"], tuple(quotes))
            yield finding["id"], place, known


def _verdicts(evidence: Mapping[str, Any]) -> tuple[set[int], set[int]]:
    """The findings behind a confirmed statement, and those behind one that was not."""
    confirmed: set[int] = set()
    doubted: set[int] = set()
    for statement in evidence["statements"]:
        good = statement["outcome"] in _CONFIRMED
        (confirmed if good else doubted).update(statement["findings"])
    return confirmed, doubted


# --------------------------------------------------------------------------- #
# Continuing a run
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class EarlierRun:
    """The finished run that a new one continues."""

    topic: str
    #: Day on which it finished.
    day: str
    questions: tuple[Question, ...]
    #: Its findings under their old numbers, those whose words confirmed a statement first.
    cards: tuple[Card, ...]
    #: What its pages did not answer, by the position of the question.
    gaps: Mapping[int, str]

    @classmethod
    def of(cls, topic: str, day: str, evidence: Mapping[str, Any]) -> EarlierRun:
        questions = evidence["questions"]
        confirmed, _ = _verdicts(evidence)
        found = list(_findings(evidence, day))
        asked = [(at, known) for _, at, known in found if at is not None]
        quoted = {quote.place for _, known in asked for quote in known.quotes}
        # What a correction found has no question of its own. It goes to the one whose
        # findings are from the same page, unless it only repeats the words of a finding.
        of_page = {quote.place[0]: at for at, known in reversed(asked) for quote in known.quotes}
        cards = [
            known.card(number, of_page.get(known.quotes[0].place[0], 0) if at is None else at)
            for number, at, known in found
            if at is not None or not {quote.place for quote in known.quotes} <= quoted
        ]
        sure = {
            quote.place
            for number, _, known in found
            if number in confirmed
            for quote in known.quotes
        }
        return cls(
            topic,
            day,
            tuple(
                Question(
                    one["text"],
                    one["query"],
                    one.get("asked_by", ""),
                    one.get("asked_on") or day,
                )
                for one in questions
            ),
            tuple(sorted(cards, key=lambda card: not places_of(card) <= sure)),
            {place: one["gap"] for place, one in enumerate(questions) if one["gap"]},
        )

    def open_gaps(self, asked: Sequence[Question], gaps: Iterable[str]) -> dict[int, str]:
        """What stays open of it, next to the questions and the gaps of the run after it.

        What one of those takes up is answered there, or it is open there.
        """
        new = [*(f"{question.text} {question.query}" for question in asked), *gaps]
        return {
            place: gap
            for place, gap in self.gaps.items()
            if all(overlap(gap, text) < 1 for text in new)
        }


# --------------------------------------------------------------------------- #
# Memory
# --------------------------------------------------------------------------- #
def reusable_findings(evidence: Mapping[str, Any], day: str, *, since: str) -> list[KnownFinding]:
    """The findings of a run that later ones may be offered.

    One doubt is enough to leave a finding out: it has to stand behind a statement that the
    Fact-checker confirmed, and behind none that was removed or not checked. ``since`` limits
    the age by the day on which its page was last read, whatever run it was copied through.
    """
    confirmed, doubted = _verdicts(evidence)
    return [
        known
        for number, _, known in _findings(evidence, day)
        if number in confirmed - doubted and known.accessed >= since
    ]


def recall(
    question: Question, memory: Sequence[KnownFinding], *, known: set[Place]
) -> list[KnownFinding]:
    """The findings that fit a question, best first; none whose quotes are in ``known``.

    Half of the main words of the search have to be in a finding. Without that, the best of
    many unrelated findings would be offered because it is the best.
    """
    chosen: list[KnownFinding] = []
    taken = set(known)
    for position in rank_texts(
        f"{question.text} {question.query}", [finding.text for finding in memory]
    ):
        finding = memory[position]
        places = {quote.place for quote in finding.quotes}
        if places <= taken or overlap(question.query, finding.text) < _LEAST_OVERLAP:
            continue
        taken |= places
        chosen.append(finding)
        if len(chosen) == OFFERED_PER_QUESTION:
            break
    return chosen


# --------------------------------------------------------------------------- #
# Old findings next to new ones
# --------------------------------------------------------------------------- #
def places_of(card: Card) -> set[Place]:
    return {(normalize_url(quote.source.url), quote.text) for quote in card.quotes}


def _look_up(quote: Quote, page: Source) -> Quote | None:
    """A quote on its page as this run read it; ``None`` if the words are gone."""
    for start, sentence in enumerate(page.sentences):
        end, words = start + 1, sentence
        while len(words) < len(quote.text) and quote.text.startswith(words):
            if end == len(page.sentences):
                break
            words, end = f"{words} {page.sentences[end]}", end + 1
        if words == quote.text:
            return Quote(page, start, end, quote.text)
    # The words are there, and only the sentences are split in another way.
    return quote if quote.text in " ".join(page.sentences) else None


def settle(old: Sequence[Card], new: Sequence[Card], read: Iterable[Source]) -> list[Card]:
    """The findings of earlier runs that hold next to what this run has read and found.

    Where this run has read a page again, the page decides: a finding goes if its words are no
    longer there, and otherwise it rests on the page as it is now. A finding that the
    Researcher made again for the same question is not needed twice.
    """
    pages = {normalize_url(source.url): source for source in read}
    again: dict[int, set[tuple[str, int]]] = {}
    for card in new:
        again.setdefault(card.question, set()).update(_sentences(card))
    kept: list[Card] = []
    for card in old:
        quotes: list[Quote] = []
        for quote in card.quotes:
            page = pages.get(normalize_url(quote.source.url))
            found = _look_up(quote, page) if page else quote
            if found:
                quotes.append(found)
        if len(quotes) < len(card.quotes):
            continue
        moved = Card(card.number, card.question, card.statement, tuple(quotes), card.found_on)
        if moved.unseen_since or not _sentences(moved) <= again.get(card.question, set()):
            kept.append(moved)
    return kept


def _sentences(card: Card) -> set[tuple[str, int]]:
    return {
        (normalize_url(quote.source.url), place)
        for quote in card.quotes
        for place in range(quote.start, quote.end)
    }
