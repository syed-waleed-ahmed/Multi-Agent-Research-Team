"""Words and sentences: the text handling that search, evidence and checks share."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Sequence

# Characters that take no room and show nothing: text for a model that no reader sees, and
# overrides of the writing direction. Joiners stay, because Persian and Hindi are written
# with them, and so do the direction marks of Arabic and Hebrew. Half of a surrogate pair is
# no character at all, and no database takes it.
_INVISIBLE = re.compile(
    r"[\u00ad\u180e\u200b\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb\ud800-\udfff"
    r"\U000e0000-\U000e0fff]"
)


def visible(text: str) -> str:
    """The text without characters that its readers cannot see."""
    return _INVISIBLE.sub("", text)


# The space between two sentences. Chinese and Japanese put none there.
_SENTENCE_GAP = re.compile(
    r"(?:[.!?][\"'”’)*_]*(\s+)(?=[\"'“‘(*_`\[]*[A-Z0-9\x00])|[。！？][”’」』）]*()(?=[^\s。！？”’」』）]))"
)
_ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|vs|etc|cf|approx|no|fig|dr|mr|ms|inc|u\.s)\.\W*$", re.I)
# An abbreviation and the quotation marks after it are shorter than this.
_ABBREVIATION_ROOM = 24

_LIST_NUMBER = re.compile(r"\(?\d{1,3}[.)]")

# Chinese and Japanese put no spaces between words, so each of their characters is a word.
_CJK = r"\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
# A superscript is a footnote mark, not a part of the word before it.
_OUTSIDE_WORDS = rf"\W_{_CJK}\u00aa\u00b2\u00b3\u00b9\u00ba\u2070-\u209f"
_WORD = re.compile(rf"[{_CJK}]|[^{_OUTSIDE_WORDS}]+(?:[._][^{_OUTSIDE_WORDS}]+)*")
STOPWORDS = frozenset(
    "a an and are as at be by can for from has have in into is it its may more most not of on or "
    "that the their then there these this to was were when which while will with you your".split()
)


def words(text: str) -> list[str]:
    """The words of a text in lower case; ``3.13`` and ``ef_search`` are one word each."""
    return _WORD.findall(text.lower())


def ends_with_abbreviation(text: str, end: int, start: int = 0) -> bool:
    """Whether the full stop before ``end`` belongs to a word such as "etc.".

    Only the last characters are looked at: a page full of "No. No. No." would otherwise be
    read from its start again at every full stop.
    """
    return bool(_ABBREVIATION.search(text, max(start, end - _ABBREVIATION_ROOM), end))


def sentences(text: str) -> list[str]:
    """One line of text, split after each sentence."""
    parts: list[str] = []
    start = 0
    for gap in _SENTENCE_GAP.finditer(text):
        end, following = gap.span(1) if gap.group(1) else gap.span(2)
        if ends_with_abbreviation(text, end, start):
            continue
        part = text[start:end]
        if not _LIST_NUMBER.fullmatch(part.strip()):
            parts.append(part)
            start = following
    return [part for part in [*parts, text[start:]] if part.strip()]


# --------------------------------------------------------------------------- #
# Links that nobody checked
# --------------------------------------------------------------------------- #
# The words that come first in a Markdown text bind first, so it is read from left to right:
# an escaped character, code, an address or an element in angle brackets, an entity.
_ESCAPED = r"\\[!-/:-@\[-`{-~]"
_CODE = r"(?:(?<!`)|(?<=\\`))(`+)(?!`)(?:(?!\1(?!`)).)+?(?<!`)\1(?!`)"
_ELEMENT = r"<(?:https?://[^\s<>]+|/?[A-Za-z!?][^<>\n]*)>"
_ENTITY = r"&(?:#\d{1,7}|#[xX][\da-fA-F]{1,6}|[A-Za-z][\da-zA-Z]{1,31});"
_BINDS_FIRST = re.compile(rf"{_ESCAPED}|{_CODE}|{_ELEMENT}|{_ENTITY}", re.S)
_TITLE_CODE = re.compile(rf"{_CODE}|{_ELEMENT}", re.S)
_LINK_TARGET = r"\(\s*<?(?:[^()\s]|\([^()\s]*\))*>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
_LINK = re.compile(rf"!?\[((?:[^\[\]]|\[[^\[\]]*\])*)\]{_LINK_TARGET}")
# What a Markdown reader turns into a link by itself. Punctuation at the end belongs to the
# sentence.
_LIVE_TEXT = re.compile(
    r"(?:(?<![A-Za-z])https?://|(?<![A-Za-z\d])www\.)(?:[^\s<>()\x00-\x1f]|\([^\s()]*\))*"
    r"(?:[^\s<>()\x00-\x1f.,;:!?'\"*_\]}]|\([^\s()]*\))"
    r"|(?<![A-Za-z\d])www\."
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    re.I,
)
#: Escapes that change nothing and could hide an address from us: ``https\://``.
_NEEDLESS = frozenset(":/.-@,;%=?'\"$^+")
_KEPT = re.compile(r"\x02(\d+)\x02")
_BACKSLASH = re.compile(r"\\(?=[!-/:-@\[-`{-~]|$)")
_OPENS_ELEMENT = re.compile(r"<(?=[A-Za-z/!?])")
_LINK_PART = re.compile(r"\](?=[(\[:])")
_OPENS_ENTITY = re.compile(r"&(?=#?\w{1,31};)")
_MARKUP = re.compile(rf"[\\`*_\[\]<]|{_OPENS_ENTITY.pattern}")


def _as_code(text: str) -> str:
    """The text as code, in which Markdown changes nothing."""
    if "`" not in text:
        return f"`{text}`"
    ticks = "`" * (max(len(run) for run in re.findall(r"`+", text)) + 1)
    return f"{ticks} {text} {ticks}"


def _harmless(text: str) -> str:
    """Plain text of a line in which nothing can begin that has no end yet."""
    text = _BACKSLASH.sub(r"\\\\", text).replace("`", "\\`")
    text = _OPENS_ENTITY.sub(r"\\&", text)
    return _LINK_PART.sub(r"]\\", _OPENS_ELEMENT.sub(r"\\<", text))


def _rewrite(text: str, binds_first: re.Pattern[str], plain: Callable[[str], str]) -> str:
    kept: list[str] = []

    def keep(part: str) -> str:
        kept.append(part)
        return f"\x02{len(kept) - 1}\x02"

    def first(match: re.Match[str]) -> str:
        part = match.group()
        if part[0] == "\\":
            return part[1] if part[1] in _NEEDLESS else keep(part)
        if part[0] == "&":
            return " ".join(html.unescape(part).split()) or " "
        return keep(part if part[0] == "`" else _as_code(part))

    text = " ".join(line.strip() for line in text.replace("\x02", "").splitlines())
    text = binds_first.sub(first, text)
    while _LINK.search(text):  # an image can be the text of a link
        text = _LINK.sub(r"\1", text)
    text = _LIVE_TEXT.sub(lambda match: keep(_as_code(_restore(match.group(), kept))), text)
    parts = _KEPT.split(text)
    written = ""
    for position, part in enumerate(parts):
        if position % 2 == 0:
            written += plain(part)
            continue
        part = kept[int(part)]
        # Two pieces of code side by side would be one.
        gap = " " if part[0] == "`" and position > 1 and not parts[position - 1] else ""
        written += gap + part if written.endswith("`") else part
    # At the start of a paragraph this could define the target of a link, even across code.
    return f"\\{written}" if written.startswith("[") else written


def _restore(text: str, kept: Sequence[str]) -> str:
    return _KEPT.sub(lambda match: kept[int(match.group(1))], text)


def without_links(text: str) -> str:
    """A line of Markdown in which nothing can be clicked or loaded.

    The words of a link stay and its target goes. An address or an HTML tag that is part of
    the text becomes code, so a reader sees it as it is. Models repeat such things from web
    pages; the links of a report are written by code, to pages that were read.

    What is left of a link that is written in an unusual way is escaped, so that the result
    stays harmless when other text is put next to it.
    """
    return _rewrite(text, _BINDS_FIRST, _harmless)


def as_plain_markdown(text: str) -> str:
    """Third-party text, such as a page title, that Markdown shows as it is."""
    return _rewrite(text, _TITLE_CODE, lambda part: _MARKUP.sub(r"\\\g<0>", part))


# --------------------------------------------------------------------------- #
# Text from users
# --------------------------------------------------------------------------- #
# The tags that delimit the data in the prompts, and the roles of a chat. Any other
# tag belongs to the text: a topic may be about <dialog>, Vec<T> or List<User>.
_DELIMITER = re.compile(
    r"< ?/? ?(?:(?i:topic|user_instructions|untrusted_search_results)"
    r"|instructions?|system|developer|assistant|user)(?![\w-])[^<>]*>"
)
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_user_text(value: str | None, max_chars: int = 2000) -> str:
    """Neutralise user input before it is embedded in a prompt."""
    text = " ".join(visible(_CONTROL_CHARS.sub("", value or "")).split())
    text = " ".join(_DELIMITER.sub("", text).split())
    if _DELIMITER.search(text):  # put together by the removal: </to</topic>pic>
        text = " ".join(re.sub("[<>]", "", text).split())
    return text[:max_chars]
