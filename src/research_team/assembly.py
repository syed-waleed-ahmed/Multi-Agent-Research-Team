"""The finished report: links, references, methodology and the evidence behind it.

Nothing here comes from a model. Citations are written from the cards a statement cites,
so a link can only lead to a page that was read, and it opens that page at the quoted
sentence (a text fragment, https://wicg.github.io/scroll-to-text-fragment/).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote, urldefrag

from .evidence import Quote
from .pipeline import Research
from .report import source_title
from .retrieval import SourceKind, is_on_site, origin_of
from .search import SearchResult, normalize_url
from .team import TeamSettings
from .text import without_links
from .verification import CheckedStatement, Outcome

#: Words of a quote that start and end its text fragment.
_FRAGMENT_WORDS = 5
_HEADING = re.compile(r"^## .*$", re.M)

_KIND_NAMES = {
    SourceKind.PAPER: "research paper",
    SourceKind.GOVERNMENT: "public authority",
    SourceKind.DOCUMENTATION: "documentation",
    SourceKind.CODE: "source code",
    SourceKind.REFERENCE: "reference work",
    SourceKind.NEWS: "news",
    SourceKind.BLOG: "blog",
    SourceKind.FORUM: "forum",
}


def _encode(words: Sequence[str]) -> str:
    # A dash, a comma and an ampersand have a meaning in a text directive.
    return quote(" ".join(words), safe="").replace("-", "%2D")


def quote_link(url: str, quotes: Sequence[Quote]) -> str:
    """The address of a page that makes a browser scroll to the quotes and mark them."""
    directives = []
    for cited in quotes:
        words = cited.text.split()
        if len(words) <= 2 * _FRAGMENT_WORDS:
            directives.append(f"text={_encode(words)}")
        else:
            start, end = words[:_FRAGMENT_WORDS], words[-_FRAGMENT_WORDS:]
            directives.append(f"text={_encode(start)},{_encode(end)}")
    return f"{urldefrag(url).url}#:~:{'&'.join(dict.fromkeys(directives))}"


class Bibliography:
    """Gives every cited source a number, in the order the report cites them."""

    def __init__(self) -> None:
        self.sources: list[SearchResult] = []
        self._numbers: dict[str, int] = {}

    def number(self, source: SearchResult) -> int:
        key = normalize_url(source.url)
        if key not in self._numbers:
            self.sources.append(source)
            self._numbers[key] = len(self.sources)
        return self._numbers[key]

    def cite(self, quotes: Sequence[Quote]) -> str:
        """One link for each page, in Markdown."""
        pages: dict[int, list[Quote]] = {}
        for cited in quotes:
            pages.setdefault(self.number(cited.source.result), []).append(cited)
        return " ".join(
            f"[[{number}]]({quote_link(own[0].source.url, own)})" for number, own in pages.items()
        )

    def references(self, kinds: dict[str, SourceKind]) -> str:
        """The reference list, or nothing for a report without citations."""
        if not self.sources:
            return ""
        lines = ["## References", ""]
        for number, source in enumerate(self.sources, start=1):
            kind = _KIND_NAMES.get(kinds.get(normalize_url(source.url), SourceKind.WEB))
            details = ", ".join(filter(None, (kind, source.published)))
            suffix = f" ({details})" if details else ""
            lines.append(f"- [[{number}]]({source.url}) {source_title(source)}{suffix}")
        return "\n".join(lines)


def write_example(research: Research, bibliography: Bibliography) -> str:
    """The Coder's example as a section of the report."""
    example = research.example
    if example is None:
        return ""
    cards = {card.number: card for card in research.cards}
    quotes = [
        cited for number in example.cards if number in cards for cited in cards[number].quotes
    ]
    tested = "Its syntax was checked; it was not run." if example.is_python else "It was not run."
    return (
        f"## Code example\n\n{without_links(example.explanation)} {bibliography.cite(quotes)}\n\n"
        f"```{example.language}\n{example.code}\n```\n\n"
        f"*Written for this report after the cited sources. {tested}*"
    )


def insert_example(report: str, example: str) -> str:
    """Put the example at the end, or before the limits if they are the last section."""
    if not example:
        return report
    headings = list(_HEADING.finditer(report))
    if headings and re.search(r"\blimit", headings[-1].group(), re.I):
        at = headings[-1].start()
        return f"{report[:at]}{example}\n\n{report[at:]}"
    return f"{report.rstrip()}\n\n{example}\n"


def write_open_questions(research: Research) -> str:
    """What the Researcher looked for and did not find; nothing if every question has findings.

    A model asked for open questions thinks some up, also such that the pages answer.
    """
    if not research.gaps:
        return ""
    gaps = [without_links(gap) for _, gap in sorted(research.gaps.items())]
    return "\n".join(
        [
            "## Open questions",
            "",
            "The pages that were read did not answer this:",
            "",
            *(f"- {gap[:1].upper()}{gap[1:]}" for gap in gaps),
        ]
    )


def source_list(research: Research, bibliography: Bibliography) -> list[SearchResult]:
    """The pages that were read: the cited ones in the order of their numbers, then the rest."""
    cited = {normalize_url(source.url) for source in bibliography.sources}
    others = [s.result for s in research.sources if normalize_url(s.url) not in cited]
    return [*bibliography.sources, *others]


def write_evidence(research: Research) -> str:
    """The Researcher's findings as Markdown: question, statement, and the quoted words."""
    parts = []
    for position, question in enumerate(research.plan.questions):
        lines = [f"### {without_links(question.text)}", ""]
        for card in research.cards:
            if card.question != position:
                continue
            lines.append(f"- {without_links(card.statement)}")
            for cited in card.quotes:
                link = quote_link(cited.source.url, [cited])
                lines.append(
                    f"  > {without_links(cited.text)}\n  > ([{source_title(cited.source.result)}]({link}))"
                )
        gap = research.gaps.get(position)
        if gap:
            lines.append(f"- Not found: {without_links(gap)}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


# Sections that a reader takes the message of a report from. The first section is one too,
# whatever it is called: every outline starts with a summary.
_MESSAGE = re.compile(r"\b(?:summary|key findings|overview)\b", re.I)
_INFORMAL = {SourceKind.BLOG, SourceKind.FORUM}


def _standing(research: Research) -> list[tuple[list[str], list[str]]]:
    """For each statement, who stands behind it and what a reader should know about that.

    Counted from the pages it cites; no model judges anything here. Only statements that
    carry the message of the report get a label, and none that were taken out.
    """
    statements = research.verification.statements
    cards = research.verification.cards
    first = next((s.section for s in statements if s.outcome is not Outcome.REMOVED), "")

    def describe(statement: CheckedStatement) -> tuple[list[str], list[str]]:
        sources = [
            source
            for number in statement.cards
            if number in cards
            for source in cards[number].sources
        ]
        origins = list(dict.fromkeys(map(origin_of, sources)))
        labels = []
        in_message = statement.section == first or _MESSAGE.search(statement.section)
        if origins and in_message and statement.outcome is not Outcome.REMOVED:
            if len(origins) == 1:
                labels.append("single_source")
            if all(source.kind in _INFORMAL for source in sources):
                labels.append("forum_or_blog")
        return origins, labels

    return [describe(statement) for statement in statements]


def evidence_data(research: Research, bibliography: Bibliography) -> dict[str, Any]:
    """Plan, pages, findings and checked statements, for whoever shows or checks them."""
    numbers = {
        normalize_url(source.url): number
        for number, source in enumerate(bibliography.sources, start=1)
    }
    sources = [
        {
            "number": numbers.get(normalize_url(source.url)),
            "url": source.url,
            "title": source.title,
            "kind": source.kind.value,
            "published": source.result.published,
            "problem": "",
            "accessed": source.accessed or None,
            "abstract": source.abstract,
            "paper": source.result.paper.to_dict() if source.result.paper else None,
        }
        for source in research.sources
    ]
    sources += [
        {
            "number": None,
            "url": result.url,
            "title": result.title,
            "kind": None,
            "published": result.published,
            "problem": problem,
        }
        for result, problem in research.unread
    ]
    cards = research.verification.cards or {card.number: card for card in research.cards}
    return {
        "questions": [
            {
                "text": question.text,
                "query": question.query,
                "asked_by": question.asked_by,
                "gap": research.gaps.get(position, ""),
            }
            for position, question in enumerate(research.plan.questions)
        ],
        "sources": sources,
        "findings": [
            {
                "id": card.number,
                "question": card.question if card.question >= 0 else None,
                "statement": card.statement,
                "quotes": [
                    {
                        "url": cited.source.url,
                        "text": cited.text,
                        "link": quote_link(cited.source.url, [cited]),
                    }
                    for cited in card.quotes
                ],
            }
            for card in cards.values()
        ],
        "statements": [
            {
                "text": statement.text,
                "section": statement.section,
                "outcome": statement.outcome.value,
                "findings": list(statement.cards),
                "before": statement.before,
                "problem": statement.problem,
                "origins": origins,
                "labels": labels,
            }
            for statement, (origins, labels) in zip(
                research.verification.statements, _standing(research), strict=True
            )
        ],
    }


def _in_code(text: str) -> str:
    return text.replace("`", "'")


def _describe_settings(settings: TeamSettings, given_plan: bool) -> list[str]:
    """What the visitor changed about the team: a reader has to know why a report is narrow."""
    lines = []
    if given_plan:
        lines.append("- **Plan:** reviewed or written by the person who started the run")
    if settings.only_sites:
        lines.append(f"- **Only pages of:** {', '.join(f'`{s}`' for s in settings.only_sites)}")
    if settings.blocked_sites:
        lines.append(f"- **No pages of:** {', '.join(f'`{s}`' for s in settings.blocked_sites)}")
    for one in settings.researchers:
        lines.append(f"- **{without_links(one.name)}:** looked for {without_links(one.focus)}")
    notes = (
        ("Planner", settings.planner_note),
        ("Researcher", settings.researcher_note),
        ("Writer", settings.writer_note),
    )
    lines += [f"- **Note to the {who}:** {without_links(note)}" for who, note in notes if note]
    return lines


def _describe_papers(research: Research, paper_provider: str) -> list[str]:
    """Where papers came from, with the credit that their providers ask for."""
    lines = []
    if research.paper_queries:
        credit = " (openalex.org, data under CC0)" if paper_provider == "openalex" else ""
        lines.append(
            f"- **Searches for papers:** {len(research.paper_queries)} with "
            f"{paper_provider}{credit}"
        )
    abstracts = [source.url for source in research.sources if source.abstract]
    if abstracts:
        pubmed = any(is_on_site(url, "ncbi.nlm.nih.gov") for url in abstracts)
        credit = "; PubMed: courtesy of the U.S. National Library of Medicine" if pubmed else ""
        lines.append(f"- **Read as an abstract only:** {len(abstracts)} of these pages{credit}")
    return lines


def write_methodology(
    research: Research,
    *,
    models: Sequence[str],
    search_provider: str,
    paper_provider: str = "",
    stage_durations: dict[str, float],
    settings: TeamSettings | None = None,
    given_plan: bool = False,
) -> str:
    """How the report came about, from what the engine recorded."""
    verification = research.verification
    count = verification.count
    checked = len(verification.statements) - count(Outcome.UNCHECKED)
    tried = len(research.sources) + len(research.unread)
    lines = [
        "## How this report was made",
        "",
        "AI agents planned the questions, picked sentences from web pages and wrote the report "
        "from these sentences. Another agent then compared every statement with the sentences it "
        "cites.",
        "",
        f"- **Models:** {', '.join(f'`{model}`' for model in models)}",
        f"- **Web searches:** {len(research.queries)} with {search_provider}",
        f"- **Pages:** {len(research.sources)} of {tried} could be read",
        *_describe_papers(research, paper_provider),
        f"- **Findings:** {len(research.cards)}, each with the sentences it was taken from",
        f"- **Check:** {checked} statements compared with their sources: "
        f"{count(Outcome.SUPPORTED)} supported, {count(Outcome.CORRECTED)} corrected, "
        f"{count(Outcome.REMOVED)} removed",
    ]
    if count(Outcome.UNCHECKED):
        lines.append(
            f"- **Not checked:** {count(Outcome.UNCHECKED)} statements, marked in the report"
        )
    if stage_durations:
        timing = ", ".join(f"{stage} {seconds:.0f} s" for stage, seconds in stage_durations.items())
        lines.append(f"- **Time:** {timing}")
    lines += _describe_settings(settings or TeamSettings(), given_plan)
    lines += ["", "**Questions and searches**", ""]
    lines += [
        f"{i}. {without_links(q.text)} (`{_in_code(q.query)}`)"
        for i, q in enumerate(research.plan.questions, 1)
    ]
    lines += [
        "",
        "> **Limitations.** The check compares a statement with the page it cites. It does not "
        "show that the page is right, up to date or complete. The report is AI-generated: open "
        "the links before you rely on an important statement.",
    ]
    return "\n".join(lines)
