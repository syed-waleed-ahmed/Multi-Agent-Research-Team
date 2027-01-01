"""Words and sentences: the text handling that search, evidence and checks share."""

from __future__ import annotations

import re

# The space between two sentences. Chinese and Japanese put none there.
_SENTENCE_GAP = re.compile(
    r"(?:[.!?][\"'”’)*_]*(\s+)(?=[\"'“‘(*_`\[]*[A-Z0-9\x00])|[。！？][”’」』）]*()(?=[^\s。！？”’」』）]))"
)
ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|vs|etc|cf|approx|no|fig|dr|mr|ms|inc|u\.s)\.\W*$", re.I)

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


def sentences(text: str) -> list[str]:
    """One line of text, split after each sentence."""
    parts: list[str] = []
    start = 0
    for gap in _SENTENCE_GAP.finditer(text):
        end, following = gap.span(1) if gap.group(1) else gap.span(2)
        part = text[start:end]
        if not ABBREVIATION.search(part) and not _LIST_NUMBER.fullmatch(part.strip()):
            parts.append(part)
            start = following
    return [part for part in [*parts, text[start:]] if part.strip()]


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
    text = " ".join(_CONTROL_CHARS.sub("", value or "").split())
    text = " ".join(_DELIMITER.sub("", text).split())
    if _DELIMITER.search(text):  # put together by the removal: </to</topic>pic>
        text = " ".join(re.sub("[<>]", "", text).split())
    return text[:max_chars]
