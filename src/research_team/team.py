"""How a visitor may shape the team for a run.

Can be set: what the agents pay attention to, whose questions are asked, which sites are
used, whether the report gets a code example, and whether findings of earlier runs count. Cannot be set: tools, because no agent
has any; the steps and the limits of a run; and the Fact-checker, whose verdict has to mean
the same in every report.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CodeChoice = Literal["auto", "always", "never"]


@dataclass(frozen=True)
class Researcher:
    """A Researcher with a view of its own, who gets one of the questions of a run."""

    name: str
    #: What it looks for, e.g. "risks, attacks and how they are prevented".
    focus: str


@dataclass(frozen=True)
class TeamSettings:
    """What a run does differently from the standard team. Empty changes nothing."""

    planner_note: str = ""
    researcher_note: str = ""
    writer_note: str = ""
    #: They take the first questions of the plan, so the run costs no more than without them.
    researchers: tuple[Researcher, ...] = ()
    code: CodeChoice = "auto"
    #: Only pages of these sites are used; empty means all.
    only_sites: tuple[str, ...] = ()
    blocked_sites: tuple[str, ...] = ()
    #: Offer findings of earlier runs to the questions of this one.
    memory: bool = False

    def researcher(self, name: str) -> Researcher | None:
        return next((one for one in self.researchers if one.name == name), None)


def add_note(instructions: str | None, note: str) -> str | None:
    """The instructions of a run with what the visitor told this agent in general."""
    return "\n".join(filter(None, (instructions, note))) or None
