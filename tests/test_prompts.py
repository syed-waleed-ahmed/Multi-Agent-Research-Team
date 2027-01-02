"""The prompts of a run, as fingerprints: a feature that is switched off must not touch them.

The prompts are tuned with the evaluation (docs/EVALUATION.md), so a change that nobody
intended makes reports worse without failing any other test. Whoever changes a prompt on
purpose measures it there and puts the new fingerprint here.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest

from research_team import pipeline
from research_team.team import Researcher, TeamSettings
from tests.test_pipeline import Models, check, start

TEAM = TeamSettings(
    planner_note="Ask about costs.",
    researcher_note="Prefer measured results.",
    writer_note="Write for nurses.",
    researchers=(Researcher("Skeptic", "risks and how they are prevented"),),
)
#: By the role that is asked; made with the prompts of version 3.0.
STANDARD = {
    "plan": "da80520fdae1b87a",
    "research": "a73075e73f1642de",
    "code": "84c830c7ef198a19",
    "write": "c8cd5214d56c65d4",
    "check": "0fc8d028d8d904ae",
    "repair": "c804a3700324a35b",
}
SHAPED = {
    "plan": "c1c70d0d14e60934",
    "research": "f70a9706c980f834",
    "code": "6a92429effa3596e",
    "write": "3e2431b8a4c1da7a",
    "check": "0fc8d028d8d904ae",
    "repair": "c804a3700324a35b",
}


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch: pytest.MonkeyPatch) -> None:
    class Day(date):
        @classmethod
        def today(cls) -> date:
            return date(2027, 1, 2)

    monkeypatch.setattr(pipeline, "date", Day)


def every_role() -> Models:
    """Models whose answers make all roles work, the correction included."""
    models = Models(
        write="# Report\n\nThe default is 40 [E1]. It is the best index of all [E2].",
        check=lambda prompt: {
            "claims": [
                {**claim, "found": "not stated"} if "best index" in prompt else claim
                for claim in check(prompt)["claims"]
            ]
        },
        repair={"corrections": [{"id": 1, "sentences": [1], "statement": "The default is 40."}]},
    )
    models.answers["plan"] = {**models.answers["plan"], "code_example_helps": True}
    return models


def fingerprints(models: Models) -> dict[str, str]:
    """All messages that each role got, in one short hash for each role."""
    found: dict[str, list[object]] = {}
    for kind, body in models.requests:
        found.setdefault(kind, []).append(body["messages"])
    return {
        kind: hashlib.sha256(json.dumps(messages).encode()).hexdigest()[:16]
        for kind, messages in found.items()
    }


@pytest.mark.parametrize(
    ("settings", "expected"), [(None, STANDARD), (TEAM, SHAPED)], ids=["standard", "shaped"]
)
def test_the_prompts_are_those_that_were_measured(settings, expected):
    models = every_role()
    start(models, settings=settings, instructions="Keep it short").run()

    assert fingerprints(models) == expected
