"""From search queries to numbered sentences: what the agents may use as evidence.

No model takes part here. Queries run at the same time, their result lists are merged
into one ranking, the best pages are read through the guarded
:class:`~research_team.pages.PageReader`, and the parts that match a question are
picked out. Everything keeps its position, so that a statement can later be traced
to a sentence on a page.

Only addresses returned by a search provider are opened, never one that a model wrote.
"""

from __future__ import annotations

import ipaddress
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from enum import Enum
from itertools import zip_longest
from time import monotonic
from typing import Protocol
from urllib.parse import urlsplit

from .exceptions import WorkflowError
from .logging_config import get_logger
from .pages import Page
from .progress import RunControl
from .search import SearchProvider, SearchResult, normalize_url
from .text import STOPWORDS, sentences, words

log = get_logger("retrieval")

#: Pages and queries handled at the same time.
WORKERS = 4
#: Time for all pages of one round, so that slow sites cannot hold up a run.
READ_SECONDS = 45.0
#: Less text than this is a script shell, a cookie wall or a login form.
MIN_PAGE_CHARS = 300


class SourceKind(str, Enum):
    """What sort of page a source is, judged by its address alone.

    It tells a reader where a statement comes from. It is no mark for quality.
    """

    PAPER = "paper"
    GOVERNMENT = "government"
    DOCUMENTATION = "documentation"
    CODE = "code"
    REFERENCE = "reference"
    NEWS = "news"
    BLOG = "blog"
    FORUM = "forum"
    WEB = "web"


@dataclass(frozen=True)
class Lead:
    """A page found by search that may be worth reading."""

    result: SearchResult
    score: float
    kind: SourceKind


@dataclass(frozen=True)
class Source:
    """A page that was read, as its sentences in order."""

    result: SearchResult
    kind: SourceKind
    sentences: tuple[str, ...]

    @property
    def url(self) -> str:
        return self.result.url

    @property
    def title(self) -> str:
        return self.result.title


@dataclass(frozen=True)
class Reading:
    """Outcome of one round of reading."""

    sources: tuple[Source, ...] = ()
    #: Pages that gave no evidence, with the reason.
    unread: tuple[tuple[SearchResult, str], ...] = ()


@dataclass(frozen=True)
class Passage:
    """Consecutive sentences of one source, from ``start``."""

    source: Source
    start: int
    sentences: tuple[str, ...]


# --------------------------------------------------------------------------- #
# Searching
# --------------------------------------------------------------------------- #
def search_all(
    provider: SearchProvider,
    queries: Sequence[str],
    *,
    num_results: int,
    control: RunControl | None = None,
    on_search: Callable[[str, int], None] | None = None,
) -> list[list[SearchResult] | None]:
    """The results of every query, in the order asked; ``None`` where the search failed."""

    def search(query: str) -> list[SearchResult] | None:
        if control is not None:
            control.check()
        try:
            results = provider.search(query, num_results=num_results)
        except WorkflowError as exc:
            log.warning("Web search failed for %r: %s", query, exc)
            results = None
        if on_search is not None:
            on_search(query, -1 if results is None else len(results))
        return results

    if not queries:
        return []
    with ThreadPoolExecutor(min(WORKERS, len(queries)), thread_name_prefix="search") as pool:
        return list(pool.map(search, queries))


# --------------------------------------------------------------------------- #
# Ranking
# --------------------------------------------------------------------------- #
# The constant of reciprocal rank fusion, at the value the method was published with.
_RANK_CONSTANT = 60
# A forum post is read only where nothing else was found as often.
_WEIGHTS = {SourceKind.FORUM: 0.7}


def merge_rankings(rankings: Iterable[Sequence[SearchResult] | None]) -> list[Lead]:
    """One ranking out of several: pages that many queries found come first."""
    scores: dict[str, float] = {}
    first: dict[str, SearchResult] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, result in enumerate(ranking or [], start=1):
            key = normalize_url(result.url)
            if key not in seen:
                seen.add(key)
                first.setdefault(key, result)
                scores[key] = scores.get(key, 0.0) + 1 / (_RANK_CONSTANT + rank)
    leads = []
    for key, result in first.items():
        kind = source_kind(result.url)
        leads.append(Lead(result, scores[key] * _WEIGHTS.get(kind, 1.0), kind))
    return sorted(leads, key=lambda lead: -lead.score)


def reading_order(
    questions: Sequence[Sequence[Lead]], *, per_site: int = 2, read: Iterable[str] = ()
) -> list[Lead]:
    """The pages to read, best first, with the questions taking turns.

    At most ``per_site`` pages come from one site, counting the addresses in ``read``,
    which are not read again.
    """
    done = {normalize_url(url): site_of(url) for url in read}
    seen, sites = set(done), Counter(done.values())
    order: list[Lead] = []

    def fresh(leads: Sequence[Lead]) -> Iterable[Lead]:
        for lead in leads:
            key, site = normalize_url(lead.result.url), site_of(lead.result.url)
            if key not in seen and sites[site] < per_site:
                seen.add(key)
                sites[site] += 1
                yield lead

    for turn in zip_longest(*(fresh(leads) for leads in questions)):
        order += [lead for lead in turn if lead is not None]
    return order


# --------------------------------------------------------------------------- #
# What a page is, by its address
# --------------------------------------------------------------------------- #
_HOSTS = {
    SourceKind.PAPER: (
        "arxiv.org doi.org pubmed.ncbi.nlm.nih.gov pmc.ncbi.nlm.nih.gov nature.com science.org "
        "dl.acm.org ieeexplore.ieee.org link.springer.com sciencedirect.com openreview.net "
        "aclanthology.org biorxiv.org medrxiv.org plos.org frontiersin.org mdpi.com "
        "semanticscholar.org jstor.org onlinelibrary.wiley.com nejm.org thelancet.com "
        "jamanetwork.com cell.com academic.oup.com pnas.org bmj.com ssrn.com"
    ),
    SourceKind.GOVERNMENT: "europa.eu who.int un.org oecd.org nhs.uk canada.ca admin.ch",
    SourceKind.DOCUMENTATION: "readthedocs.io developer.mozilla.org learn.microsoft.com",
    SourceKind.CODE: "github.com gitlab.com bitbucket.org codeberg.org pypi.org npmjs.com",
    SourceKind.REFERENCE: "wikipedia.org britannica.com wiktionary.org",
    SourceKind.FORUM: (
        "reddit.com stackoverflow.com stackexchange.com news.ycombinator.com quora.com "
        "serverfault.com superuser.com discourse.org"
    ),
    SourceKind.NEWS: (
        "reuters.com apnews.com bbc.com bbc.co.uk nytimes.com theguardian.com ft.com "
        "bloomberg.com washingtonpost.com wsj.com economist.com cnn.com cnbc.com aljazeera.com "
        "dw.com techcrunch.com theverge.com arstechnica.com wired.com theregister.com"
    ),
    SourceKind.BLOG: "medium.com substack.com dev.to hashnode.dev wordpress.com blogspot.com",
}
_KINDS = {host: kind for kind, hosts in _HOSTS.items() for host in hosts.split()}
_GOVERNMENT = re.compile(r"(?:^|\.)(?:gov|mil|gouv|gob|gov\.[a-z]{2}|gouv\.fr|gob\.[a-z]{2})$")
_DOCS = re.compile(r"^(?:docs?|developers?|documentation|api|manual)\.|/(?:docs?|documentation)/")
_FORUM = re.compile(r"^(?:forums?|community|discuss|discourse)\.|/(?:forums?|questions)/")
_BLOG = re.compile(r"^blogs?\.|/blogs?/")
_NEWS = re.compile(r"^news\.|/news/")
# Sites whose subdomains, or whose first folder, belong to different people.
_SHARED_HOSTS = (
    *("github.io", "gitlab.io", "readthedocs.io", "medium.com", "substack.com", "wordpress.com"),
    *("blogspot.com", "hashnode.dev", "netlify.app", "vercel.app", "pages.dev", "web.app"),
)
_SHARED_FOLDERS = {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org", "medium.com"}
_SECOND_LEVEL = {"ac", "co", "com", "edu", "gob", "gov", "gouv", "net", "ne", "nhs", "or", "org"}


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def source_kind(url: str) -> SourceKind:
    """The sort of page behind ``url``; :attr:`SourceKind.WEB` when nothing tells."""
    host = _host(url)
    labels = host.split(".")
    for start in range(len(labels) - 1):
        kind = _KINDS.get(".".join(labels[start:]))
        if kind is not None:
            return kind
    if _GOVERNMENT.search(host):
        return SourceKind.GOVERNMENT
    place = f"{host}{urlsplit(url).path.lower()}/"
    for pattern, kind in (
        (_DOCS, SourceKind.DOCUMENTATION),
        (_FORUM, SourceKind.FORUM),
        (_BLOG, SourceKind.BLOG),
        (_NEWS, SourceKind.NEWS),
    ):
        if pattern.search(place):
            return kind
    return SourceKind.WEB


def site_of(url: str) -> str:
    """Who publishes a page, as far as its address tells: ``blog.example.com`` is example.com."""
    host = _host(url)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return host
    if host in _SHARED_FOLDERS:
        owner = urlsplit(url).path.strip("/").partition("/")[0].lower()
        return f"{host}/{owner}" if owner else host
    if host.endswith(tuple(f".{shared}" for shared in _SHARED_HOSTS)):
        return host
    labels = host.split(".")
    country = len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL
    return ".".join(labels[-3 if country else -2 :])


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
_MAX_SENTENCE_CHARS = 500
_MAX_SENTENCES = 5_000
# Two pages that share this much of their text are one article on two sites.
_COPY_SHARE = 0.8
_COPY_MIN_SENTENCES = 5


class Reader(Protocol):
    def read(self, url: str) -> Page: ...


def split_page(text: str) -> tuple[str, ...]:
    """The sentences of a page; a heading, a table row or a line of code counts as one."""
    parts: list[str] = []
    for line in text.splitlines():
        for sentence in sentences(line):
            while len(sentence) > _MAX_SENTENCE_CHARS:
                cut = sentence.rfind(" ", 1, _MAX_SENTENCE_CHARS)
                cut = cut if cut > 0 else _MAX_SENTENCE_CHARS
                parts.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            parts.append(sentence.strip())
        if len(parts) >= _MAX_SENTENCES:
            break
    return tuple(part for part in parts[:_MAX_SENTENCES] if part)


def _is_copy(page: Source, other: Source) -> bool:
    mine, theirs = ({s for s in p.sentences if len(s) >= 40} for p in (page, other))
    smaller = min(len(mine), len(theirs))
    return smaller >= _COPY_MIN_SENTENCES and len(mine & theirs) >= _COPY_SHARE * smaller


def read_leads(
    reader: Reader,
    leads: Sequence[Lead],
    *,
    wanted: int,
    control: RunControl | None = None,
    on_read: Callable[[SearchResult, str], None] | None = None,
    seconds: float = READ_SECONDS,
) -> Reading:
    """Read pages in the given order until ``wanted`` of them gave text.

    A page that cannot be read is replaced by the next one. ``on_read`` gets each page
    as it arrives, with the reason if it gave nothing.
    """
    deadline = monotonic() + seconds
    found: dict[int, Source] = {}
    failed: dict[int, str] = {}
    running: dict[Future[Source | str], int] = {}

    def read(lead: Lead) -> Source | str:
        page = reader.read(lead.result.url)
        if not page.ok:
            return page.error
        if len(page.text) < MIN_PAGE_CHARS:
            return "hardly any text"
        return Source(lead.result, lead.kind, split_page(page.text))

    def settle(index: int, outcome: Source | str) -> None:
        if isinstance(outcome, str):
            failed[index] = outcome
            log.info("Page not used: %s (%s)", leads[index].result.url, outcome)
        else:
            found[index] = outcome
        if on_read is not None:
            on_read(leads[index].result, outcome if isinstance(outcome, str) else "")

    pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="read")
    try:
        following = 0
        while True:
            if control is not None:
                control.check()
            while following < len(leads) and len(found) + len(running) < wanted:
                running[pool.submit(read, leads[following])] = following
                following += 1
            left = deadline - monotonic()
            if not running or left <= 0:
                break
            # Wake up now and then, so that a cancelled run does not wait for a page.
            done, _ = wait(running, timeout=min(left, 0.25), return_when=FIRST_COMPLETED)
            for future in done:
                settle(running.pop(future), future.result())
        for index in running.values():
            settle(index, "took too long")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    sources: list[Source] = []
    for index, source in sorted(found.items()):
        original = next((other for other in sources if _is_copy(source, other)), None)
        if original is None:
            sources.append(source)
        else:
            failed[index] = f"same text as {original.url}"
    return Reading(
        tuple(sources),
        tuple((leads[index].result, reason) for index, reason in sorted(failed.items())),
    )


# --------------------------------------------------------------------------- #
# Passages
# --------------------------------------------------------------------------- #
_PASSAGE_CHARS = 600
# Passages with less than this share of the best score are noise next to it.
_RELATIVE_THRESHOLD = 0.5
_K1, _B = 1.2, 0.75  # the usual values of BM25
_QUESTION_WORDS = frozenset(
    "about any between compared did do does during how if much many no should so such than what "
    "where who whom whose why would could been being but they them we our us i".split()
)


def _term(word: str) -> str:
    """A word without its plural ending, so that ``index`` finds ``indexes``."""
    if len(word) <= 3 or not word.isalpha():
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    return word.removesuffix("e")


def _terms(text: str) -> list[str]:
    return [_term(word) for word in words(text) if word not in STOPWORDS | _QUESTION_WORDS]


@dataclass
class _Window:
    source: int
    start: int
    sentences: tuple[str, ...]
    terms: Counter[str] = field(default_factory=Counter)
    score: float = 0.0

    @property
    def size(self) -> int:
        return sum(len(sentence) + 1 for sentence in self.sentences)


def _windows(index: int, source: Source) -> list[_Window]:
    """The source cut into passages that end where a sentence ends."""
    windows: list[_Window] = []
    start = size = 0
    for position, sentence in enumerate(source.sentences):
        if size and size + len(sentence) > _PASSAGE_CHARS:
            windows.append(_Window(index, start, source.sentences[start:position]))
            start, size = position, 0
        size += len(sentence) + 1
    if start < len(source.sentences):
        windows.append(_Window(index, start, source.sentences[start:]))
    return windows


def relevant_passages(
    question: str, sources: Sequence[Source], *, max_chars: int = 6_000
) -> list[Passage]:
    """The parts of the sources that match the question best, in the order of the sources."""
    windows = [window for index, source in enumerate(sources) for window in _windows(index, source)]
    for window in windows:
        window.terms = Counter(_terms(" ".join(window.sentences)))
    wanted = set(_terms(question))
    spread = Counter(term for window in windows for term in wanted & window.terms.keys())
    weights = {
        term: math.log(1 + (len(windows) - count + 0.5) / (count + 0.5))
        for term, count in spread.items()
    }
    average = sum(window.terms.total() for window in windows) / max(len(windows), 1)
    for window in windows:
        length = 1 - _B + _B * window.terms.total() / max(average, 1)
        window.score = sum(
            weight * window.terms[term] * (_K1 + 1) / (window.terms[term] + _K1 * length)
            for term, weight in weights.items()
        )
    best = max((window.score for window in windows), default=0.0)
    if best <= 0:
        return []
    ranked = sorted(
        (window for window in windows if window.score >= _RELATIVE_THRESHOLD * best),
        key=lambda window: -window.score,
    )
    # First no source gets more than half of the room; what is left is then filled up.
    chosen: list[_Window] = []
    used: Counter[int] = Counter()
    for share in (max_chars // 2, max_chars):
        for window in ranked:
            fits = used.total() + window.size <= max_chars
            if window not in chosen and fits and used[window.source] + window.size <= share:
                chosen.append(window)
                used[window.source] += window.size
    return _join(sorted(chosen, key=lambda window: (window.source, window.start)), sources)


def _join(windows: Iterable[_Window], sources: Sequence[Source]) -> list[Passage]:
    passages: list[Passage] = []
    for window in windows:
        source = sources[window.source]
        last = passages[-1] if passages else None
        if last and last.source is source and last.start + len(last.sentences) == window.start:
            passages[-1] = Passage(source, last.start, last.sentences + window.sentences)
        else:
            passages.append(Passage(source, window.start, window.sentences))
    return passages
