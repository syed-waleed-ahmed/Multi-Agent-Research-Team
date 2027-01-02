"""Web search providers, source collection, and the agent-facing search tool.

Design notes
------------
* **Provider abstraction.** :class:`SearchProvider` is a tiny protocol with two
  HTTP implementations here (Serper and Tavily) and one for papers in
  :mod:`research_team.scholar`. :class:`FallbackSearch` tries Serper and Tavily in
  order, so a run goes on when one provider's free quota is
  exhausted.
* **No arbitrary outbound requests (SSRF).** The engine only ever calls the
  fixed, hard-coded provider endpoints below, and ``www.google.com`` to ask where
  one of Google's own redirect links leads. It never opens the pages that come
  from user input or from search results, so a malicious topic or web page
  cannot make the server request internal addresses.
* **Untrusted content handling.** Search results are third-party text. They
  are truncated, stripped of control characters, and wrapped in an explicit
  "untrusted data" envelope before the model sees them, and the agent is told
  never to follow instructions found inside them.
* **Honest sourcing.** Every result actually returned by a provider is
  recorded in a :class:`SourceCollector`. The final report lists those sources
  as "retrieved by web search"; nothing is ever labelled as independently
  verified.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import quote, urlsplit, urlunsplit

from .calls import outgoing
from .exceptions import ConfigError, RateLimitExceededError, WorkflowError
from .logging_config import get_logger
from .text import visible

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx


log = get_logger("search")

SERPER_ENDPOINT = "https://google.serper.dev/search"
TAVILY_ENDPOINT = "https://api.tavily.com/search"
_GOOGLE_REDIRECT = "https://www.google.com/goto?"

_MAX_QUERY_CHARS = 300
_MAX_SNIPPET_CHARS = 400
_MAX_TITLE_CHARS = 200
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Paper:
    """What PubMed or a scholarly index states about a paper; what it leaves open is empty."""

    title: str = ""
    doi: str = ""
    #: Persons, as "First Last" or "Last, First"; the last entry is "others" if there are more.
    authors: tuple[str, ...] = ()
    #: Authors that are a group, such as the organisation behind a trial.
    groups: tuple[str, ...] = ()
    year: str = ""
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "authors": list(self.authors), "groups": list(self.groups)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> Paper | None:
        if not data:
            return None
        own: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in data.items()}
        return cls(**own)


@dataclass(frozen=True)
class SearchResult:
    """One organic search result returned by a provider."""

    title: str
    url: str
    snippet: str
    published: str | None = None
    provider: str = ""
    query: str = ""
    #: The whole abstract of a paper, if the provider has it. It is then read instead of the page.
    abstract: str = ""
    paper: Paper | None = None

    def to_dict(self) -> dict[str, Any]:
        """The result as the API shows it, without the abstract and the details of a paper."""
        own = ("title", "url", "snippet", "published", "provider", "query")
        return {name: getattr(self, name) for name in own}

    def to_record(self) -> dict[str, Any]:
        """Everything, in a form that JSON keeps."""
        return {
            **self.to_dict(),
            "abstract": self.abstract,
            "paper": self.paper.to_dict() if self.paper else None,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> SearchResult:
        return cls(**{**record, "paper": Paper.from_dict(record.get("paper"))})


class SearchProvider(Protocol):
    """A search backend, for the web or for papers."""

    name: str

    def search(self, query: str, *, num_results: int) -> list[SearchResult]: ...


# --------------------------------------------------------------------------- #
# Sanitisation helpers
# --------------------------------------------------------------------------- #
def clean_text(value: Any, limit: int) -> str:
    """Collapse whitespace, drop what nobody can see and truncate to ``limit``."""
    text = visible(_CONTROL_CHARS.sub("", str(value or "")))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# Parameters that only tell a site where a visitor came from.
_TRACKING = re.compile(
    r"(?:utm_\w+|gclid|fbclid|msclkid|mc_cid|mc_eid|igshid|srsltid)(?:=|$)", re.I
)


def _without_tracking(query: str) -> str:
    return "&".join(part for part in query.split("&") if not _TRACKING.match(part))


_ENDS_LINK = re.compile(r"[\s<>\"\\`|\x00-\x1f]")


def _linkable(part: str) -> str:
    """A part of an address as it can stand in a Markdown link."""
    open_ = 0
    for char in part:
        open_ += (char == "(") - (char == ")")
        if open_ < 0:
            break
    pattern = re.compile(rf"{_ENDS_LINK.pattern}|[()]") if open_ else _ENDS_LINK
    return pattern.sub(lambda match: quote(match.group()), part)


def safe_url(value: Any) -> str | None:
    """Return a normalised http(s) URL, or ``None`` for anything else.

    Rejects ``javascript:``, ``data:``, relative and credential-bearing URLs so
    that a result can be rendered as a link without enabling script injection. Parameters
    that only track visitors are dropped, and characters that would end a link in Markdown
    are encoded: the owner of a page chooses its address, and a report links to it.
    """
    raw = str(value or "").strip()
    if not raw or len(raw) > 2048:
        return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    if parts.username or parts.password:
        return None
    if _ENDS_LINK.search(parts.netloc) or "(" in parts.netloc or ")" in parts.netloc:
        return None
    path, query = (_linkable(part) for part in (parts.path, _without_tracking(parts.query)))
    return urlunsplit((parts.scheme, parts.netloc.lower(), path, query, ""))


def normalize_url(url: str) -> str:
    """Canonical form used to compare URLs.

    Scheme, host case, ``www.``, a trailing slash and tracking parameters do not make
    another page.
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path.rstrip("/") or "/"
    query = _without_tracking(parts.query)
    return f"{host}{path}" + (f"?{query}" if query else "")


# --------------------------------------------------------------------------- #
# Providers
# --------------------------------------------------------------------------- #
#: Pause before a failed search is sent once more.
_RETRY_SECONDS = 1.0


class HttpProvider:
    """What the providers share: one request, one repetition, and errors with a clear reason."""

    name = "http"

    def __init__(self, api_key: str, *, timeout: float = 15.0, client: httpx.Client | None = None):
        if not api_key:
            raise ValueError(f"{self.name} search requires an API key.")
        self._api_key = api_key
        self._timeout = timeout
        self._client = client

    def _send(self, method: str, url: str, **content: Any) -> httpx.Response:
        import httpx

        if self._client is not None:
            return self._client.request(method, url, timeout=self._timeout, **content)
        # follow_redirects=False: never let a provider bounce us elsewhere.
        with httpx.Client(timeout=self._timeout, follow_redirects=False) as client:
            return client.request(method, url, **content)

    def _post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> Any:
        return self._ask("POST", url, json=json, headers=headers)

    def _ask(self, method: str, url: str, **content: Any) -> Any:
        """Send a search; once more after a failure that is over in a moment.

        A lost search is a question without an answer in the report, so it is worth a second.
        A timeout is not repeated: it has cost a run 15 seconds already.
        """
        import httpx

        with outgoing("search", self.name):
            for last in (False, True):
                try:
                    response = self._send(method, url, **content)
                except (httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                    if last:
                        raise WorkflowError(f"{self.name} search request failed: {exc}") from exc
                except httpx.HTTPError as exc:
                    raise WorkflowError(f"{self.name} search request failed: {exc}") from exc
                else:
                    if response.status_code < 500 or last:
                        break
                time.sleep(_RETRY_SECONDS)

            if response.status_code == 429:
                raise RateLimitExceededError(
                    f"{self.name} search rate limit reached.",
                    public_message="The web search provider's free quota or rate limit was reached.",
                )
            if response.status_code in (401, 403):
                raise WorkflowError(
                    f"{self.name} search rejected the API key (HTTP {response.status_code})."
                )
            if response.status_code >= 400:
                raise WorkflowError(f"{self.name} search failed with HTTP {response.status_code}.")
            try:
                return response.json()
            except ValueError as exc:
                raise WorkflowError(f"{self.name} search returned invalid JSON.") from exc

    def _items(self, payload: Any, key: str) -> list[dict[str, Any]]:
        """The results under ``key``; an answer of another shape is a failed search."""
        items = (payload.get(key) or []) if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise WorkflowError(f"{self.name} search returned an unexpected answer.")
        return [item for item in items if isinstance(item, dict)]


class SerperSearch(HttpProvider):
    """Google results via https://serper.dev (free signup credits, no card)."""

    name = "serper"

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        payload = self._post(
            SERPER_ENDPOINT,
            json={"q": query, "num": num_results},
            headers={"X-API-KEY": self._api_key, "Content-Type": "application/json"},
        )
        results: list[SearchResult] = []
        for item in self._items(payload, "organic")[:num_results]:
            url = safe_url(item.get("link"))
            if not url:
                continue
            results.append(
                SearchResult(
                    title=clean_text(item.get("title"), _MAX_TITLE_CHARS),
                    url=self._page_address(url),
                    snippet=clean_text(item.get("snippet"), _MAX_SNIPPET_CHARS),
                    published=clean_text(item.get("date"), 40) or None,
                    provider=self.name,
                    query=query,
                )
            )
        return results

    def _page_address(self, url: str) -> str:
        """The address behind one of Google's redirect links, or ``url`` itself.

        Some results are such a link: long, bound to a session, and useless as a
        source to a reader. Google is asked for the address; the page is not opened.
        """
        if not url.startswith(_GOOGLE_REDIRECT):
            return url
        import httpx

        try:
            if self._client is not None:
                response = self._client.get(url, timeout=5.0, follow_redirects=False)
            else:
                response = httpx.get(url, timeout=5.0, follow_redirects=False)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            log.warning("A Google redirect link could not be resolved: %s", exc)
            return url
        target = safe_url(response.headers.get("location"))
        if target is None or urlsplit(target).hostname == "www.google.com":
            return url
        return target


class TavilySearch(HttpProvider):
    """Results via https://tavily.com (free monthly credits, no card)."""

    name = "tavily"

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        payload = self._post(
            TAVILY_ENDPOINT,
            json={"query": query, "max_results": num_results, "search_depth": "basic"},
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )
        results: list[SearchResult] = []
        for item in self._items(payload, "results")[:num_results]:
            url = safe_url(item.get("url"))
            if not url:
                continue
            results.append(
                SearchResult(
                    title=clean_text(item.get("title"), _MAX_TITLE_CHARS),
                    url=url,
                    snippet=clean_text(item.get("content"), _MAX_SNIPPET_CHARS),
                    published=clean_text(item.get("published_date"), 40) or None,
                    provider=self.name,
                    query=query,
                )
            )
        return results


class FallbackSearch:
    """Try each provider in order; move on when one fails or finds nothing."""

    def __init__(self, providers: Sequence[SearchProvider]):
        if not providers:
            raise ValueError("At least one search provider is required.")
        self.providers = list(providers)
        self.name = "+".join(p.name for p in self.providers)

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        errors: list[WorkflowError] = []
        for provider in self.providers:
            try:
                results = provider.search(query, num_results=num_results)
            except WorkflowError as exc:
                log.warning("Search provider %s failed: %s", provider.name, exc)
                errors.append(exc)
                continue
            if results:
                return results
            log.info("Search provider %s found nothing", provider.name)
        if len(errors) == len(self.providers):
            raise errors[-1]
        return []


def build_search_provider(
    *,
    serper_api_key: str = "",
    tavily_api_key: str = "",
    order: Sequence[str] = ("serper", "tavily"),
) -> FallbackSearch:
    """Build a :class:`FallbackSearch` from whichever API keys are configured."""
    available: dict[str, Callable[[], SearchProvider]] = {}
    if serper_api_key:
        available["serper"] = lambda: SerperSearch(serper_api_key)
    if tavily_api_key:
        available["tavily"] = lambda: TavilySearch(tavily_api_key)
    providers = [available[name]() for name in order if name in available]
    if not providers:
        raise ConfigError(
            "No web search provider is configured (set SERPER_API_KEY or TAVILY_API_KEY)."
        )
    return FallbackSearch(providers)
