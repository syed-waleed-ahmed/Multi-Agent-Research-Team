"""Papers: their abstracts from PubMed, and a search for them in OpenAlex.

Both are public interfaces made for programs, and neither needs to open a page:

* **PubMed** answers a program that opens its pages with a check for bots, so an address
  there is read through NCBI E-utilities. Only the number of the article is taken from the
  address, and the request goes to a fixed host. The same holds for PubMed Central, of which
  only the abstract is used: what else may be reused differs from article to article.
* **OpenAlex** finds papers that a web search misses. Its records are free to use (CC0). It
  keeps an abstract as words with their positions; one with a hole in it, or one that was cut
  off, is not used, and the page is opened instead.

Abstracts are text from third parties like any page, and are treated as data in the same way.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlsplit
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from .calls import outgoing
from .exceptions import WorkflowError
from .pages import Page
from .retrieval import MIN_PAGE_CHARS
from .search import HttpProvider, Paper, SearchResult, clean_text, safe_url
from .text import visible

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx

#: More names say nothing more to a reader, and some papers have thousands.
_MAX_AUTHORS = 30
_MAX_TITLE_CHARS = 300
_MAX_SNIPPET_CHARS = 400
_MAX_ABSTRACT_CHARS = 20_000
_MARKUP = re.compile(r"</?(?:i|b|em|strong|sub|sup|scp|u|br|p)\s*/?>", re.I)


def _authors(names: Iterable[str], *, complete: bool = True) -> tuple[str, ...]:
    known = [name for name in names if name]
    if complete and len(known) <= _MAX_AUTHORS:
        return tuple(known)
    return (*known[:_MAX_AUTHORS], "others")


# --------------------------------------------------------------------------- #
# PubMed and PubMed Central
# --------------------------------------------------------------------------- #
EFETCH_HOST = "eutils.ncbi.nlm.nih.gov"
EFETCH_ENDPOINT = f"https://{EFETCH_HOST}/entrez/eutils/efetch.fcgi"
#: How a program names itself to NCBI. It says nothing about who runs it.
_TOOL = "research-reader"
_HEADERS = {"User-Agent": "research-reader/1.0"}
_TIMEOUT_SECONDS = 15.0
_MAX_SECONDS = 30.0
_MAX_BYTES = 5_000_000
#: NCBI allows 3 requests a second from one address and 10 with a key. A little less, because
#: requests do not arrive with the distance they were sent with.
_SECONDS_APART = 0.4
_SECONDS_APART_WITH_KEY = 0.12
_RETRY_SECONDS = 2.0

# The address of an article, and every other address of the two archives.
_ARCHIVES = (
    (
        "pubmed",
        re.compile(
            r"(?:pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov/pubmed)(?:/(\d{1,9})(?=/|$))?(?:/.*)?"
        ),
    ),
    (
        "pmc",
        re.compile(
            r"(?:pmc\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov/pmc)"
            r"(?:/articles/PMC(\d{1,9})(?:\.\d+)?(?=/|$))?(?:/.*)?",
            re.I,
        ),
    ),
)


def _article_at(url: str) -> tuple[str, str] | None:
    """The archive and the number of an article; the number is empty for its other pages."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().removeprefix("www.")
    for archive, pattern in _ARCHIVES:
        found = pattern.fullmatch(f"{host}{parts.path}")
        if found:
            return archive, found.group(1) or ""
    return None


class _Pace:
    """Keeps requests apart. One for the process, because NCBI counts by address."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self, seconds_apart: float, sleep: Callable[[float], None]) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + seconds_apart
        if start > now:
            sleep(start - now)


_PACE = _Pace()


class _Pages(Protocol):
    def read(self, url: str) -> Page: ...

    def close(self) -> None: ...


class PubMedReader:
    """Reads PubMed through its official interface, and every other page as usual."""

    def __init__(
        self,
        pages: _Pages,
        *,
        api_key: str = "",
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        import httpx

        self._pages = pages
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=_TIMEOUT_SECONDS, follow_redirects=False)
        self._sleep = sleep

    def close(self) -> None:
        self._client.close()
        self._pages.close()

    def read(self, url: str) -> Page:
        """The page behind ``url``, or the abstract of the article; never raises."""
        article = _article_at(url)
        if article is None:
            return self._pages.read(url)
        archive, number = article
        if not number:
            return Page(url, error="not an article")
        with outgoing("page", EFETCH_HOST, service=False) as call:
            try:
                page = self._fetch(url, archive, number)
            except Exception as exc:  # whatever goes wrong, the run uses another source
                page = Page(url, error=type(exc).__name__)
            call.outcome = page.error or call.outcome
        return page

    def _fetch(self, url: str, archive: str, number: str) -> Page:
        fields = {"db": archive, "id": number, "retmode": "xml", "tool": _TOOL}
        if self._api_key:
            fields["api_key"] = self._api_key
        apart = _SECONDS_APART_WITH_KEY if self._api_key else _SECONDS_APART
        for last in (False, True):
            _PACE.wait(apart, self._sleep)
            # As a form and not in the address, which ends up in logs.
            with self._client.stream(
                "POST", EFETCH_ENDPOINT, data=fields, headers=_HEADERS
            ) as response:
                if response.status_code == 200:
                    return _page_of(url, _first_record(response.iter_bytes()))
            if last or response.status_code != 429:
                break
            self._sleep(_RETRY_SECONDS)
        return Page(url, error=f"HTTP {response.status_code}")


_RECORDS = {"PubmedArticle", "PubmedBookArticle", "front"}


def _first_record(chunks: Iterable[bytes]) -> Element | None:
    """The record of the article, parsed as it arrives: a full text after it is not loaded."""
    parser: ElementTree.XMLPullParser[Any] = ElementTree.XMLPullParser(["end"])
    deadline = time.monotonic() + _MAX_SECONDS
    size = 0
    for chunk in chunks:
        size += len(chunk)
        if size > _MAX_BYTES or time.monotonic() > deadline:
            return None
        parser.feed(chunk)
        for event in parser.read_events():
            element = event[-1]
            if isinstance(element, Element) and element.tag in _RECORDS:
                return element
    return None


def _page_of(url: str, record: Element | None) -> Page:
    if record is None:
        return Page(url, error="no record of this article")
    kinds = {_words(kind) for kind in record.iter("PublicationType")}
    if "Retracted Publication" in kinds:
        return Page(url, error="the paper was retracted")
    text = _central_abstract(record) if record.tag == "front" else _pubmed_abstract(record)
    if not text:
        return Page(url, error="no abstract")
    paper = _paper_of(record) if record.tag == "PubmedArticle" else None
    return Page(url, text=text, abstract=True, paper=paper)


def _words(element: Element | None) -> str:
    return "" if element is None else " ".join(visible("".join(element.itertext())).split())


def _range(first: str, last: str) -> str:
    return "-".join(dict.fromkeys(filter(None, (first, last))))


def _pubmed_abstract(record: Element) -> str:
    """The abstract as the page shows it: a label such as RESULTS stands before its part."""
    lines: list[str] = []
    for part in record.iterfind(".//Abstract/AbstractText"):
        text, label = _words(part), " ".join(part.get("Label", "").split())
        if text:
            lines += [f"{label}:", text] if label and label != "UNLABELLED" else [text]
    return "\n".join(lines)


def _central_abstract(front: Element) -> str:
    """The abstract of an article in PubMed Central, without summaries of other kinds."""

    def blocks(element: Element) -> Iterable[str]:
        for child in element:
            if child.tag in {"title", "p"}:
                yield _words(child)
            else:
                yield from blocks(child)

    for abstract in front.iter("abstract"):
        if not abstract.get("abstract-type"):
            return "\n".join(filter(None, blocks(abstract)))
    return ""


def _paper_of(record: Element) -> Paper:
    def find(path: str) -> str:
        return _words(record.find(path))

    article = "MedlineCitation/Article"
    issue = f"{article}/Journal/JournalIssue"
    listed = record.find(f"{article}/AuthorList")
    persons, groups = [], []
    for author in [] if listed is None else listed:
        if author.get("ValidYN") == "N":  # a spelling that was corrected later
            continue
        last, first = _words(author.find("LastName")), _words(author.find("ForeName"))
        if last:
            persons.append(f"{last}, {first}" if first else last)
        else:
            groups.append(_words(author.find("CollectiveName")))
    year = re.search(
        r"\d{4}", find(f"{issue}/PubDate/Year") or find(f"{issue}/PubDate/MedlineDate")
    )
    return Paper(
        title=clean_text(find(f"{article}/ArticleTitle").removesuffix("."), _MAX_TITLE_CHARS),
        doi=find("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")
        or find(f"{article}/ELocationID[@EIdType='doi']"),
        # PubMed kept only the first ten names for some years.
        authors=_authors(persons, complete=listed is None or listed.get("CompleteYN") != "N"),
        groups=tuple(filter(None, groups)),
        year=year.group() if year else "",
        journal=find(f"{article}/Journal/Title"),
        volume=find(f"{issue}/Volume"),
        issue=find(f"{issue}/Issue"),
        pages=_range(find(f"{article}/Pagination/StartPage"), find(f"{article}/Pagination/EndPage"))
        or find(f"{article}/Pagination/MedlinePgn"),
    )


# --------------------------------------------------------------------------- #
# OpenAlex
# --------------------------------------------------------------------------- #
OPENALEX_ENDPOINT = "https://api.openalex.org/works"
_FIELDS = (
    "title,doi,ids,type,is_retracted,publication_year,authorships,primary_location,biblio,"
    "abstract_inverted_index"
)
#: Kinds of records that state no findings of their own.
_NO_PAPERS = {"dataset", "erratum", "grant", "paratext", "peer-review", "retraction", "software"}
_WHOLE_END = re.compile(r"(?<![.…])[.!?。！？][\"'”’)\]]*$")
_QUERY_WORD = re.compile(r"[^\W_](?:[\w.+'’-]*\w)?")
_OPERATORS = {"AND", "OR", "NOT"}


class OpenAlexSearch(HttpProvider):
    """Papers of all fields via https://openalex.org (free key, no card).

    OpenAlex also answers without a key, but from a small budget that a client shares with
    others, and not when it is busy. That is too little to rely on, so a key is needed here.
    """

    name = "openalex"

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        payload = self._ask(
            "GET",
            OPENALEX_ENDPOINT,
            params={"search": _plain(query), "per_page": num_results, "select": _FIELDS},
            headers={"Authorization": f"Bearer {self._api_key}", **_HEADERS},
        )
        try:
            found = [self._result(work, query) for work in self._items(payload, "results")]
        except (TypeError, ValueError, AttributeError) as exc:
            raise WorkflowError(f"{self.name} search returned an unexpected answer.") from exc
        return [result for result in found if result is not None][:num_results]

    def _result(self, work: dict[str, Any], query: str) -> SearchResult | None:
        title = clean_text(_MARKUP.sub("", str(work.get("title") or "")), _MAX_TITLE_CHARS)
        if not title or work.get("is_retracted") or work.get("type") in _NO_PAPERS:
            return None
        pubmed = re.search(r"(\d+)/?$", str(_part(work, "ids").get("pmid") or ""))
        location = _part(work, "primary_location")
        abstract = read_index(work.get("abstract_inverted_index"))
        if pubmed:
            # The abstract on this page is open to everyone, and PubMed has its exact words.
            url: str | None = f"https://pubmed.ncbi.nlm.nih.gov/{pubmed.group(1)}/"
        else:
            url = safe_url(location.get("landing_page_url")) or safe_url(work.get("doi"))
        if not url:
            return None
        paper = _paper_in(work, title)
        return SearchResult(
            title=title,
            url=url,
            snippet=clean_text(abstract, _MAX_SNIPPET_CHARS),
            # The year alone: OpenAlex fills in the first of January when it knows no more.
            published=paper.year or None,
            provider=self.name,
            query=query,
            abstract="" if pubmed else abstract,
            paper=paper,
        )


def _plain(query: str) -> str:
    """The words of a query without what OpenAlex takes as an operator."""
    found = _QUERY_WORD.findall(query)
    return " ".join(word.lower() if word in _OPERATORS else word for word in found)


def _part(record: dict[str, Any], name: str) -> dict[str, Any]:
    value = record.get(name)
    return value if isinstance(value, dict) else {}


def _paper_in(work: dict[str, Any], title: str) -> Paper:
    source = _part(_part(work, "primary_location"), "source")
    biblio = {name: clean_text(value, 40) for name, value in _part(work, "biblio").items()}
    authorships = work.get("authorships")
    return Paper(
        title=title,
        doi=re.sub(r"^https?://(?:dx\.)?doi\.org/", "", clean_text(work.get("doi"), 200)),
        authors=_authors(
            clean_text(one.get("raw_author_name") or _part(one, "author").get("display_name"), 200)
            for one in (authorships if isinstance(authorships, list) else [])
            if isinstance(one, dict)
        ),
        year=clean_text(work.get("publication_year"), 4),
        # A repository or a series of books is not a journal.
        journal=clean_text(source.get("display_name"), 200)
        if source.get("type") == "journal"
        else "",
        volume=biblio.get("volume", ""),
        issue=biblio.get("issue", ""),
        pages=_range(biblio.get("first_page", ""), biblio.get("last_page", "")),
    )


def read_index(index: Any) -> str:
    """The abstract behind an inverted index, or nothing if it is not there as a whole."""
    if not isinstance(index, dict):
        return ""
    words: dict[int, str] = {}
    places = 0
    for word, positions in index.items():
        for position in positions if isinstance(positions, list) else ():
            words[position] = str(word)
            places += 1
    if places != len(words) or words.keys() != set(range(places)):
        return ""
    text = clean_text(" ".join(words[place] for place in range(places)), _MAX_ABSTRACT_CHARS)
    text = re.sub(r"^abstract\b[\s:.]*", "", text, flags=re.I)
    return text if len(text) >= MIN_PAGE_CHARS and _WHOLE_END.search(text) else ""


def build_paper_search(openalex_api_key: str = "") -> OpenAlexSearch | None:
    """The search for papers, or ``None`` without a key. It is an addition, never a must."""
    return OpenAlexSearch(openalex_api_key, timeout=10.0) if openalex_api_key else None
