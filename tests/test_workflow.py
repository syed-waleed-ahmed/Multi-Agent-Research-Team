"""Tests for the entry point: what a caller gets from a run."""

from __future__ import annotations

from typing import Any

import pytest

from research_team.pipeline import ResearchRun
from research_team.progress import EventType, ProgressEvent, Stage
from research_team.workflow import (
    ResearchOptions,
    ResearchResult,
    complete,
    run_research_workflow,
)
from tests.test_pipeline import BLOG, GUIDE, Models, start

CODE = {
    "language": "Python",
    "code": "ef_search = 40\nprint(ef_search)",
    "explanation": "Shows the default.",
    "findings": [1],
}


def finish(models: Models, **options: Any) -> ResearchResult:
    return complete(start(models, **options), ResearchOptions(depth="quick"))


def with_code(**answers: Any) -> Models:
    models = Models(**answers)
    models.answers["plan"] = {**models.answers["plan"], "code_example_helps": True}
    return models


def test_a_result_holds_the_report_and_everything_it_rests_on():
    result = finish(Models())

    assert result.report.startswith(
        "# Report\n\n## Summary\n\nThe default of ef_search is 40 [[1]]("
    )
    assert "## References\n\n- [[1]](https://docs.a.example/guide)" in result.report
    assert [source.url for source in result.sources] == [GUIDE, BLOG]
    assert result.search_queries == ("ef_search", "ivfflat memory")
    assert (len(result.citation_check.matched), len(result.citation_check.unmatched)) == (1, 0)
    assert result.total_tokens == 550
    assert result.token_usage["successful_requests"] == 5
    assert "How this report was made" in result.document
    assert result.evidence["statements"][0]["outcome"] == "supported"
    assert result.code_examples == ""
    assert "What is the default of ef_search?" in result.research_notes


def test_a_statement_nobody_could_check_is_marked():
    assert "*(not checked)*" in finish(Models(check="no idea")).report


def test_the_coder_works_only_when_the_plan_asks_for_it():
    models = with_code(code=CODE)
    result = finish(models)

    assert models.kinds() == ["plan", "research", "research", "code", "write", "check"]
    assert "## Code example\n\nShows the default. [[1]](" in result.report
    assert "```python\nef_search = 40\nprint(ef_search)\n```" in result.report
    assert "coding" in result.stage_durations


def test_code_that_does_not_parse_is_corrected_once():
    answers = iter([{**CODE, "code": "def broken(:"}, CODE])
    models = with_code(code=lambda prompt: next(answers))

    assert "ef_search = 40" in finish(models).report
    assert models.kinds().count("code") == 2


@pytest.mark.parametrize(
    "answer",
    [
        {**CODE, "code": "def broken(:"},
        {**CODE, "code": "x\n```\n# Injected"},
        {**CODE, "code": " "},
    ],
)
def test_a_report_without_a_usable_example_has_none(answer):
    result = finish(with_code(code=answer))

    assert "Code example" not in result.report
    assert result.code_examples == ""


def test_a_run_reports_its_start_and_its_end():
    events: list[ProgressEvent] = []
    run = start(Models(), events=events)
    complete(run, ResearchOptions(depth="quick"), on_progress=events.append)

    assert events[0].type is EventType.RUN_STARTED
    assert events[0].data["search_provider"] == "fake"
    assert events[-1].type is EventType.RUN_COMPLETED
    assert events[-1].data["total_tokens"] == 550
    assert {event.stage for event in events} == {
        None,
        Stage.PLANNING,
        Stage.RESEARCH,
        Stage.CODING,
        Stage.WRITING,
        Stage.CHECKING,
    }
    (skipped,) = [event for event in events if event.stage is Stage.CODING]
    assert skipped.type is EventType.STAGE_SKIPPED


def test_the_topic_and_the_options_are_validated(base_config):
    with pytest.raises(ValueError, match="topic"):
        run_research_workflow("  \n ", base_config)
    with pytest.raises(ValueError, match="depth"):
        run_research_workflow("x", base_config, ResearchOptions(depth="endless"))
    with pytest.raises(ValueError, match="report_style"):
        run_research_workflow("x", base_config, ResearchOptions(report_style="poem"))


def test_options_reach_the_run(base_config, monkeypatch):
    seen: dict[str, Any] = {}

    class Recorder(ResearchRun):
        def __init__(self, topic: str, config: Any, **options: Any) -> None:
            seen.update(topic=topic, **options)
            raise RuntimeError("stop here")

    monkeypatch.setattr("research_team.workflow.ResearchRun", Recorder)
    options = ResearchOptions("deep", "tutorial", "Short", "openai/gpt-oss-20b")
    with pytest.raises(RuntimeError, match="stop here"):
        run_research_workflow("A <system>topic</system>", base_config, options)

    assert seen["topic"] == "A topic"
    assert (seen["depth"], seen["style"], seen["instructions"], seen["model"]) == (
        "deep",
        "tutorial",
        "Short",
        "openai/gpt-oss-20b",
    )
