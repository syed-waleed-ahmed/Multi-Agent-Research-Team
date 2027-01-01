"""The baseline of the evaluation, driven through a real CrewAI agent with scripted replies."""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("crewai")

import litellm  # noqa: E402

from evals import single_agent  # noqa: E402
from evals.single_agent import run_single_agent  # noqa: E402
from research_team.config import AppConfig  # noqa: E402
from research_team.crew import DEPTH_PROFILES, ResearchOptions  # noqa: E402
from research_team.search import SearchResult  # noqa: E402

SOURCE = SearchResult("Official guide", "https://docs.example.org/guide", "Snippet")


class FakeSearch:
    name = "fake-search"

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, *, num_results: int) -> list[SearchResult]:
        self.calls.append((query, num_results))
        return [SOURCE]


def test_one_agent_searches_and_writes_the_report_itself(monkeypatch):
    search = FakeSearch()
    monkeypatch.setattr(single_agent, "build_search_provider", lambda **_: search)
    real = litellm.completion
    calls: list[dict[str, Any]] = []

    def scripted(**params: Any) -> Any:
        calls.append(params)
        if len(calls) == 1:
            arguments = json.dumps({"query": "vector databases"})
            call = {
                "id": "call_1",
                "type": "function",
                "function": {"name": "web_search", "arguments": arguments},
            }
            return real(**params, mock_tool_calls=[call])
        return real(**params, mock_response="# T\n\nFact【1†https://docs.example.org/guide】.")

    monkeypatch.setattr(litellm, "completion", scripted)
    config = AppConfig(groq_api_key="gk", serper_api_key="sk")

    result = run_single_agent("Vector databases", config, ResearchOptions(depth="quick"))

    assert search.calls == [("vector databases", DEPTH_PROFILES["quick"].results_per_search)]
    assert len(calls) == 2
    assert "【" not in result.report
    assert result.citation_check.matched == [SOURCE.url]
    assert [source.url for source in result.sources] == [SOURCE.url]
    # The report gets the output budget the pipeline's Manager Agent has.
    assert calls[-1]["max_tokens"] == config.synthesis_max_tokens
    prompt = json.dumps(calls[0]["messages"])
    assert "at most 2 searches" in prompt
    assert "## Key Findings" in prompt


def test_the_baseline_gets_the_same_help_with_missing_links(monkeypatch):
    monkeypatch.setattr(single_agent, "build_search_provider", lambda **_: FakeSearch())
    real = litellm.completion
    replies = iter(
        [
            "# T\n\nA fact from the official guide, without a link.",
            '{"citations": [{"id": 1, "sources": [1]}]}',
        ]
    )
    calls: list[dict[str, Any]] = []

    def scripted(**params: Any) -> Any:
        calls.append(params)
        if len(calls) == 1:
            function = {"name": "web_search", "arguments": '{"query": "vector databases"}'}
            call = {"id": "call_1", "type": "function", "function": function}
            return real(**params, mock_tool_calls=[call])
        return real(**params, mock_response=next(replies))

    monkeypatch.setattr(litellm, "completion", scripted)
    config = AppConfig(groq_api_key="gk", serper_api_key="sk")

    result = run_single_agent("Vector databases", config, ResearchOptions(depth="quick"))

    assert len(calls) == 3
    assert f"without a link. [[1]]({SOURCE.url})\n" in result.report
    assert result.report.endswith(f"## References\n\n- [[1]]({SOURCE.url}) Official guide")
    assert result.citation_check.matched == [SOURCE.url]
