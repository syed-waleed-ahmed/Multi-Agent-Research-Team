"""Evidence cards: a statement, and the sentences on a page that it rests on.

Models are bad at copying text and worse at addresses. So they get numbered sentences
and answer with numbers; everything a reader can check (the quote, its page, its place
on the page) is looked up here. A number that was not on the sheet counts for nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .retrieval import Passage, Source
from .search import clean_text

_MAX_QUOTE_SENTENCES = 4
_MAX_STATEMENT_CHARS = 400
# The tags of the prompts, and the marks that some models take for the start of a message.
_TAGS = re.compile(
    r"</?\s*(?:source|sources|question|evidence|statement|topic|user_instructions)\b[^>]*>"
    r"|<\|[^<>|]{0,40}\|>",
    re.I,
)


@dataclass(frozen=True)
class Quote:
    """Consecutive sentences of a source, word for word."""

    source: Source
    start: int
    #: Position after the last sentence.
    end: int
    text: str


@dataclass(frozen=True)
class Card:
    """One finding and the quotes behind it."""

    number: int
    #: Position of the question it answers.
    question: int
    statement: str
    quotes: tuple[Quote, ...]
    #: Day on which an earlier run found it; empty if this run did.
    found_on: str = ""

    @property
    def unseen_since(self) -> str:
        """The day since which nobody looked at its pages; empty if this run read them."""
        return min((s.accessed for s in self.sources if s.kept), default="")

    @property
    def sources(self) -> tuple[Source, ...]:
        return tuple(dict.fromkeys(quote.source for quote in self.quotes))


def as_data(text: str) -> str:
    """Text from the web without anything that could close the block it is shown in."""
    while _TAGS.search(text):  # again, because a removal can put a new tag together
        text = _TAGS.sub("", text)
    return text


class Sheet:
    """Numbered sentences for one request, and the way back from the numbers."""

    def __init__(self, passages: Sequence[Passage]) -> None:
        self._places: list[tuple[Source, int]] = []
        lines: list[str] = []
        last: Source | None = None
        for passage in passages:
            source = passage.source
            if source is not last:
                if last is not None:
                    lines.append("</source>")
                lines.append(_source_line(source))
            else:
                lines.append("...")
            last = source
            for offset, sentence in enumerate(passage.sentences):
                self._places.append((source, passage.start + offset))
                lines.append(f"[{len(self._places)}] {as_data(sentence)}")
        if last is not None:
            lines.append("</source>")
        self.text = "\n".join(lines)

    def __len__(self) -> int:
        return len(self._places)

    def quotes(self, numbers: Iterable[int]) -> tuple[Quote, ...]:
        """The sentences behind the numbers; neighbours on a page become one quote."""
        known = sorted({number for number in numbers if 1 <= number <= len(self._places)})
        runs: list[tuple[Source, int, int]] = []
        for number in known[:_MAX_QUOTE_SENTENCES]:
            source, position = self._places[number - 1]
            if runs and runs[-1][0] is source and runs[-1][2] == position:
                runs[-1] = (source, runs[-1][1], position + 1)
            else:
                runs.append((source, position, position + 1))
        return tuple(
            Quote(source, start, end, " ".join(source.sentences[start:end]))
            for source, start, end in runs
        )


def _source_line(source: Source) -> str:
    title = clean_text(as_data(source.title), 120).replace('"', "'")
    date = f' date="{source.result.published}"' if source.result.published else ""
    return f'<source title="{title}" type="{source.kind.value}"{date}>'


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")
_NUMBER_WORDS = {
    word: str(number)
    for number, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    )
}


def figures(text: str) -> set[str]:
    """The numbers in a text, written one way: ``1,795`` and ``1795`` are the same."""
    found = {re.sub(r",(?=\d{3}\b)", "", match) for match in _FIGURE.findall(text)}
    words = {_NUMBER_WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in _NUMBER_WORDS}
    return found | words


def unsupported_figures(statement: str, quotes: Sequence[Quote]) -> set[str]:
    """Figures of a statement that stand neither in its quotes nor in their titles."""
    backing = " ".join(f"{quote.text} {quote.source.title}" for quote in quotes)
    return {f for f in _only_digits(statement) if f not in figures(backing)}


def _only_digits(text: str) -> set[str]:
    return {re.sub(r",(?=\d{3}\b)", "", match) for match in _FIGURE.findall(text)}


def make_card(
    number: int, question: int, statement: str, numbers: Iterable[int], sheet: Sheet
) -> Card | None:
    """A card, or ``None`` when no number leads to a sentence.

    A statement with a figure that its own evidence does not show is replaced by the
    words of the page: the figure is either wrong or from somewhere else.
    """
    quotes = sheet.quotes(numbers)
    statement = clean_text(as_data(statement), _MAX_STATEMENT_CHARS)
    if not quotes or not statement:
        return None
    if unsupported_figures(statement, quotes):
        statement = clean_text(quotes[0].text, _MAX_STATEMENT_CHARS)
    return Card(number, question, statement, quotes)
