"""The cited pages of a report as BibTeX.

An entry states what the run knows about a page and leaves the rest out. A paper becomes an
``@article`` when its journal and year are known, and every other page a ``@misc``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote

from .retrieval import site_of
from .search import normalize_url

_SPECIAL = {
    "\\": r"\textbackslash{}",
    # BibTeX counts braces even behind a backslash, so a single one would break the file.
    "{": r"\textbraceleft{}",
    "}": r"\textbraceright{}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    **{sign: f"\\{sign}" for sign in "%#$&_"},
}
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


def _text(value: object) -> str:
    """A value that LaTeX prints as it is."""
    return "".join(_SPECIAL.get(sign, sign) for sign in " ".join(str(value or "").split()))


def _address(value: object) -> str:
    """An address or a DOI, which is read letter by letter: only what ends the field is encoded."""
    return re.sub(r"[{}\\\s]", lambda match: quote(match.group()), str(value or "").strip())


def _names(paper: Mapping[str, Any]) -> str:
    """The authors. "and" and commas have a meaning between names, so braces hide them in one."""
    persons = [str(name) for name in paper.get("authors") or ()]
    more = persons[-1:] == ["others"]
    written = [
        f"{{{_text(name)}}}" if re.search(r"\sand\s|,.*,", name, re.I) else _text(name)
        for name in (persons[:-1] if more else persons)
    ]
    written += [f"{{{_text(group)}}}" for group in paper.get("groups") or ()]
    return " and ".join([*written, *(["others"] if more else [])])


def entry_key(url: str) -> str:
    """The key of a page: the same in every export, because only its address counts."""
    name = re.sub(r"[^a-z0-9]", "", site_of(url).partition("/")[0].partition(".")[0].lower())
    digest = hashlib.sha256(normalize_url(url).encode("utf-8", "surrogatepass")).hexdigest()
    return f"{name or 'page'}-{digest[:8]}"


def _entry(page: Mapping[str, Any], accessed: str) -> str:
    paper: Mapping[str, Any] = page.get("paper") or {}
    found = _YEAR.search(str(page.get("published") or ""))
    title = _text(paper.get("title") or page.get("title"))
    fields = {
        "author": _names(paper),
        # The second pair of braces keeps a style from changing capital letters.
        "title": f"{{{title}}}" if title else "",
        "journal": _text(paper.get("journal")),
        "year": _text(paper.get("year") or (found.group() if found else "")),
        "volume": _text(paper.get("volume")),
        "number": _text(paper.get("issue")),
        "pages": _text(paper.get("pages")).replace("-", "--"),
        "doi": _address(paper.get("doi")),
        "url": _address(page["url"]),
        "urldate": page.get("accessed") or accessed,
    }
    kind = "article" if fields["journal"] and fields["year"] else "misc"
    lines = [f"  {name} = {{{value}}}," for name, value in fields.items() if value]
    return "\n".join([f"@{kind}{{{entry_key(str(page['url']))},", *lines, "}"])


def write_bibtex(pages: Iterable[Mapping[str, Any]], *, accessed: str) -> str:
    """One entry for each page, in the order of the report.

    ``pages`` are sources as :func:`~research_team.assembly.evidence_data` describes them.
    ``accessed`` is the access date of those that do not have their own.
    """
    entries = [_entry(page, accessed) for page in pages]
    return "\n\n".join(entries) + "\n" if entries else "% The report cites no page.\n"
