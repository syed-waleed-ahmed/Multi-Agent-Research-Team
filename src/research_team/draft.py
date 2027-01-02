"""A report as statements: every sentence together with the evidence cards it cites.

The Writer writes Markdown and cites cards (``[E3]``). To check a report sentence by
sentence, and to replace or remove one of them, the text is taken apart into blocks
and statements here and put together again afterwards.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .text import sentences, without_links

_ONE = r"\s*[Ee]\d{1,3}(?:\s*[-–‑]\s*[Ee]?\d{1,3})?(?:†[^\]】)]{0,20})?\s*"
_CARDS = re.compile(rf"(?:\*\*)?(?:\[\[?|【|\()({_ONE}(?:[,;]{_ONE})*)(?:\]\]?|】|\))(?:\*\*)?")
_RANGE = re.compile(r"[Ee](\d{1,3})(?:\s*[-–‑]\s*[Ee]?(\d{1,3}))?")
#: Cards inside a statement, between control characters that no model output keeps.
_MARK = re.compile(r"\s*\x01([\d,]+)\x01")
_MARKS_AFTER_END = re.compile(r"([.!?][\"'”’)*_]*)((?:\s*\x01[\d,]+\x01)+)(?=\s|$)")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_BULLET = re.compile(r"^(\s*(?:[-*+]|\d{1,3}[.)])\s+)(.*)$")
_HEADING = re.compile(r"^#{1,6}\s")
_FENCE = re.compile(r"^\s*(```|~~~)")
_LINK_DEFINITION = re.compile(r"^\[(?![Ee]\d)[^\]^]+\]:\s*\S")
_RULE_ROW = re.compile(r"^\|?(?:\s*:?-+:?\s*\|)+\s*(?::?-+:?\s*)?$")
#: What a cell says that says nothing.
_EMPTY_CELL = re.compile(
    r"[\s\-–—.]*|n/?a|not (?:stated|specified|applicable|given|mentioned)", re.I
)
_LABEL = re.compile(r"^(?:\*\*|__)[^*_]+(?:\*\*|__)[.:]?$")


def _mark(text: str) -> str:
    def mark(match: re.Match[str]) -> str:
        numbers: list[int] = []
        for first, last in _RANGE.findall(match.group(1)):
            start, end = int(first), int(last or first)
            numbers += range(start, end + 1) if end - start < 10 else [start, end]
        return " \x01" + ",".join(map(str, dict.fromkeys(numbers))) + "\x01"

    marked = without_links(_CARDS.sub(mark, _CONTROL.sub("", text)))
    marked = re.sub(r"\x01\s*[,;]?\s*\x01", ",", marked)  # [E2][E3] is one citation
    # "It is fast. [E1]" cites for the sentence before it.
    return _MARKS_AFTER_END.sub(lambda m: f"{m.group(2)}{m.group(1)}", marked)


@dataclass(eq=False)
class Statement:
    """One sentence, or one cell of a table."""

    marked: str
    #: The heading it stands under.
    section: str = ""
    #: The row and the column, if it is a cell.
    label: str = ""
    removed: bool = False
    #: Written after the citations.
    note: str = ""

    @property
    def cards(self) -> tuple[int, ...]:
        found = [int(n) for group in _MARK.findall(self.marked) for n in group.split(",")]
        return tuple(dict.fromkeys(found))

    @property
    def is_cell(self) -> bool:
        return bool(self.label)

    @property
    def text(self) -> str:
        """The statement alone, without Markdown and citations."""
        text = _plain(self.marked)
        return f"{self.label}: {text}" if self.label else text

    def rewrite(self, text: str, cards: Sequence[int]) -> None:
        self.marked = without_links(_MARK.sub("", _CONTROL.sub("", text))).strip()
        self.cite(cards)

    def cite(self, cards: Sequence[int]) -> None:
        """Let the statement rest on these cards and no others."""
        text = _MARK.sub("", self.marked)
        mark = f" \x01{','.join(map(str, cards))}\x01" if cards else ""
        end = re.search(r"[.!?][\"'”’)*_]*$", text)
        at = end.start() if end else len(text)
        self.marked = f"{text[:at]}{mark}{text[at:]}"

    def remove(self) -> None:
        self.removed = True


@dataclass
class _Block:
    kind: str
    prefix: str = ""
    lines: list[str] = field(default_factory=list)
    statements: list[Statement] = field(default_factory=list)
    #: The cells of a table, row by row; those that state something are also statements.
    rows: list[list[Statement]] = field(default_factory=list)

    @property
    def kept(self) -> list[Statement]:
        return [statement for statement in self.statements if not statement.removed]

    @property
    def empty(self) -> bool:
        return bool(self.statements) and not self.kept


def _plain(marked: str) -> str:
    return " ".join(re.sub(r"\*\*|__|`", "", _MARK.sub("", marked)).split())


def _cells(row: str) -> tuple[str, ...]:
    inner = re.sub(r"^\||(?<!\\)\|$", "", row.strip())
    return tuple(cell.strip() for cell in re.split(r"(?<!\\)\|", inner))


def _read_table(block: _Block) -> None:
    """Take the rows apart: the first cell names the row, every other one is a statement."""
    header, *lines = block.lines
    names = [without_links(name) for name in _cells(_CARDS.sub("", header))]
    width = len(names)
    first = min(1, width - 1)  # the cells of a list in table form have no name before them
    rows = [
        [Statement(without_links(cell)) for cell in (*_cells(_mark(line)), *[""] * width)[:width]]
        for line in lines
        if not _RULE_ROW.match(line)
    ]
    for row in rows:
        cited = tuple(dict.fromkeys(number for cell in row for number in cell.cards))
        for cell in row[first:]:
            if not _says_something(cell):
                cell.cite(())
            elif not cell.cards:  # a card at the end of a row, or in its own column, is for all
                cell.cite(cited)
        if first:
            row[0].cite(())
    # A column that held only citations has nothing left to say.
    used = [c for c in range(width) if c < first or any(_says_something(row[c]) for row in rows)]
    rule = next((line for line in lines if _RULE_ROW.match(line)), "")
    rules = (*(_cells(rule) if rule else ()), *["---"] * width)
    block.lines = [_row([names[c] for c in used]), _row([rules[c] for c in used])]
    block.rows = [[row[c] for c in used] for row in rows]
    for row in rows:
        for column in range(first, width):
            cell = row[column]
            if _says_something(cell):
                parts = (_plain(row[0].marked) if first else "", names[column].strip("*_` "))
                cell.label = ", ".join(part for part in parts if part) or "Table"
                block.statements.append(cell)


def _says_something(cell: Statement) -> bool:
    return not _EMPTY_CELL.fullmatch(_plain(cell.marked))


def _gone(row: Sequence[Statement]) -> bool:
    """Whether a row lost everything it stated."""
    return any(cell.removed for cell in row) and all(
        cell.removed or not cell.is_cell for cell in row
    )


def _row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _split(text: str) -> list[Statement]:
    parts: list[str] = []
    for part in sentences(_mark(text)):
        if parts and _LABEL.match(parts[-1]):  # "**Limits.** It does not ..."
            parts[-1] = f"{parts[-1]} {part}"
        else:
            parts.append(part)
    # Once more for each part: code that a sentence end cuts in two is no longer code, and
    # its other half can be removed.
    return [Statement(without_links(part.strip())) for part in parts]


class Draft:
    """A report that can be checked and changed statement by statement."""

    def __init__(self, blocks: Sequence[_Block]) -> None:
        self._blocks = list(blocks)

    @property
    def statements(self) -> list[Statement]:
        return [statement for block in self._blocks for statement in block.kept]

    @classmethod
    def parse(cls, markdown: str) -> Draft:
        blocks: list[_Block] = []
        fence = ""
        joined = False  # whether the last line can go on in this one
        for line in markdown.splitlines():
            opening = _FENCE.match(line)
            if fence:  # code that no one checked; an example comes from the Coder
                fence = "" if opening and opening.group(1) == fence else fence
                continue
            bullet = _BULLET.match(line)
            stripped = line.strip()
            if opening:
                fence = opening.group(1)
                joined = False
            elif not stripped or _LINK_DEFINITION.match(stripped):
                joined = False
            elif _HEADING.match(stripped):
                blocks.append(
                    _Block("heading", lines=[without_links(_CARDS.sub("", stripped)).strip()])
                )
                joined = False
            elif stripped.startswith("|"):
                if blocks and blocks[-1].kind == "table" and joined:
                    blocks[-1].lines.append(stripped)
                else:
                    blocks.append(_Block("table", lines=[stripped]))
                joined = True
            elif bullet:
                blocks.append(_Block("bullet", bullet.group(1), [bullet.group(2)]))
                joined = True
            elif joined and blocks[-1].kind in {"bullet", "paragraph"}:
                blocks[-1].lines.append(stripped)
            else:
                blocks.append(_Block("paragraph", lines=[stripped]))
                joined = True
        section = ""
        for block in blocks:
            if block.kind == "heading":
                section = block.lines[0].lstrip("# ").strip()
            elif block.kind in {"bullet", "paragraph"}:
                block.statements = _split(" ".join(block.lines))
            elif block.kind == "table":
                _read_table(block)
            for statement in block.statements:
                statement.section = section
        return cls(blocks)

    def render(self, cite: Callable[[tuple[int, ...]], str]) -> str:
        """The report as Markdown; ``cite`` writes the links for a statement's cards."""

        def write(statement: Statement) -> str:
            def link(match: re.Match[str]) -> str:
                links = cite(tuple(int(number) for number in match.group(1).split(",")))
                return f" {links}" if links else ""

            text = _MARK.sub(link, statement.marked)
            return f"{text} {statement.note}" if statement.note else text

        parts: list[tuple[str, str]] = []
        for block in self._without_empty_sections():
            if block.kind == "table":
                rows = [row for row in block.rows if not _gone(row)]
                text = "\n".join(
                    [
                        *block.lines,
                        *(_row([write(c) if not c.removed else "–" for c in row]) for row in rows),
                    ]
                )
            elif block.statements:
                text = block.prefix + " ".join(map(write, block.kept))
            else:
                text = "\n".join(block.lines)
            parts.append((block.kind, text))
        written = ""
        for position, (kind, text) in enumerate(parts):
            same_list = kind == "bullet" and position and parts[position - 1][0] == "bullet"
            written += ("" if not position else "\n" if same_list else "\n\n") + text
        return written + "\n" if written else ""

    def _without_empty_sections(self) -> list[_Block]:
        """The blocks to write: no emptied ones, and no heading that only stood over those."""
        kept: list[_Block] = []
        emptied = False
        for block in [*self._blocks, _Block("heading", lines=["# end"])]:
            if block.kind == "heading":
                level = len(block.lines[0]) - len(block.lines[0].lstrip("#"))
                while emptied and kept and kept[-1].kind == "heading":
                    above = kept[-1].lines[0]
                    if len(above) - len(above.lstrip("#")) < level:
                        break
                    kept.pop()
                emptied = False
            elif block.empty:
                emptied = True
                continue
            kept.append(block)
        return kept[:-1]
