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

from .earlier import EarlierRun
from .evidence import Quote
from .pipeline import Research
from .report import source_title
from .retrieval import Source, SourceKind, is_on_site, origin_of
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


def earlier_pages(research: Research) -> list[Source]:
    """The pages behind the findings that this run took over and did not read again."""
    read = {normalize_url(source.url) for source in research.sources}
    pages: dict[str, Source] = {}
    for card in (research.verification.cards or {c.number: c for c in research.cards}).values():
        for source in card.sources:
            if source.kept and normalize_url(source.url) not in read:
                pages.setdefault(normalize_url(source.url), source)
    return list(pages.values())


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
            since = f" (found on {card.found_on})" if card.found_on else ""
            lines.append(f"- {without_links(card.statement)}{since}")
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

    def describe(source: Source, *, problem: str = "") -> dict[str, Any]:
        paper = source.result.paper
        return {
            "number": numbers.get(normalize_url(source.url)),
            "url": source.url,
            "title": source.title,
            "kind": source.kind.value,
            "published": source.result.published,
            "problem": problem,
            "accessed": source.accessed or None,
            "reused": source.kept,
            "abstract": source.abstract,
            "paper": paper.to_dict() if paper else None,
        }

    sources = [describe(source) for source in research.sources]
    problems = {normalize_url(result.url): problem for result, problem in research.unread}
    earlier = {normalize_url(source.url): source for source in earlier_pages(research)}
    sources += [
        describe(source, problem=problems.get(address, "")) for address, source in earlier.items()
    ]
    sources += [
        {
            "number": None,
            "url": result.url,
            "title": result.title,
            "kind": None,
            "published": result.published,
            "problem": problem,
            "accessed": None,
            "reused": False,
            "abstract": False,
            "paper": result.paper.to_dict() if result.paper else None,
        }
        for result, problem in research.unread
        if normalize_url(result.url) not in earlier
    ]
    cards = research.verification.cards or {card.number: card for card in research.cards}
    return {
        "questions": [
            {
                "text": question.text,
                "query": question.query,
                "asked_by": question.asked_by,
                "gap": research.gaps.get(position, ""),
                "asked_on": question.asked_on or None,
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
                        "before": "".join(cited.source.sentences[: cited.start][-1:]),
                        "after": "".join(cited.source.sentences[cited.end :][:1]),
                    }
                    for cited in card.quotes
                ],
                "found_on": card.found_on or None,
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


def _statements(count: int) -> str:
    return f"{count} statement{'' if count == 1 else 's'}"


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


def _describe_earlier(
    research: Research, continues: EarlierRun | None, settings: TeamSettings
) -> list[str]:
    """What comes from earlier runs, and from when it is."""
    lines = []
    if continues:
        lines.append(
            f"- **Continues:** the report of {continues.day} on “{without_links(continues.topic)}”. "
            "Its findings were kept, and the whole report was written and checked anew"
        )
    if settings.memory:
        lines.append("- **Memory:** findings of earlier runs were offered to the questions")
    cards = [card for card in research.cards if card.found_on]
    if cards:
        days = ", ".join(sorted({card.found_on for card in cards}))
        old = sum(bool(card.unseen_since) for card in cards)
        pages = f"The pages of {old} of them were not" if old else "Their pages were"
        lines.append(
            f"- **From earlier runs:** {len(cards)} of the findings, made on {days}. "
            f"{pages} read again"
        )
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
    continues: EarlierRun | None = None,
) -> str:
    """How the report came about, from what the engine recorded."""
    verification = research.verification
    count = verification.count
    unchecked = count(Outcome.UNCHECKED)
    checked = len(verification.statements) - unchecked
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
        f"- **Check:** {_statements(checked)} compared with their sources: "
        f"{count(Outcome.SUPPORTED)} supported, {count(Outcome.CORRECTED)} corrected, "
        f"{count(Outcome.REMOVED)} removed",
    ]
    if unchecked:
        lines.append(f"- **Not checked:** {_statements(unchecked)}, marked in the report")
    if stage_durations:
        timing = ", ".join(f"{stage} {seconds:.0f} s" for stage, seconds in stage_durations.items())
        lines.append(f"- **Time:** {timing}")
    settings = settings or TeamSettings()
    lines += _describe_earlier(research, continues, settings)
    lines += _describe_settings(settings, given_plan)
    lines += ["", "**Questions and searches**", ""]
    lines += [
        f"{i}. {without_links(q.text)} (`{_in_code(q.query)}`)"
        + (f", asked on {q.asked_on}" if q.asked_on else "")
        for i, q in enumerate(research.plan.questions, 1)
    ]
    lines += [
        "",
        "> **Limitations.** The check compares a statement with the page it cites. It does not "
        "show that the page is right, up to date or complete. The report is AI-generated: open "
        "the links before you rely on an important statement.",
    ]
    return "\n".join(lines)
