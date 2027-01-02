"""The plan and the team settings as the API takes them, and their way into the engine."""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from ..roles import Plan, Question
from ..team import CodeChoice, Researcher, TeamSettings
from ..text import sanitize_user_text, visible

_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")


def _clean(value: Any) -> Any:
    """One line without control characters or text that looks like part of a prompt."""
    return sanitize_user_text(value, 20_000) if isinstance(value, str) else value


def _as_site(value: str) -> str:
    """``https://www.Example.org/docs`` and ``example.org`` are the same site."""
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", value.strip().lower()).partition("/")[0]
    host = host.partition(":")[0].removeprefix("www.").strip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        host = ""
    if len(host) > 253 or not _DOMAIN.fullmatch(host):
        raise ValueError(f"'{visible(value[:60])}' is not the address of a site, like example.org")
    return host


Line = Annotated[str, BeforeValidator(_clean)]
Note = Annotated[Line, Field(max_length=500)]
Site = Annotated[str, AfterValidator(_as_site)]


class ResearcherIO(BaseModel):
    """A Researcher of the visitor, who gets one of the questions of a run."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[Line, Field(min_length=1, max_length=60)]
    focus: Annotated[Line, Field(min_length=3, max_length=300)] = Field(
        ..., description="What it looks for, e.g. `risks and how they are prevented`."
    )


class TeamIO(BaseModel):
    """What a run does differently from the standard team.

    The Fact-checker cannot be changed, so that its verdict means the same in every report.
    """

    model_config = ConfigDict(extra="forbid")

    planner_note: Note = ""
    researcher_note: Note = ""
    writer_note: Note = ""
    researchers: list[ResearcherIO] = Field(default_factory=list, max_length=3)
    code: CodeChoice = Field(default="auto", description="`auto` leaves it to the Planner.")
    only_sites: list[Site] = Field(
        default_factory=list, max_length=10, description="Use pages of these sites only."
    )
    blocked_sites: list[Site] = Field(default_factory=list, max_length=20)
    memory: bool = Field(
        default=False,
        description="Offer findings of earlier runs of the workspace next to the web search.",
    )

    @model_validator(mode="after")
    def _check(self) -> TeamIO:
        names = [one.name.lower() for one in self.researchers]
        if len(set(names)) < len(names):
            raise ValueError("two Researchers have the same name")
        return self

    @property
    def is_standard(self) -> bool:
        return self == TeamIO()

    def to_engine(self) -> TeamSettings:
        return TeamSettings(
            planner_note=self.planner_note,
            researcher_note=self.researcher_note,
            writer_note=self.writer_note,
            researchers=tuple(Researcher(one.name, one.focus) for one in self.researchers),
            code=self.code,
            only_sites=tuple(dict.fromkeys(self.only_sites)),
            blocked_sites=tuple(dict.fromkeys(self.blocked_sites)),
            memory=self.memory,
        )


class PlanQuestionIO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[Line, Field(min_length=3, max_length=300)]
    query: Annotated[Line, Field(min_length=2, max_length=200)] = Field(
        ..., description="What is typed into the search engine for this question."
    )
    asked_by: Annotated[Line, Field(max_length=60)] = Field(
        default="", description="Name of one of the visitor's own Researchers."
    )


class PlanIO(BaseModel):
    """The questions that a run works on."""

    model_config = ConfigDict(extra="forbid")

    questions: list[PlanQuestionIO] = Field(..., min_length=1, max_length=6)
    code: bool = Field(default=False, description="Whether the report gets a code example.")
    papers: bool = Field(default=False, description="Whether papers are searched for too.")

    def to_engine(self) -> Plan:
        questions = (Question(one.text, one.query, one.asked_by) for one in self.questions)
        return Plan(tuple(questions), self.code, self.papers)

    @classmethod
    def of(cls, plan: Plan) -> PlanIO:
        return cls(
            questions=[
                PlanQuestionIO(text=one.text, query=one.query, asked_by=one.asked_by)
                for one in plan.questions
            ],
            code=plan.code,
            papers=plan.papers,
        )
