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
from dataclasses import asdict, dataclass, replace
from datetime import date
from enum import Enum
from itertools import zip_longest
from time import monotonic
from typing import Protocol
from urllib.parse import urlsplit

from .exceptions import WorkflowError
from .journal import Journal
from .logging_config import get_logger, in_context
from .pages import Page
from .progress import RunControl
from .search import Paper, SearchProvider, SearchResult, normalize_url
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
    #: Whether only the abstract of a paper was read.
    abstract: bool = False
    #: The day it was read, as an ISO date; empty if that was not noted.
    accessed: str = ""
    #: Whether an earlier run read it and this one did not. It then holds only the sentences
    #: that were kept (see :mod:`research_team.earlier`).
    kept: bool = False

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
            log.warning("A search failed: %s", exc)
            results = None
        if on_search is not None:
            on_search(query, -1 if results is None else len(results))
        return results

    if not queries:
        return []
    with ThreadPoolExecutor(min(WORKERS, len(queries)), thread_name_prefix="search") as pool:
        return list(pool.map(in_context(search), queries))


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
        kind = SourceKind.PAPER if result.paper else source_kind(result.url)
        leads.append(Lead(result, scores[key] * _WEIGHTS.get(kind, 1.0), kind))
    return sorted(leads, key=lambda lead: -lead.score)


def reading_order(
    questions: Sequence[Sequence[Lead]], *, per_site: int | None = 2, read: Iterable[str] = ()
) -> list[Lead]:
    """The pages to read, best first, with the questions taking turns.

    At most ``per_site`` pages come from one site, counting the addresses in ``read``,
    which are not read again. ``None`` sets no such limit.
    """
    done = {normalize_url(url): site_of(url) for url in read}
    seen, sites = set(done), Counter(done.values())
    order: list[Lead] = []

    def fresh(leads: Sequence[Lead]) -> Iterable[Lead]:
        for lead in leads:
            key, site = normalize_url(lead.result.url), site_of(lead.result.url)
            if key not in seen and (per_site is None or sites[site] < per_site):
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


# Archives keep the papers of many publishers, so there each paper stands for itself.
_ARCHIVES = {"arxiv.org", "doi.org", "pmc.ncbi.nlm.nih.gov", "pubmed.ncbi.nlm.nih.gov"}


def origin_of(source: Source) -> str:
    """What counts as one source: everything on a site, or a single paper in an archive."""
    paper = source.result.paper
    if paper and paper.doi:
        return f"doi.org/{paper.doi.lower()}"
    host = _host(source.url)
    if host not in _ARCHIVES:
        return site_of(source.url)
    path = urlsplit(source.url).path.strip("/").lower()
    if host == "arxiv.org":  # a paper has a page and a PDF, for each of its versions
        path = re.sub(r"v\d+$", "", path.rpartition("/")[2].removesuffix(".pdf"))
    return f"{host}/{path}"


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
_MAX_SENTENCE_CHARS = 500
_MAX_SENTENCES = 5_000
# Two pages that share this much of their text are one article on two sites.
_COPY_SHARE = 0.8
_COPY_MIN_SENTENCES = 5


#: A longer page is read again when a run continues, instead of being kept for that.
_MAX_KEPT_CHARS = 400_000


class Reader(Protocol):
    def read(self, url: str) -> Page: ...


def is_on_site(url: str, site: str) -> bool:
    """Whether a page belongs to a site: ``example.org`` includes ``docs.example.org``."""
    host = _host(url)
    return host == site or host.endswith(f".{site}")


def is_wanted(url: str, only: Sequence[str], blocked: Sequence[str]) -> bool:
    """Whether a page may be used when only some sites are wanted, or some are not."""
    if any(is_on_site(url, site) for site in blocked):
        return False
    return not only or any(is_on_site(url, site) for site in only)


class SiteSearch:
    """A search that is limited to some sites or leaves some out.

    The search engine is told, so that the places in its result are not wasted. Whether a
    page is used is decided here, because an engine may ignore it.
    """

    #: More would make the query longer than search engines read.
    _MAX_NAMED = 8

    def __init__(
        self,
        provider: SearchProvider,
        only: Sequence[str] = (),
        blocked: Sequence[str] = (),
        *,
        tell: bool = True,
    ) -> None:
        """``tell=False`` is for an engine that would take the filter for words to find."""
        self.name = provider.name
        self._provider = provider
        self._only = tuple(only)
        self._blocked = tuple(blocked)
        wanted = " OR ".join(f"site:{site}" for site in self._only[: self._MAX_NAMED])
        unwanted = " ".join(f"-site:{site}" for site in self._blocked[: self._MAX_NAMED])
        self._suffix = f" {wanted or unwanted}" if tell else ""

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        results = self._provider.search(query + self._suffix, num_results=num_results)
        return [r for r in results if is_wanted(r.url, self._only, self._blocked)]


class JournaledSearch:
    """A search provider that does not send a search again that has a result.

    ``kind`` tells the providers of a run apart: two of them can get the same query.
    """

    def __init__(self, provider: SearchProvider, journal: Journal, kind: str = "search") -> None:
        self.name = provider.name
        self._provider = provider
        self._journal = journal
        self._kind = kind

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        key = self._journal.key(self._kind, [query, num_results])
        kept = self._journal.get(key)
        if kept is not None:
            return [SearchResult.from_record(result) for result in kept]
        results = self._provider.search(query, num_results=num_results)
        self._journal.put(key, [result.to_record() for result in results])
        return results


class JournaledReader:
    """A reader that gives back a page as it was when the run first saw it.

    The sentences of a page are numbered, and a model's answer names numbers. A page that
    changed in the meantime would turn every later question into a new one.
    """

    def __init__(self, reader: Reader, journal: Journal) -> None:
        self._reader = reader
        self._journal = journal

    def read(self, url: str) -> Page:
        key = self._journal.key("page", url)
        kept = self._journal.get(key)
        if kept is not None:
            return Page(**{**kept, "paper": Paper.from_dict(kept.get("paper"))})
        page = self._reader.read(url)
        page = replace(page, accessed=page.accessed or date.today().isoformat())
        if len(page.text) <= _MAX_KEPT_CHARS:
            paper = page.paper.to_dict() if page.paper else None
            self._journal.put(key, {**asdict(page), "paper": paper})
        return page


def split_page(text: str) -> tuple[str, ...]:
    """The sentences of a page; a heading, a table row or a line of code counts as one."""
    parts: list[str] = []
    for line in text.splitlines():
        for sentence in sentences(line):
            at, end = 0, len(sentence)
            while end - at > _MAX_SENTENCE_CHARS:
                cut = sentence.rfind(" ", at + 1, at + _MAX_SENTENCE_CHARS)
                cut = cut if cut > 0 else at + _MAX_SENTENCE_CHARS
                parts.append(sentence[at:cut].strip())
                at = cut + (sentence[cut] == " ")
            parts.append(sentence[at:].strip())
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
    known: Sequence[Source] = (),
) -> Reading:
    """Read pages in the given order until ``wanted`` of them gave text.

    A page that cannot be read is replaced by the next one. ``on_read`` gets each page
    as it arrives, with the reason if it gave nothing. A copy of a page in ``known`` is
    left out like a copy among the new ones.
    """
    deadline = monotonic() + seconds
    found: dict[int, Source] = {}
    failed: dict[int, str] = {}
    running: dict[Future[Source | str], int] = {}

    def read(lead: Lead) -> Source | str:
        result = lead.result
        if result.abstract:
            page = Page(result.url, text=result.abstract, abstract=True)
        else:
            page = reader.read(result.url)
        if not page.ok:
            return page.error
        if len(page.text) < MIN_PAGE_CHARS:
            return "hardly any text"
        if page.paper and not result.paper:
            published = result.published or page.paper.year or None
            result = replace(result, paper=page.paper, published=published)
        accessed = page.accessed or date.today().isoformat()
        return Source(result, lead.kind, split_page(page.text), page.abstract, accessed)

    def settle(index: int, outcome: Source | str) -> None:
        if isinstance(outcome, str):
            failed[index] = outcome
            log.info("Page not used: %s (%s)", _host(leads[index].result.url), outcome)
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
                running[pool.submit(in_context(read), leads[following])] = following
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
        original = next((o for o in (*known, *sources) if _is_copy(source, o)), None)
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
_RELATIVE_THRESHOLD = 0.35
_K1, _B = 1.2, 0.75  # the usual values of BM25
# Shorter lines are mostly menus, tables of contents and captions.
_PROSE_LINE_CHARS = 40
_QUESTION_WORDS = frozenset(
    "about any between compared did do does during how if much many no should so such than what "
    "where who whom whose why would could been being but they them we our us i".split()
)
_SUFFIXES = (
    *("ations", "ation", "encies", "ency", "ances", "ance", "ences", "ence", "ments", "ment"),
    *("ings", "ing", "ers", "er", "ed", "ent", "ant", "ly", "ies", "es", "s", "e", "y"),
)


def _term(word: str) -> str:
    """A word without its ending, so that ``concurrent`` finds ``concurrency``."""
    if len(word) <= 3 or not word.isalpha():
        return word
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word.removesuffix("s")


def _terms(text: str) -> list[str]:
    return [_term(word) for word in words(text) if word not in STOPWORDS | _QUESTION_WORDS]


class _Bm25:
    """How well a text has the words of a question, seen against all texts it is among."""

    def __init__(self, wanted: set[str], texts: Sequence[Counter[str]]) -> None:
        spread = Counter(term for terms in texts for term in wanted & terms.keys())
        count = len(texts)
        self._rarity = {t: math.log(1 + (count - n + 0.5) / (n + 0.5)) for t, n in spread.items()}
        self._average = sum(terms.total() for terms in texts) / max(count, 1)

    def score(self, terms: Counter[str]) -> float:
        length = 1 - _B + _B * terms.total() / max(self._average, 1)
        return sum(
            value * terms[term] * (_K1 + 1) / (terms[term] + _K1 * length)
            for term, value in self._rarity.items()
        )


def rank_texts(question: str, texts: Sequence[str]) -> list[int]:
    """The positions of short texts, the one that fits the question best first."""
    found = [Counter(_terms(text)) for text in texts]
    fit = _Bm25(set(_terms(question)), found)
    return sorted(range(len(texts)), key=lambda position: -fit.score(found[position]))


def overlap(wanted: str, text: str) -> float:
    """The share of the main words of ``wanted`` that ``text`` has too."""
    terms = set(_terms(wanted))
    return len(terms & set(_terms(text))) / len(terms) if terms else 0.0


@dataclass(eq=False)
class _Window:
    source: Source
    start: int
    sentences: tuple[str, ...]
    terms: Counter[str]
    #: What its place on the page and its form say for it, before any question is asked.
    weight: float = 1.0

    @property
    def size(self) -> int:
        return sum(len(sentence) + 1 for sentence in self.sentences)


def _windows(source: Source) -> list[_Window]:
    """The source cut into passages that end where a sentence ends."""
    cuts = [0]
    size = 0
    for position, sentence in enumerate(source.sentences):
        if size and size + len(sentence) > _PASSAGE_CHARS:
            cuts.append(position)
            size = 0
        size += len(sentence) + 1
    windows: list[_Window] = []
    prose_before = 0
    for start, end in zip(cuts, [*cuts[1:], len(source.sentences)], strict=True):
        part = source.sentences[start:end]
        long = sum(len(line) for line in part if len(line) >= _PROSE_LINE_CHARS)
        prose = long / max(sum(map(len, part)), 1)
        weight = 0.5 + 0.5 * prose
        if prose > 0.6:
            # A page says first what matters most.
            weight *= 1 + 1 / (1 + prose_before)
            prose_before += 1
        windows.append(_Window(source, start, part, Counter(_terms(" ".join(part))), weight))
    return windows


class PassageIndex:
    """The pages of a run, searched by one question after the other.

    BM25 over passages of about a hundred words. A passage that was handed out is not
    handed out again: the questions of a run share their main terms, and without this
    they would all get the same introductions.
    """

    def __init__(self, sources: Iterable[Source] = ()) -> None:
        self.sources: list[Source] = []
        self._windows: list[_Window] = []
        self._used: set[int] = set()
        self.add(sources)

    def add(self, sources: Iterable[Source]) -> None:
        for source in sources:
            self.sources.append(source)
            self._windows += _windows(source)

    def select(
        self,
        question: str,
        *,
        ranking: Sequence[str] = (),
        max_chars: int = 8_000,
        again: bool = False,
    ) -> list[Passage]:
        """The unused passages that answer ``question`` best, in the order of the pages.

        ``ranking`` holds the addresses a search engine returned for the question, best
        first. Its judgement counts too: it knows which page is the original source.
        With ``again``, passages that were handed out before count as well.
        """
        windows = [window for window in self._windows if again or id(window) not in self._used]
        scores = self._scores(set(_terms(question)), windows, ranking)
        best = max(scores.values(), default=0.0)
        if best <= 0:
            return []
        ranked = sorted(
            (window for window in windows if scores[id(window)] >= _RELATIVE_THRESHOLD * best),
            key=lambda window: -scores[id(window)],
        )
        # First no page gets more than half of the room; what is left is then filled up.
        chosen: dict[int, _Window] = {}
        room: Counter[str] = Counter()
        for share in (max_chars // 2, max_chars):
            for window in ranked:
                url, size = window.source.url, window.size
                if (
                    id(window) not in chosen
                    and room.total() + size <= max_chars
                    and room[url] + size <= share
                ):
                    chosen[id(window)] = window
                    room[url] += size
        order = {id(window): position for position, window in enumerate(self._windows)}
        self._used |= chosen.keys()
        return _join(sorted(chosen.values(), key=lambda window: order[id(window)]))

    def _scores(
        self, wanted: set[str], windows: Sequence[_Window], ranking: Sequence[str]
    ) -> dict[int, float]:
        fit = _Bm25(wanted, [window.terms for window in self._windows])
        ranks = {normalize_url(url): rank for rank, url in reversed(list(enumerate(ranking)))}
        scores: dict[int, float] = {}
        for window in windows:
            rank = ranks.get(normalize_url(window.source.url))
            trust = 1.0 if rank is None else 1 + 1 / (1 + rank)
            scores[id(window)] = fit.score(window.terms) * window.weight * trust
        return scores


def _join(windows: Iterable[_Window]) -> list[Passage]:
    passages: list[Passage] = []
    for window in windows:
        last = passages[-1] if passages else None
        if (
            last
            and last.source is window.source
            and last.start + len(last.sentences) == window.start
        ):
            passages[-1] = Passage(last.source, last.start, last.sentences + window.sentences)
        else:
            passages.append(Passage(window.source, window.start, window.sentences))
    return passages
