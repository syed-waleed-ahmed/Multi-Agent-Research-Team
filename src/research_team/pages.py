"""Guarded reader for the pages a report cites.

Used only by the claim check of the CLI and by the evaluation in ``evals/``. The
web server never imports it: SECURITY.md promises that the server does not fetch
URLs found in search results.

The addresses come from search results, so they are untrusted:

* only ``http(s)`` on the default ports, without credentials;
* the host is resolved first and refused if *any* of its addresses is not public,
  and the connection then goes to the address that was checked, so a second DNS
  answer cannot redirect it to an internal service;
* redirects are followed by hand, a few times, and every hop passes the same checks;
* only text types are read, and only the first part of a very large page.

A failure is a value (:attr:`Page.error`), not an exception: a page that cannot be
read is an outcome the caller has to report.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit

from .search import safe_url

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx

MAX_PAGE_BYTES = 2_000_000
MAX_REDIRECTS = 4
_TIMEOUT_SECONDS = 15.0
_TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/markdown")
_REDIRECTS = {301, 302, 303, 307, 308}
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; citation-check/1.0)",
    "Accept": "text/html,application/xhtml+xml,text/plain,text/markdown;q=0.9",
    "Accept-Language": "en",
}


@dataclass(frozen=True)
class Page:
    """The readable text of one page, or the reason there is none."""

    url: str
    text: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


class _Refused(Exception):
    """A page that must not or cannot be read; the message is the reason."""


def resolve_host(host: str) -> list[str]:
    """Every address ``host`` resolves to."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    return (mapped or ip).is_global and not ip.is_multicast


class PageReader:
    """Reads public web pages as plain text."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        resolve: Callable[[str], list[str]] = resolve_host,
    ) -> None:
        import httpx

        # trust_env=False: a proxy would resolve the host itself and undo the check.
        self._client = client or httpx.Client(timeout=_TIMEOUT_SECONDS, trust_env=False)
        self._resolve = resolve

    def read(self, url: str) -> Page:
        """The page behind ``url``; never raises for a page that cannot be read."""
        try:
            text = self._read(url)
        except _Refused as exc:
            return Page(url, error=str(exc))
        except Exception as exc:  # whatever an untrusted server managed to break
            return Page(url, error=type(exc).__name__)
        return Page(url, text=text) if text else Page(url, error="no readable text")

    def _read(self, url: str) -> str:
        for _ in range(MAX_REDIRECTS + 1):
            request = self._request(url)
            response = self._client.send(request, stream=True, follow_redirects=False)
            try:
                if response.status_code in _REDIRECTS and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise _Refused(f"HTTP {response.status_code}")
                return self._text(response)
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

    @staticmethod
    def _text(response: httpx.Response) -> str:
        kind = response.headers.get("content-type", "").partition(";")[0].strip().lower()
        if kind not in _TEXT_TYPES:
            raise _Refused(f"not text ({kind or 'unknown type'})")
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) >= MAX_PAGE_BYTES:
                break
        source = bytes(body[:MAX_PAGE_BYTES]).decode(response.encoding or "utf-8", "replace")
        return html_to_text(source) if "html" in kind else _tidy(source)


# --------------------------------------------------------------------------- #
# HTML to text
# --------------------------------------------------------------------------- #
_SKIPPED = {"script", "style", "noscript", "template", "svg", "head", "nav", "footer", "form"}
_BLOCKS = {
    *("p", "div", "section", "article", "main", "header", "aside", "br", "hr", "pre"),
    *("h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd"),
    *("table", "tr", "blockquote", "figure", "figcaption", "details", "summary"),
}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping: str | None = None
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping:
            self._depth += tag == self._skipping
        elif tag in _SKIPPED:
            self._skipping, self._depth = tag, 1
        elif tag in _BLOCKS:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._skipping:
            self._depth -= tag == self._skipping
            if self._depth <= 0:
                self._skipping = None
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)


def _tidy(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def html_to_text(source: str) -> str:
    """The visible text of an HTML page, one block per line."""
    extractor = _TextExtractor()
    extractor.feed(re.sub(r"<!--.*?-->", "", source, flags=re.DOTALL))
    extractor.close()
    return _tidy("".join(extractor.parts))
