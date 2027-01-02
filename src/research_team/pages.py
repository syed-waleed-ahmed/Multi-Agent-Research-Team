"""Guarded reader for web pages that come from search results.

The addresses come from search results, so they are untrusted:

* only ``http(s)`` on the default ports, without credentials;
* the host is resolved first and refused if *any* of its addresses is not public,
  and the connection then goes to the address that was checked, so a second DNS
  answer cannot redirect it to an internal service;
* every page gets a connection of its own: kept connections are found again by
  address, so two sites behind one address would share one, and the certificate
  would have been checked for the first name only;
* redirects are followed by hand, a few times, and every hop passes the same checks;
* only text types are read, and only the first part of a very large page. Compressed
  pages are unpacked here, no further than that part: a few hundred bytes can stand for
  gigabytes;
* the connection is cut when the time for a page is over, however slowly a server sends
  and whatever it is sending;
* text that the page hides from its readers is left out, because that is where most
  instructions aimed at language models are put;
* the work on a page grows with its length and no faster, whatever it contains. Python
  runs one thread at a time, so a page that is slow to take apart would stop everybody.

A failure is a value (:attr:`Page.error`), not an exception: a page that cannot be
read is an outcome the caller has to report.
"""

from __future__ import annotations

import codecs
import contextlib
import ipaddress
import re
import socket
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

from .calls import outgoing
from .search import Paper, safe_url
from .text import visible

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx

MAX_PAGE_BYTES = 2_000_000
MAX_REDIRECTS = 4
#: For one connection attempt or one silence; ``max_seconds`` bounds the whole page.
_TIMEOUT_SECONDS = 15.0
MAX_PAGE_SECONDS = 30.0
_TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/markdown")
_REDIRECTS = {301, 302, 303, 307, 308}
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; research-reader/1.0)",
    "Accept": "text/html,application/xhtml+xml,text/plain,text/markdown;q=0.9",
    "Accept-Encoding": "gzip",
    "Accept-Language": "en",
    "Connection": "close",
}


@dataclass(frozen=True)
class Page:
    """The readable text of one page, or the reason there is none."""

    url: str
    text: str = ""
    error: str = ""
    #: Whether the text is the abstract of a paper and not all that the page says.
    abstract: bool = False
    #: What is known about the paper on this page.
    paper: Paper | None = None
    #: The day it was read, as an ISO date; empty means now.
    accessed: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


class _Refused(Exception):
    """A page that must not or cannot be read; the message is the reason."""


def resolve_host(host: str) -> list[str]:
    """Every address ``host`` resolves to."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


#: The addresses that IPv6 hands out for the public internet. What lies outside of it can
#: carry an IPv4 address of this network, such as ``64:ff9b::10.0.0.5``.
_PUBLIC_IPV6 = ipaddress.ip_network("2000::/3")


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is None:
            return ip.is_global and ip in _PUBLIC_IPV6
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class _TimeLimit:
    """Cuts the connections of one page when its time is over.

    The timeouts of an HTTP client start again with every byte that arrives, so a server
    that sends one byte now and then would hold a reader for ever.
    """

    def __init__(self, seconds: float) -> None:
        self.over = False
        self._sockets: list[socket.socket] = []
        self._timer = threading.Timer(seconds, self._cut)
        self._timer.daemon = True

    def __enter__(self) -> _TimeLimit:
        self._timer.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._timer.cancel()

    def trace(self, event: str, info: dict[str, Any]) -> None:
        """Gets every step of a connection from the HTTP client."""
        if event in {"connection.connect_tcp.complete", "connection.start_tls.complete"}:
            self._sockets.append(info["return_value"].get_extra_info("socket"))
            if self.over:
                self._cut()

    def _cut(self) -> None:
        self.over = True
        for connection in self._sockets:
            with contextlib.suppress(OSError):
                # Not the method of a TLS socket, which would first change its own state.
                socket.socket.shutdown(connection, socket.SHUT_RDWR)


def _site(url: str) -> str:
    """The host alone, for the log: the rest of an address can hold words of the topic."""
    try:
        return urlsplit(url).hostname or "?"
    except ValueError:
        return "?"


class PageReader:
    """Reads public web pages as plain text; safe to share between threads."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        resolve: Callable[[str], list[str]] = resolve_host,
        max_bytes: int = MAX_PAGE_BYTES,
        max_seconds: float = MAX_PAGE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        import httpx

        # trust_env=False: a proxy would resolve the host itself and undo the check.
        self._client = client or httpx.Client(timeout=_TIMEOUT_SECONDS, trust_env=False)
        self._resolve = resolve
        self._max_bytes = max_bytes
        self._max_seconds = max_seconds
        self._clock = clock

    def close(self) -> None:
        self._client.close()

    def read(self, url: str) -> Page:
        """The page behind ``url``; never raises for a page that cannot be read."""
        with outgoing("page", _site(url), service=False) as call:
            page = self._page(url)
            call.outcome = page.error or call.outcome
        return page

    def _page(self, url: str) -> Page:
        import httpx

        with _TimeLimit(self._max_seconds) as limit:
            try:
                text = self._read(url, limit)
            except _Refused as exc:
                return Page(url, error=str(exc))
            except Exception as exc:  # whatever an untrusted server managed to break
                slow = limit.over or isinstance(exc, httpx.TimeoutException)
                return Page(url, error="took too long" if slow else type(exc).__name__)
        if limit.over:  # a cut connection can look like the end of the page
            return Page(url, error="took too long")
        return Page(url, text=text) if text else Page(url, error="no readable text")

    def _read(self, url: str, limit: _TimeLimit) -> str:
        import httpx

        deadline = self._clock() + self._max_seconds
        for _ in range(MAX_REDIRECTS + 1):
            request = self._request(url)
            request.extensions["trace"] = limit.trace
            left = max(deadline - self._clock(), 0.1)
            request.extensions["timeout"] = httpx.Timeout(min(_TIMEOUT_SECONDS, left)).as_dict()
            response = self._client.send(request, stream=True, follow_redirects=False)
            try:
                if response.status_code in _REDIRECTS and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise _Refused(f"HTTP {response.status_code}")
                return self._text(response, deadline)
            finally:
                response.close()
        raise _Refused("too many redirects")

    def _request(self, url: str) -> httpx.Request:
        import httpx

        safe = safe_url(url)
        if safe is None:
            raise _Refused("not a public web address")
        parts = urlsplit(safe)
        # DNS, TLS and the Host header take the ASCII form of a name such as bücher.example.
        host = httpx.URL(safe).raw_host.decode("ascii")
        try:
            port = parts.port
        except ValueError:
            raise _Refused("not a public web address") from None
        if port not in (None, 443 if parts.scheme == "https" else 80):
            raise _Refused("not a public web address")
        try:
            addresses = self._resolve(host)
        except (OSError, UnicodeError):
            raise _Refused("host not found") from None
        if not addresses:
            raise _Refused("host not found")
        if not all(_is_public(address) for address in addresses):
            raise _Refused("address is not public")
        address = addresses[0]
        target = f"[{address}]" if ":" in address else address
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        return self._client.build_request(
            "GET",
            f"{parts.scheme}://{target}{path}",
            headers={**_HEADERS, "Host": host},
            # TLS still verifies the certificate against the name, not the address.
            extensions={"sni_hostname": host},
        )

    def _text(self, response: httpx.Response, deadline: float) -> str:
        kind = response.headers.get("content-type", "").partition(";")[0].strip().lower()
        if kind not in _TEXT_TYPES:
            raise _Refused(f"not text ({kind or 'unknown type'})")
        # Taken out of the headers, so that the client hands over the bytes as they came.
        packing = response.headers.pop("content-encoding", "").strip().lower()
        if packing not in {"", "identity", "gzip", "x-gzip"}:
            raise _Refused(f"unknown compression ({packing})")
        body = bytearray()
        for chunk in _unpacked(response.iter_bytes(), self._max_bytes, packing.endswith("gzip")):
            body += chunk
            if len(body) >= self._max_bytes:
                break
            if self._clock() > deadline:
                raise _Refused("took too long")
        source = _decode(bytes(body[: self._max_bytes]), response.charset_encoding)
        return html_to_text(source) if "html" in kind else _tidy(source)


def _unpacked(chunks: Iterator[bytes], room: int, packed: bool) -> Iterator[bytes]:
    """The parts of a body, unpacked as far as there is ``room``."""
    gzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
    for chunk in chunks:
        part = gzip.decompress(chunk, room) if packed else chunk
        room -= len(part)
        yield part
        if room <= 0:  # which zlib would take for "no limit"
            return


_META_CHARSET = re.compile(rb"<meta[^>]{0,200}?charset\s*=\s*[\"']?\s*([\w.:-]{1,40})", re.I)
#: Text encodings of Python that no page is written in; some take very long to decode.
_NO_CHARSETS = {"punycode", "idna", "unicode-escape", "raw-unicode-escape", "undefined"}


def _decode(body: bytes, charset: str | None) -> str:
    """The text of a page, in the encoding that its server or its first lines name."""
    if body.startswith(codecs.BOM_UTF8):
        charset = "utf-8"
    elif not charset:
        declared = _META_CHARSET.search(body[:2048])
        charset = declared.group(1).decode("ascii", "replace") if declared else "utf-8"
    try:
        if codecs.lookup(charset).name not in _NO_CHARSETS:
            return body.decode(charset, "replace")
    except LookupError:  # no encoding at all, or one between other things than bytes and text
        pass
    return body.decode("utf-8", "replace")


# --------------------------------------------------------------------------- #
# HTML to text
# --------------------------------------------------------------------------- #
_SKIPPED = {
    *("script", "style", "noscript", "template", "svg", "head", "nav", "footer", "form"),
    *("select", "textarea", "iframe", "object"),
}
# Elements without an end tag: one of them that is hidden hides nothing after it.
_VOID = {
    *("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"),
    *("source", "track", "wbr"),
}
_HIDING_STYLE = re.compile(
    r"display:none|visibility:hidden|font-size:0(?![.\d])(?:[a-z%]*)(?:;|!|$)"
    r"|(?<![\w-])(?:left|top|text-indent):-\d{3,}"
)
# React streams late parts of a page in hidden elements and moves them into place.
_STREAMED_ID = re.compile(r"S:[0-9a-f]+")
_BLOCKS = {
    *("p", "div", "section", "article", "main", "header", "aside", "br", "hr", "pre"),
    *("h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd"),
    *("table", "tr", "blockquote", "figure", "figcaption", "details", "summary"),
}


def _is_hidden(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
    """Whether the page's own markup keeps this element from its readers.

    Styles in separate files are not looked up, and ``opacity:0`` does not count:
    animation libraries send ordinary text that way and fade it in.
    """
    values = {name: value or "" for name, value in attrs}
    if "hidden" in values and not _STREAMED_ID.fullmatch(values.get("id", "")):
        return True
    if values.get("aria-hidden", "").lower() == "true":
        return True
    if tag == "dialog" and "open" not in values:
        return True
    return bool(_HIDING_STYLE.search("".join(values.get("style", "").lower().split())))


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping: str | None = None
        self._depth = 0
        self._code = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping == "p" and tag in _BLOCKS:
            self._skipping = None  # a paragraph ends where the next block starts
        if self._skipping:
            self._depth += tag == self._skipping
        elif tag in _SKIPPED or (tag not in _VOID and _is_hidden(tag, attrs)):
            self._skipping, self._depth = tag, 1
        elif tag in _BLOCKS:
            self._code += tag == "pre"
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._skipping:
            self._depth -= tag == self._skipping
            if self._depth <= 0:
                self._skipping = None
        elif tag in _BLOCKS:
            self._code = max(0, self._code - (tag == "pre"))
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            # Outside code, a line break in the source is a space to the reader.
            self.parts.append(data if self._code else re.sub(r"\s+", " ", data))


def _tidy(text: str) -> str:
    text = visible(text)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def _without_comments(source: str) -> str:
    """The page without its comments; one that never ends hides the rest, as in a browser."""
    parts = []
    at = 0
    while (start := source.find("<!--", at)) >= 0:
        parts.append(source[at:start])
        end = source.find("-->", start + 2)  # "<!-->" is a whole comment
        if end < 0:
            return "".join(parts)
        at = end + 3
    return "".join([*parts, source[at:]])


def html_to_text(source: str) -> str:
    """The visible text of an HTML page, one block per line."""
    extractor = _TextExtractor()
    extractor.feed(_without_comments(source))
    extractor.close()
    return _tidy("".join(extractor.parts))
