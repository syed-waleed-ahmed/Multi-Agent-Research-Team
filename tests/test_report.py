"""Tests for report post-processing: links, size limits, code blocks."""

from __future__ import annotations

from research_team.report import (
    TRUNCATION_NOTICE,
    assemble_document,
    build_sources_section,
    check_citations,
    check_python_blocks,
    enforce_max_length,
    extract_urls,
)
from research_team.search import SearchResult

SOURCES = [
    SearchResult("Docs", "https://docs.example.org/guide", "s", published="2026-01-01"),
    SearchResult("Blog", "https://blog.example.com/post", "s"),
]


def test_extract_urls_handles_links_bare_urls_and_ignores_code():
    markdown = (
        "See [docs](https://docs.example.org/guide), [[2]](https://blog.example.com/post) "
        "and https://other.example/page.\n```python\nrequests.get('https://in-code.example')\n```"
    )
    assert extract_urls(markdown) == [
        "https://docs.example.org/guide",
        "https://blog.example.com/post",
        "https://other.example/page",
    ]


def test_extract_urls_keeps_the_parentheses_that_belong_to_an_address():
    wiki = "https://en.wikipedia.org/wiki"
    markdown = f"See [Raft]({wiki}/Raft_(algorithm)) (and {wiki}/Paxos_(computer_science))."

    assert extract_urls(markdown) == [
        f"{wiki}/Raft_(algorithm)",
        f"{wiki}/Paxos_(computer_science)",
    ]


def test_check_citations_flags_links_not_in_search_results():
    report = "[a](https://docs.example.org/guide/) [b](https://invented.example/x)"
    check = check_citations(report, SOURCES)
    assert check.matched == ["https://docs.example.org/guide/"]
    assert check.unmatched == ["https://invented.example/x"]


def test_local_and_private_links_are_not_treated_as_citations():
    # Seen in a live report: setup instructions linked the local Jaeger UI.
    report = (
        "Open http://localhost:16686 or http://127.0.0.1:3000, http://10.0.0.5/x, "
        "http://jaeger.local/ui, http://grafana:3000 and [docs](https://invented.example/x)."
    )
    check = check_citations(report, SOURCES)
    assert check.matched == []
    assert check.unmatched == ["https://invented.example/x"]


def test_enforce_max_length_truncates_and_closes_code_fence():
    text = "intro\n```python\n" + "x = 1\n" * 100
    truncated, was_truncated = enforce_max_length(text, 120)
    assert was_truncated
    assert truncated.endswith(TRUNCATION_NOTICE)
    assert truncated.count("```") % 2 == 0


def test_enforce_max_length_noop_when_small():
    assert enforce_max_length("short", 100) == ("short", False)


def test_check_python_blocks_parses_without_executing():
    markdown = (
        "```python\nimport os\nprint(os.getcwd())\n```\n"
        "```py\ndef broken(:\n```\n"
        "```bash\nrm -rf /\n```"
    )
    assert check_python_blocks(markdown) == (1, 2)


def test_the_indentation_of_a_list_is_not_part_of_its_code():
    markdown = (
        "1. Install it:\n\n   ```python\n   import os\n   if os.name:\n       pass\n   ```\n"
        "2. ```python\n   print(1)\n   ```\n"
        "\n```python\n   x = 1\n y = 2\n```\n"
    )

    assert check_python_blocks(markdown) == (2, 3)


def test_sources_section_and_document():
    section = build_sources_section(SOURCES)
    assert "[Docs](https://docs.example.org/guide) — 2026-01-01" in section
    assert "No web sources" in build_sources_section([])
    document = assemble_document("# R", sources_section=section, methodology="## M")
    assert document.index("# R") < document.index("## Sources") < document.index("## M")
