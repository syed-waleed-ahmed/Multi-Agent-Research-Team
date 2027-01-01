"""Post-processing and validation of the final research report.

The Writer writes free-form Markdown. Before it is returned this module:

* enforces a maximum size so a runaway generation cannot bloat storage,
* extracts every link the model cited and checks it against the URLs that the
  web-search tool *actually* returned during the run. Links that were never
  retrieved are reported as "not found in search results" — they may be real,
  but the system cannot vouch for them, and it says so,
* builds a factual methodology section (queries, model, timings) from data the
  engine recorded, never from model output.

Nothing here claims a source was independently verified: retrieved sources are
labelled as search results, not as fact-checked references.
"""

from __future__ import annotations

import ast
import ipaddress
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .search import SearchResult, normalize_url, safe_url
from .text import as_plain_markdown

# Parentheses belong to an address in pairs: https://en.wikipedia.org/wiki/Raft_(algorithm).
LINK_TARGET = r"https?://(?:[^()\s]|\([^()\s]*\))+"
_IN_TEXT = r"[^\s<>()\[\]\"'`【】]"
BARE_ADDRESS = rf"\bhttps?://(?:{_IN_TEXT}|\({_IN_TEXT}*\))+"
# Link text may contain one level of balanced brackets, e.g. [[4]](https://...).
_MARKDOWN_LINK = re.compile(rf"\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(({LINK_TARGET})\)")
_BARE_URL = re.compile(rf"(?<![(\[<]){BARE_ADDRESS}")
# OpenAI-style citation markers emitted by gpt-oss models, e.g. 【4†https://x.y/z】.
_CITATION_MARKER = re.compile(r"【(\d+)†\s*(https?://[^\s】]+)\s*】")
# The same marker without the address, e.g. 【3†url】 or 【3†L1-L4】: the number is the one
# the search result had in the list the model was given.
_NUMBERED_MARKER = re.compile(r"[ \t]?【(\d{1,3})(?:†[^【】\n]{0,40})?】")
# Links inside a marker, e.g. 【[1](https://x.y/z)】: how a later agent repeats a citation
# that is a link already.
_LINKS_IN_MARKER = re.compile(r"[ \t]?【([^【】\n]*\]\(https?://[^【】\n]*)】")
_NUMBER_AS_LINK_TEXT = re.compile(r"(?<!\[)\[(\d{1,3})\](?=\()")
# What is left names no source, e.g. 【turn0search1】. Chinese and Japanese text uses the same
# brackets around words, so a marker holds only Latin letters, digits and punctuation.
_EMPTY_CITATION_MARKER = re.compile(r"【[\t\x20-\x7e\u00a0-\u024f\u2000-\u206f]{0,40}】")
_TRAILING_PUNCTUATION = ".,;:!?*_"

#: Default maximum size of the final report.
DEFAULT_MAX_REPORT_CHARS = 60_000
TRUNCATION_NOTICE = "\n\n> _Report truncated: it exceeded the maximum allowed length._\n"


@dataclass(frozen=True)
class CitationCheck:
    """Which cited links appeared in the run's real search results."""

    matched: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"matched": list(self.matched), "unmatched": list(self.unmatched)}


def extract_urls(markdown: str) -> list[str]:
    """Return the unique http(s) URLs cited in ``markdown`` in first-seen order.

    URLs inside fenced code blocks are ignored: they are example code, not
    citations.
    """
    without_code = re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)
    found: list[str] = []
    seen: set[str] = set()
    candidates = _MARKDOWN_LINK.findall(without_code) + _BARE_URL.findall(without_code)
    for candidate in candidates:
        url = safe_url(candidate.rstrip(_TRAILING_PUNCTUATION))
        if url is None:
            continue
        key = normalize_url(url)
        if key not in seen:
            seen.add(key)
            found.append(url)
    return found


def is_public_url(url: str) -> bool:
    """False for local/private addresses (e.g. ``http://localhost:16686``).

    Such links appear in setup instructions ("open the dashboard at ...") and
    are never citations, so the citation check ignores them.
    """
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." in host  # single-label names (e.g. "db") are internal
    return address.is_global


def check_citations(markdown: str, sources: Sequence[SearchResult]) -> CitationCheck:
    """Compare the report's public links with the URLs retrieved during the run."""
    retrieved = {normalize_url(source.url) for source in sources}
    matched: list[str] = []
    unmatched: list[str] = []
    for url in extract_urls(markdown):
        if not is_public_url(url):
            continue
        (matched if normalize_url(url) in retrieved else unmatched).append(url)
    return CitationCheck(matched=matched, unmatched=unmatched)


def enforce_max_length(markdown: str, max_chars: int) -> tuple[str, bool]:
    """Truncate ``markdown`` to ``max_chars`` (at a line boundary when possible)."""
    if len(markdown) <= max_chars:
        return markdown, False
    cut = markdown[:max_chars]
    newline = cut.rfind("\n")
    if newline > max_chars * 0.8:
        cut = cut[:newline]
    # Close an unterminated code fence so the truncated Markdown still renders.
    if cut.count("```") % 2 == 1:
        cut += "\n```"
    return cut + TRUNCATION_NOTICE, True


# The first group is the indentation of a block in a list, with the list's mark if the
# block starts on the same line.
_FENCED_BLOCK = re.compile(
    r"(?:^([ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*))?```([\w+-]*)[^\n]*\n(.*?)```",
    re.DOTALL | re.MULTILINE,
)


def check_python_blocks(markdown: str) -> tuple[int, int]:
    """Syntax-check fenced Python blocks with :func:`ast.parse` (never executed).

    Returns ``(passed, total)``. This is a static check only: it catches
    malformed code, not logic errors.
    """
    passed = total = 0
    for indent, language, body in _FENCED_BLOCK.findall(markdown):
        if language.lower() not in {"python", "py", "python3"}:
            continue
        total += 1
        try:
            ast.parse(re.sub(rf"^[ \t]{{0,{len(indent)}}}", "", body, flags=re.MULTILINE))
        except (SyntaxError, ValueError):
            continue
        passed += 1
    return passed, total


def source_title(source: SearchResult) -> str:
    """The title of a source as plain Markdown text; it is untrusted third-party text."""
    return as_plain_markdown(source.title) or source.url


def build_sources_section(sources: Sequence[SearchResult]) -> str:
    """Markdown list of every source the search tool actually returned."""
    if not sources:
        return "## Sources Retrieved During Research\n\n_No web sources were retrieved._"
    lines = ["## Sources Retrieved During Research", ""]
    for index, source in enumerate(sources, start=1):
        suffix = f" — {source.published}" if source.published else ""
        lines.append(f"{index}. [{source_title(source)}]({source.url}){suffix}")
    return "\n".join(lines)


def assemble_document(report: str, *, sources_section: str, methodology: str) -> str:
    """The full downloadable Markdown document."""
    return f"{report.rstrip()}\n\n---\n\n{sources_section}\n\n{methodology}\n"
