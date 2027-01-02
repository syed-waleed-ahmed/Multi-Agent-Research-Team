"""Tests for papers: PubMed through its interface, OpenAlex, and what a run does with them.

The answers are written by hand after the shape of real ones; nothing is sent anywhere.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from research_team import scholar
from research_team.exceptions import RateLimitExceededError, WorkflowError
from research_team.journal import Journal
from research_team.pages import Page
from research_team.pipeline import LIMITS
from research_team.progress import EventType, ProgressEvent
from research_team.retrieval import SourceKind
from research_team.scholar import OpenAlexSearch, PubMedReader, build_paper_search, read_index
from research_team.search import Paper, SearchResult
from research_team.team import TeamSettings
from tests.test_journal import Store
from tests.test_pipeline import BLOG, GUIDE, TEXT, Models, Reader, Search, start
from tests.test_team import system

PUBMED = "https://pubmed.ncbi.nlm.nih.gov/1234567/"
CENTRAL = "https://pmc.ncbi.nlm.nih.gov/articles/PMC7654321/"

ARTICLE = """<?xml version="1.0" ?>
<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2025//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_250101.dtd">
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID Version="1">1234567</PMID>
<Article><Journal><JournalIssue><Volume>12</Volume><Issue>3</Issue>
<PubDate><Year>2019</Year><Month>Sep</Month></PubDate></JournalIssue>
<Title>Journal of Examples</Title></Journal>
<ArticleTitle>Effect of <i>exemplin</i> on resting pulse.</ArticleTitle>
<Pagination><StartPage>854</StartPage><EndPage>865</EndPage><MedlinePgn>854-65</MedlinePgn></Pagination>
<Abstract>
<AbstractText Label="BACKGROUND" NlmCategory="BACKGROUND">Exemplin is given to adults with a fast pulse.</AbstractText>
<AbstractText Label="RESULTS" NlmCategory="RESULTS">The pulse fell by 6&#x2009;beats per minute (p&lt;0&#xb7;01) in 342 patients.
It did not change in the group without exemplin.</AbstractText>
<CopyrightInformation>Copyright 2019 Nobody.</CopyrightInformation></Abstract>
<AuthorList CompleteYN="Y">
<Author ValidYN="Y"><LastName>de la Cruz</LastName><ForeName>Ana M</ForeName></Author>
<Author ValidYN="N"><LastName>dela Cruz</LastName><ForeName>Ana</ForeName></Author>
<Author ValidYN="Y"><LastName>Okafor</LastName><ForeName>B</ForeName></Author>
<Author ValidYN="Y"><CollectiveName>Exemplin Study Group</CollectiveName></Author>
</AuthorList>
<PublicationTypeList><PublicationType UI="D016428">Journal Article</PublicationType></PublicationTypeList>
</Article>
<OtherAbstract Language="spa"><AbstractText>La exemplina se administra.</AbstractText></OtherAbstract>
</MedlineCitation><PubmedData><ReferenceList><Reference><ArticleIdList>
<ArticleId IdType="doi">10.1000/another-paper</ArticleId></ArticleIdList></Reference></ReferenceList>
<ArticleIdList><ArticleId IdType="pubmed">1234567</ArticleId>
<ArticleId IdType="doi">10.1000/ex.2019.3</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>
"""
ABSTRACT = (
    "BACKGROUND:\n"
    "Exemplin is given to adults with a fast pulse.\n"
    "RESULTS:\n"
    "The pulse fell by 6 beats per minute (p<0·01) in 342 patients. "
    "It did not change in the group without exemplin."
)
FULL_TEXT = """<?xml version="1.0"?><!DOCTYPE pmc-articleset PUBLIC "-//NLM//DTD ARTICLE SET 2.0//EN" "https://dtd.nlm.nih.gov/ncbi/pmc/articleset/nlm-articleset-2.0.dtd">
<pmc-articleset><article><front><article-meta>
<abstract abstract-type="graphical"><p>A picture.</p></abstract>
<abstract><title>Abstract</title><sec><title>Methods</title><p>We asked <bold>40</bold> people.</p></sec>
<sec><title>Results</title><p>All of them answered.</p></sec></abstract>
</article-meta></front><body><p>The full text is not read.</p>"""  # cut off here: it is not needed


class NoPages:
    """The reader for all other pages, which must not be asked for a page of PubMed."""

    def __init__(self) -> None:
        self.read_urls: list[str] = []

    def read(self, url: str) -> Page:
        self.read_urls.append(url)
        return Page(url, text="a page")

    def close(self) -> None: ...


class Ncbi:
    """Answers requests with the next of some responses and remembers them."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def form(self, number: int = 0) -> dict[str, list[str]]:
        return parse_qs(self.requests[number].content.decode())


def xml(text: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/xml; charset=UTF-8"}, text=text)


@pytest.fixture(autouse=True)
def fresh_pace(monkeypatch):
    monkeypatch.setattr(scholar, "_PACE", scholar._Pace())


def pubmed(server: Ncbi, **options: Any) -> PubMedReader:
    client = httpx.Client(transport=httpx.MockTransport(server))
    return PubMedReader(NoPages(), client=client, sleep=lambda seconds: None, **options)


# --- PubMed --------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "archive", "number"),
    [
        (PUBMED, "pubmed", "1234567"),
        ("http://www.ncbi.nlm.nih.gov/pubmed/1234567", "pubmed", "1234567"),
        ("https://pubmed.ncbi.nlm.nih.gov/1234567/?dopt=Abstract#affiliation", "pubmed", "1234567"),
        ("https://pmc.ncbi.nlm.nih.gov/articles/PMC7654321/", "pmc", "7654321"),
        ("https://pmc.ncbi.nlm.nih.gov/articles/PMC7654321.2/pdf/x.pdf", "pmc", "7654321"),
        ("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7654321/", "pmc", "7654321"),
    ],
)
def test_an_article_is_asked_for_by_its_number_alone(url, archive, number):
    server = Ncbi(xml(ARTICLE))
    reader = pubmed(server)

    page = reader.read(url)

    assert page.url == url
    assert str(server.requests[0].url) == scholar.EFETCH_ENDPOINT
    assert server.form() == {
        "db": [archive],
        "id": [number],
        "retmode": ["xml"],
        "tool": ["research-reader"],
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://pubmed.ncbi.nlm.nih.gov/?term=exemplin",
        "https://pubmed.ncbi.nlm.nih.gov/help/",
        "https://pubmed.ncbi.nlm.nih.gov/1234567890123/",
        "https://pmc.ncbi.nlm.nih.gov/search/?term=x",
    ],
)
def test_the_other_pages_of_pubmed_are_neither_asked_for_nor_opened(url):
    server = Ncbi()
    reader = pubmed(server)

    assert reader.read(url).error == "not an article"
    assert server.requests == [] and reader._pages.read_urls == []


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.example.org/pubmed/1234567",
        "https://pubmed.ncbi.nlm.nih.gov.evil.example/1234567/",
        "https://pmc.ncbi.nlm.nih.gov.evil.example/articles/PMC1/",
        "https://www.ncbi.nlm.nih.gov/books/NBK25497/",
        "https://[broken",
    ],
)
def test_every_other_page_is_read_as_usual(url):
    server = Ncbi()
    reader = pubmed(server)

    assert reader.read(url).text == "a page"
    assert server.requests == [] and reader._pages.read_urls == [url]


def test_the_text_is_the_abstract_word_for_word():
    page = pubmed(Ncbi(xml(ARTICLE))).read(PUBMED)

    assert page.text == ABSTRACT
    assert page.abstract


def test_the_paper_is_described_by_what_pubmed_states():
    page = pubmed(Ncbi(xml(ARTICLE))).read(PUBMED)

    assert page.paper == Paper(
        title="Effect of exemplin on resting pulse",
        doi="10.1000/ex.2019.3",  # its own, not that of a reference
        authors=("de la Cruz, Ana M", "Okafor, B"),
        groups=("Exemplin Study Group",),
        year="2019",
        journal="Journal of Examples",
        volume="12",
        issue="3",
        pages="854-865",
    )


def test_what_pubmed_does_not_state_stays_empty():
    bare = (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><Article><Journal><JournalIssue>"
        "<PubDate><MedlineDate>1998 Dec-1999 Jan</MedlineDate></PubDate></JournalIssue></Journal>"
        "<Abstract><AbstractText>It works.</AbstractText></Abstract>"
        "<AuthorList CompleteYN='N'><Author><LastName>Wu</LastName></Author></AuthorList>"
        "</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
    )

    page = pubmed(Ncbi(xml(bare))).read(PUBMED)

    assert page.text == "It works."
    assert page.paper == Paper(authors=("Wu", "others"), year="1998")


def test_only_the_abstract_of_a_full_text_is_read():
    page = pubmed(Ncbi(xml(FULL_TEXT))).read(CENTRAL)

    assert page.text == "Abstract\nMethods\nWe asked 40 people.\nResults\nAll of them answered."
    assert page.abstract


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (xml("<PubmedArticleSet></PubmedArticleSet>"), "no record of this article"),
        (xml(ARTICLE.replace("AbstractText", "Other")), "no abstract"),
        (
            xml(ARTICLE.replace("Journal Article", "Retracted Publication")),
            "the paper was retracted",
        ),
        (xml("<PubmedArticleSet><Pub"), "no record of this article"),
        (xml("no xml"), "ParseError"),
        (httpx.Response(400, text="bad id"), "HTTP 400"),
        (httpx.ConnectTimeout("too slow"), "ConnectTimeout"),
    ],
)
def test_an_article_without_an_abstract_has_a_reason(answer, reason):
    reader = pubmed(Ncbi(answer))

    page = reader.read(PUBMED)

    assert (page.text, page.error) == ("", reason)
    assert reader._pages.read_urls == []  # its page is not opened instead


def test_a_busy_pubmed_is_asked_once_more():
    limited = httpx.Response(429, json={"error": "API rate limit exceeded"})
    server = Ncbi(limited, xml(ARTICLE))

    assert pubmed(server).read(PUBMED).ok
    assert len(server.requests) == 2
    assert pubmed(Ncbi(limited, limited)).read(PUBMED).error == "HTTP 429"


@pytest.mark.parametrize(("key", "a_second"), [("", 3), ("secret", 10)])
def test_requests_keep_the_limit_of_pubmed(monkeypatch, key, a_second):
    now = 100.0
    sent: list[float] = []

    def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    monkeypatch.setattr(scholar.time, "monotonic", lambda: now)
    server = Ncbi(*[xml(ARTICLE) for _ in range(30)])

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(now)
        return server(request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    for _ in range(30):  # also from readers of different runs
        PubMedReader(NoPages(), api_key=key, client=client, sleep=sleep).read(PUBMED)

    assert max(sum(start <= at < start + 1 for at in sent) for start in sent) <= a_second


def test_the_key_goes_into_the_form_and_not_into_the_address():
    server = Ncbi(xml(ARTICLE))

    pubmed(server, api_key="secret").read(PUBMED)

    assert server.form()["api_key"] == ["secret"]
    assert "secret" not in str(server.requests[0].url)


# --- OpenAlex ------------------------------------------------------------------
SENTENCES = (
    "Exemplin lowers the resting pulse of adults in most studies. "
    "We pooled twelve trials with 4,031 patients and compared exemplin with no treatment. "
    "The pulse fell by 5 beats per minute on average, and the effect was larger in patients "
    "older than 60 years. The quality of the evidence was moderate. More trials in younger "
    "patients are needed before exemplin can be recommended to them."
)


def index_of(text: str) -> dict[str, list[int]]:
    index: dict[str, list[int]] = {}
    for place, word in enumerate(text.split()):
        index.setdefault(word, []).append(place)
    return index


def work(**changes: Any) -> dict[str, Any]:
    return {
        "title": "Exemplin for a fast pulse: a <i>meta-analysis</i>",
        "doi": "https://doi.org/10.1000/pool.1",
        "ids": {"openalex": "https://openalex.org/W1", "doi": "https://doi.org/10.1000/pool.1"},
        "type": "article",
        "is_retracted": False,
        "publication_year": 2021,
        "authorships": [
            {"raw_author_name": "A. Ndiaye", "author": {"display_name": "Awa Ndiaye"}},
            {"raw_author_name": None, "author": {"display_name": "Li Wei"}},
        ],
        "primary_location": {
            "landing_page_url": "https://doi.org/10.1000/pool.1",
            "source": {"display_name": "Annals of Examples", "type": "journal"},
        },
        "biblio": {"volume": "7", "issue": None, "first_page": "e12", "last_page": None},
        "abstract_inverted_index": index_of(SENTENCES),
        **changes,
    }


def openalex(*works: Any, **answer: Any) -> tuple[OpenAlexSearch, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(**{"status_code": 200, "json": {"results": list(works)}, **answer})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAlexSearch("secret", client=client), requests


def test_a_paper_is_found_with_its_abstract():
    search, requests = openalex(work())

    (found,) = search.search("exemplin pulse", num_results=5)

    assert found.url == "https://doi.org/10.1000/pool.1"
    assert found.title == "Exemplin for a fast pulse: a meta-analysis"
    assert found.abstract == SENTENCES
    assert found.published == "2021"
    assert found.provider == "openalex"
    assert found.paper == Paper(
        title="Exemplin for a fast pulse: a meta-analysis",
        doi="10.1000/pool.1",
        authors=("A. Ndiaye", "Li Wei"),
        year="2021",
        journal="Annals of Examples",
        volume="7",
        pages="e12",
    )
    asked = requests[0]
    assert (asked.url.host, asked.url.params["per_page"]) == ("api.openalex.org", "5")
    assert asked.headers["authorization"] == "Bearer secret"
    assert "secret" not in str(asked.url)


def test_words_that_openalex_takes_as_operators_are_plain_words():
    search, requests = openalex()

    search.search('"exemplin" AND (pulse* OR -rate) SGLT-2 50%?', num_results=5)

    assert requests[0].url.params["search"] == "exemplin and pulse or rate SGLT-2 50"


def test_a_paper_in_pubmed_is_read_there():
    search, _ = openalex(work(ids={"pmid": "https://pubmed.ncbi.nlm.nih.gov/1234567"}))

    (found,) = search.search("q", num_results=5)

    assert found.url == PUBMED
    assert found.abstract == ""
    assert found.paper is not None and found.paper.doi == "10.1000/pool.1"


@pytest.mark.parametrize(
    "changes",
    [
        {"is_retracted": True},
        {"type": "dataset"},
        {"title": None},
        {"doi": None, "primary_location": None},
        {"doi": "javascript:evil()", "primary_location": {"landing_page_url": "ftp://x"}},
    ],
)
def test_what_is_no_usable_paper_is_left_out(changes):
    search, _ = openalex(work(**changes), work())

    assert len(search.search("q", num_results=5)) == 1


def test_a_repository_is_not_called_a_journal():
    place = {
        "landing_page_url": "https://arxiv.org/abs/2403.17104",
        "source": {"display_name": "arXiv", "type": "repository"},
    }
    search, _ = openalex(work(primary_location=place, type="preprint"))

    (found,) = search.search("q", num_results=5)

    assert found.url == "https://arxiv.org/abs/2403.17104"
    assert found.paper is not None and found.paper.journal == ""


def test_a_long_list_of_authors_ends_with_others():
    many = [{"raw_author_name": f"Author {n}", "author": {}} for n in range(100)]
    search, _ = openalex(work(authorships=many))

    (found,) = search.search("q", num_results=5)

    assert found.paper is not None
    assert found.paper.authors[-2:] == ("Author 29", "others")


@pytest.mark.parametrize(
    "index",
    [
        None,
        {},
        [],
        index_of(SENTENCES.removesuffix(" to them.") + " ..."),
        index_of(SENTENCES + " …"),
        index_of(SENTENCES + " Keywords: pulse, exemplin"),
        index_of("Exemplin works."),
        {word: [place + 1 for place in places] for word, places in index_of(SENTENCES).items()},
        {**index_of(SENTENCES), "More": [3]},
        {"Exemplin": 0},
    ],
)
def test_an_abstract_that_is_not_whole_is_not_used(index):
    assert read_index(index) == ""


def test_the_heading_of_an_abstract_is_not_a_part_of_it():
    assert read_index(index_of(f"Abstract: {SENTENCES}")) == SENTENCES


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"status_code": 429, "json": {"error": "Rate limit exceeded"}}, RateLimitExceededError),
        ({"status_code": 403, "json": {}}, WorkflowError),
        ({"json": {"results": [{"title": "T", "authorships": [{"author": 3}], "ids": 7}]}}, None),
        (
            {"json": {"results": [{**work(), "abstract_inverted_index": {"a": [[1]]}}]}},
            WorkflowError,
        ),
        ({"json": {"results": "none"}}, WorkflowError),
        ({"json": [1]}, WorkflowError),
    ],
)
def test_an_answer_of_another_shape_is_a_failed_search(answer, error):
    search, _ = openalex(**answer)

    if error is None:
        assert search.search("q", num_results=5) == []
    else:
        with pytest.raises(error):
            search.search("q", num_results=5)


def test_without_a_key_there_is_no_search_for_papers():
    assert build_paper_search("") is None
    assert build_paper_search("key") is not None


# --- in a run ------------------------------------------------------------------
PAPER_URL = "https://doi.org/10.1000/hnsw"
PAPER_TEXT = (
    "The ef_search setting decides how many neighbours an HNSW index visits for a query. "
    "We measured the recall of pgvector for values from 10 to 400 on one million vectors. "
    "Recall rose from 0.81 to 0.99 and the time for a query grew five times. "
    "An ivfflat index needed less memory than HNSW and lost recall when the data changed."
)


class Papers:
    name = "openalex"

    def __init__(self, *results: SearchResult, error: Exception | None = None) -> None:
        self.results = list(results)
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.results


def paper(url: str = PAPER_URL, abstract: str = PAPER_TEXT) -> SearchResult:
    details = Paper(title="Recall of HNSW", doi=url.removeprefix("https://doi.org/"), year="2024")
    return SearchResult("Recall of HNSW", url, "", abstract=abstract, paper=details)


def wanting_papers(wanted: bool = True, **answers: Any) -> Models:
    return Models(plan={**Models().answers["plan"], "papers_help": wanted}, **answers)


def test_papers_are_read_besides_the_web_pages():
    search, papers, reader = Search(), Papers(paper()), Reader()
    events: list[ProgressEvent] = []

    run = start(wanting_papers(), search=search, papers=papers, reader=reader, events=events)
    research = run.run()

    assert search.queries == papers.queries == ["ef_search", "ivfflat memory"]
    assert {source.url for source in research.sources} == {GUIDE, BLOG, PAPER_URL}
    assert sorted(reader.read_urls) == sorted([GUIDE, BLOG])  # the abstract needed no page
    found = next(source for source in research.sources if source.url == PAPER_URL)
    assert (found.abstract, found.kind) == (True, SourceKind.PAPER)
    assert " ".join(found.sentences) == PAPER_TEXT
    said = [event.message for event in events if event.type is EventType.SEARCH]
    assert sum(message.startswith("Searched for papers: ") for message in said) == 2


@pytest.mark.parametrize(("wanted", "has_key"), [(False, True), (True, False)])
def test_papers_are_searched_only_if_the_plan_asks_and_there_is_a_key(wanted, has_key):
    papers = Papers(paper())

    run = start(wanting_papers(wanted), papers=papers if has_key else None)
    run.run()

    assert papers.queries == []
    assert {source.url for source in run.research.sources} == {GUIDE, BLOG}


@pytest.mark.parametrize("error", [RateLimitExceededError("used up"), WorkflowError("broken")])
def test_a_failed_search_for_papers_changes_nothing_else(error):
    plain, run = start(Models()), start(wanting_papers(), papers=Papers(error=error))

    plain.run()
    research = run.run()

    assert [card.statement for card in research.cards] == [
        card.statement for card in plain.research.cards
    ]
    assert research.paper_queries == []
    assert not run._search_failed


def test_papers_do_not_stand_in_for_a_web_search_that_found_nothing():
    class Nothing(Search):
        def search(self, query: str, *, num_results: int) -> list[SearchResult]:
            return []

    papers = Papers(paper())
    with pytest.raises(WorkflowError):
        start(wanting_papers(), search=Nothing(), papers=papers).run()

    assert papers.queries == []


@pytest.mark.parametrize("depth", ["quick", "standard", "deep"])
def test_the_number_of_papers_is_bounded(depth):
    class Endless(Papers):
        def search(self, query: str, *, num_results: int) -> list[SearchResult]:
            self.queries.append(query)
            place = len(self.queries)
            return [
                paper(f"https://doi.org/10.1000/{place}.{n}", f"Result {place}.{n}. {PAPER_TEXT}")
                for n in range(num_results)
            ]

    questions = [{"question": f"Setting {n}?", "search_query": f"ef_search {n}"} for n in range(9)]
    plan = {"questions": questions, "code_example_helps": False, "papers_help": True}
    papers = Endless()

    run = start(Models(plan=plan), papers=papers, depth=depth)
    run.run()

    assert len(papers.queries) == LIMITS[depth].questions
    read = [source for source in run.research.sources if source.abstract]
    assert len(read) <= LIMITS[depth].papers


def test_papers_that_cannot_be_read_are_not_tried_without_end():
    class Unreadable(Papers):
        def search(self, query: str, *, num_results: int) -> list[SearchResult]:
            self.queries.append(query)
            place = len(self.queries)
            return [paper(f"https://doi.org/10.1000/{place}.{n}", "") for n in range(num_results)]

    reader = Reader()
    start(wanting_papers(), papers=Unreadable(), reader=reader).run()

    tried = [url for url in reader.read_urls if url.startswith("https://doi.org/")]
    assert len(tried) == 2 * LIMITS["quick"].papers


def test_a_paper_that_was_read_on_a_web_page_is_not_a_second_source():
    line = "Sentence number {} of this abstract says something about ef_search."
    text = " ".join(line.format(n) for n in range(8))
    reader = Reader({**TEXT, GUIDE: f"{text} {TEXT[GUIDE]}"})

    run = start(wanting_papers(), papers=Papers(paper(abstract=text)), reader=reader)
    run.run()

    assert PAPER_URL not in {source.url for source in run.research.sources}
    assert f"same text as {GUIDE}" in {reason for _, reason in run.research.unread}


def test_sites_that_a_visitor_leaves_out_also_hold_for_papers():
    papers = Papers(paper(), paper("https://doi.org/10.2000/x", "Another one. " + PAPER_TEXT))
    settings = TeamSettings(blocked_sites=("doi.org",))

    run = start(wanting_papers(), papers=papers, settings=settings)
    run.run()

    assert papers.queries == ["ef_search", "ivfflat memory"]  # without the filter as words
    assert not [source for source in run.research.sources if source.abstract]


def test_a_run_that_goes_on_has_its_papers_already():
    """Both searches get the same query, and their answers must not change places."""
    store = Store()
    with pytest.raises(WorkflowError):
        start(wanting_papers(write=""), papers=Papers(paper()), journal=Journal(store)).run()

    papers, search, models = Papers(), Search(), wanting_papers()
    run = start(models, papers=papers, search=search, journal=Journal(store))
    research = run.run()

    assert papers.queries == search.queries == []
    assert models.kinds() == ["write", "check"]
    found = next(source for source in research.sources if source.url == PAPER_URL)
    assert found.abstract and found.result.paper == paper().paper


def test_what_pubmed_says_about_a_paper_survives_a_stop():
    class Pubmed(Reader):
        def read(self, url: str) -> Page:
            page = super().read(url)
            details = Paper(title="T", authors=("Wu, L",), year="2020")
            return Page(url, page.text, abstract=True, paper=details, accessed="2026-12-30")

    store = Store()
    with pytest.raises(WorkflowError):
        start(Models(write=""), reader=Pubmed(), journal=Journal(store)).run()

    run = start(Models(), reader=Reader({}), journal=Journal(store))
    source = run.run().sources[0]

    assert source.result.paper == Paper(title="T", authors=("Wu, L",), year="2020")
    assert (source.abstract, source.accessed, source.result.published) == (
        True,
        "2026-12-30",
        "2020",
    )


def test_the_planner_hears_of_papers_only_if_they_can_be_searched_for():
    """Without the key, everybody gets the prompt that the evaluation has measured."""
    without, with_papers = Models(), wanting_papers(False)
    start(without).run()
    start(with_papers, papers=Papers(paper())).run()

    rule = "papers_help is true only if"
    assert rule not in system(without, "plan")
    assert rule in system(with_papers, "plan")
