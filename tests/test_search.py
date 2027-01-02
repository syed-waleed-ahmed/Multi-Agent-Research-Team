"""Tests for web-search providers, sanitisation, and source collection."""

from __future__ import annotations

import json

import httpx
import pytest

from research_team.exceptions import ConfigError, RateLimitExceededError, WorkflowError
from research_team.search import (
    FallbackSearch,
    SearchResult,
    SerperSearch,
    TavilySearch,
    build_search_provider,
    clean_text,
    normalize_url,
    safe_url,
)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://Example.com/a?b=1#frag", "https://example.com/a?b=1"),
        ("http://example.com", "http://example.com"),
        ("javascript:alert(1)", None),
        ("data:text/html,hi", None),
        ("ftp://example.com/file", None),
        ("/relative/path", None),
        ("https://user:pass@example.com/", None),
        ("", None),
        (None, None),
    ],
)
def test_safe_url(value, expected):
    assert safe_url(value) == expected


def test_normalize_url_ignores_www_case_and_trailing_slash():
    assert normalize_url("https://WWW.Example.com/Path/") == normalize_url(
        "http://example.com/Path"
    )


def test_clean_text_strips_control_chars_and_truncates():
    assert clean_text("a\x00b\n\n  c", 100) == "ab c"
    assert clean_text("x" * 50, 10).endswith("…")
    assert len(clean_text("x" * 50, 10)) == 10


def test_serper_parses_and_filters_results():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["X-API-KEY"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "title": "Good",
                        "link": "https://good.example/a",
                        "snippet": "s",
                        "date": "Jan 1",
                    },
                    {"title": "Bad", "link": "javascript:evil()", "snippet": "x"},
                ]
            },
        )

    results = SerperSearch("serper-key", client=_client(handler)).search("q", num_results=5)

    assert seen == {
        "url": "https://google.serper.dev/search",
        "key": "serper-key",
        "body": {"q": "q", "num": 5},
    }
    assert [r.url for r in results] == ["https://good.example/a"]
    assert results[0].published == "Jan 1"
    assert results[0].provider == "serper"


@pytest.mark.parametrize(
    ("answer", "url"),
    [
        (
            httpx.Response(302, headers={"location": "https://docs.example.org/guide#top"}),
            "https://docs.example.org/guide",
        ),
        (httpx.Response(302, headers={"location": "javascript:evil()"}), None),
        (httpx.Response(302, headers={"location": "https://www.google.com/sorry/index"}), None),
        (httpx.Response(200, text="a page"), None),
        (httpx.ConnectError("no connection"), None),
    ],
)
def test_a_google_redirect_becomes_the_address_of_its_page(answer, url):
    redirect = "https://www.google.com/goto?url=CAESaQ&gsessionid=x"
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "google.serper.dev":
            links = [redirect, "https://plain.example/a"]
            return httpx.Response(200, json={"organic": [{"title": "T", "link": u} for u in links]})
        asked.append(str(request.url))
        if isinstance(answer, Exception):
            raise answer
        return answer

    results = SerperSearch("k", client=_client(handler)).search("q", num_results=5)

    assert [result.url for result in results] == [url or redirect, "https://plain.example/a"]
    assert asked == [redirect]  # neither the page behind it nor the other result


def test_tavily_parses_results():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer tk"
        return httpx.Response(
            200, json={"results": [{"title": "T", "url": "https://t.example", "content": "c"}]}
        )

    results = TavilySearch("tk", client=_client(handler)).search("q", num_results=3)
    assert results[0].snippet == "c"


@pytest.mark.parametrize(
    ("status", "error"), [(429, RateLimitExceededError), (401, WorkflowError), (500, WorkflowError)]
)
def test_http_errors_are_typed(status, error, monkeypatch):
    monkeypatch.setattr("research_team.search._RETRY_SECONDS", 0)
    provider = SerperSearch("k", client=_client(lambda r: httpx.Response(status, json={})))
    with pytest.raises(error):
        provider.search("q", num_results=1)


def _lost(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("getaddrinfo failed")


@pytest.mark.parametrize("failure", [_lost, lambda request: httpx.Response(502)])
def test_a_failure_of_a_moment_does_not_lose_the_search(failure, monkeypatch):
    monkeypatch.setattr("research_team.search._RETRY_SECONDS", 0)
    page = {"title": "T", "link": "https://t.example", "snippet": "s"}
    answers = iter([failure, lambda request: httpx.Response(200, json={"organic": [page]})])

    found = SerperSearch("k", client=_client(lambda r: next(answers)(r))).search("q", num_results=3)

    assert [result.title for result in found] == ["T"]


def test_a_search_that_took_too_long_is_not_repeated():
    requests = []

    def slow(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.ReadTimeout("too slow")

    with pytest.raises(WorkflowError, match="too slow"):
        SerperSearch("k", client=_client(slow)).search("q", num_results=3)
    assert len(requests) == 1


@pytest.mark.parametrize(("search", "key"), [(SerperSearch, "organic"), (TavilySearch, "results")])
def test_an_answer_of_another_shape_is_a_failed_search(search, key):
    """Only then does the next provider get its turn."""

    def results(answer):
        client = _client(lambda r: httpx.Response(200, json=answer))
        return search("k", client=client).search("q", num_results=1)

    for answer in ([{"title": "T"}], "busy", {key: "none"}, {key: {"title": "T"}}):
        with pytest.raises(WorkflowError, match="unexpected answer"):
            results(answer)
    for nothing in ({}, {key: None}, {key: []}):
        assert results(nothing) == []
    page = {"title": "T", "link": "https://ok.example", "url": "https://ok.example"}
    assert [found.title for found in results({key: ["ad", None, page]})] == ["T"]


def test_fallback_search_moves_to_next_provider():
    failing = SerperSearch("k", client=_client(lambda r: httpx.Response(429)))
    working = TavilySearch(
        "k",
        client=_client(
            lambda r: httpx.Response(
                200, json={"results": [{"title": "T", "url": "https://ok.example"}]}
            )
        ),
    )
    results = FallbackSearch([failing, working]).search("q", num_results=1)
    assert results[0].provider == "tavily"


class _Scripted:
    """A provider that answers with a list of results, or raises."""

    def __init__(self, name, answer):
        self.name = name
        self.answer = answer
        self.calls = 0

    def search(self, query, *, num_results):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_an_empty_answer_is_asked_again_from_the_next_provider():
    found = [SearchResult("T", "https://ok.example", "s")]
    first, second = _Scripted("a", []), _Scripted("b", found)

    assert FallbackSearch([first, second]).search("q", num_results=1) == found
    assert (first.calls, second.calls) == (1, 1)


@pytest.mark.parametrize("answers", [([], WorkflowError("down")), (WorkflowError("down"), [])])
def test_one_empty_answer_is_an_answer_even_if_the_other_provider_fails(answers):
    providers = [_Scripted(str(number), answer) for number, answer in enumerate(answers)]

    assert FallbackSearch(providers).search("q", num_results=1) == []


def test_fallback_search_raises_last_error_when_all_fail():
    failing = SerperSearch("k", client=_client(lambda r: httpx.Response(429)))
    with pytest.raises(RateLimitExceededError):
        FallbackSearch([failing]).search("q", num_results=1)


def test_build_search_provider_respects_order_and_keys():
    assert build_search_provider(serper_api_key="s", tavily_api_key="t").name == "serper+tavily"
    assert build_search_provider(tavily_api_key="t").name == "tavily"
    assert (
        build_search_provider(
            serper_api_key="s", tavily_api_key="t", order=("tavily", "serper")
        ).name
        == "tavily+serper"
    )
    with pytest.raises(ConfigError):
        build_search_provider()


def test_links_carry_no_tracking_parameters():
    url = "https://shop.example/a?id=7&srsltid=AfmBOoq&utm_source=x"

    assert safe_url(url) == "https://shop.example/a?id=7"
    assert safe_url("https://shop.example/a?gclid=1") == "https://shop.example/a"


def test_tracking_parameters_do_not_make_another_page():
    plain = normalize_url("https://example.com/page?id=7")

    assert normalize_url("https://example.com/page?utm_source=x&id=7&gclid=1") == plain
    assert normalize_url("https://example.com/page?id=8") != plain
