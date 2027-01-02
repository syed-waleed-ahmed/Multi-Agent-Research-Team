"""Request and response schemas for the public HTTP API (``/api/v1``).

These models are the contract between the backend and the browser. They are
rendered into the OpenAPI document served at ``/api/docs``. Internal fields
(owner-token hashes, client IP hashes, raw exceptions) never appear here.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..retrieval import SourceKind
from ..verification import Outcome
from .team_schemas import PlanIO, TeamIO


def _values(kinds: type[Enum]) -> str:
    return " | ".join(kind.value for kind in kinds)


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED}


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    #: The plan does not need this agent.
    SKIPPED = "skipped"


class Depth(str, Enum):
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"


class ReportStyle(str, Enum):
    TECHNICAL_REPORT = "technical_report"
    EXECUTIVE_BRIEF = "executive_brief"
    TUTORIAL = "tutorial"


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #
class ResearchCreate(BaseModel):
    """Body of ``POST /api/v1/research``.

    Length limits are enforced by the route using the server's configured
    limits (see ``GET /api/v1/meta``) so operators can tune them.
    """

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=3, description="The research topic or question.")
    instructions: str | None = Field(
        default=None, description="Optional extra guidance, e.g. audience or focus areas."
    )
    depth: Depth = Field(default=Depth.STANDARD, description="How much searching to do.")
    report_style: ReportStyle = Field(default=ReportStyle.TECHNICAL_REPORT)
    model: str | None = Field(
        default=None, description="Model id from `GET /api/v1/meta` `models`; default if omitted."
    )
    project_id: str | None = Field(
        default=None, description="Project of the caller's workspace that the run belongs to."
    )
    plan: PlanIO | None = Field(
        default=None, description="Questions from `POST /api/v1/plan`, changed or not."
    )
    team: TeamIO | None = Field(
        default=None, description="What is different about the team; not taken from elsewhere."
    )
    continues: str | None = Field(
        default=None,
        max_length=32,
        description="Id of a finished run of the workspace whose findings are kept. `plan` then "
        "holds the further questions, and the report answers both.",
    )


class PlanRequest(BaseModel):
    """Body of ``POST /api/v1/plan``."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=3)
    instructions: str | None = None
    depth: Depth = Depth.STANDARD
    team: TeamIO | None = None


class RunChange(BaseModel):
    """Body of ``PATCH /api/v1/research/{id}``; what is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, description="Null takes it out of its project.")
    pinned: bool | None = Field(default=None, description="A pinned run does not expire.")


class ProjectIn(BaseModel):
    """Body of ``POST /api/v1/projects``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    objective: str | None = Field(
        default=None, max_length=1000, description="What the project is to find out; for people."
    )
    instructions: str | None = Field(
        default=None, description="Instructions that a new run of the project starts with."
    )
    depth: Depth = Depth.STANDARD
    report_style: ReportStyle = ReportStyle.TECHNICAL_REPORT
    model: str | None = Field(default=None, description="Null uses the default of the server.")


class ProjectChange(BaseModel):
    """Body of ``PATCH /api/v1/projects/{id}``; what is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    objective: str | None = Field(default=None, max_length=1000)
    instructions: str | None = None
    depth: Depth | None = None
    report_style: ReportStyle | None = None
    model: str | None = None
    archived: bool | None = None


class RunToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    owner_token: str


class RunClaim(BaseModel):
    """Body of ``POST /api/v1/workspace/claim``."""

    model_config = ConfigDict(extra="forbid")

    runs: list[RunToken] = Field(..., max_length=50)


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #
class ErrorBody(BaseModel):
    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Human-readable, user-safe explanation.")
    request_id: str | None = None
    retry_after_seconds: int | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class StageOut(BaseModel):
    stage: str = Field(
        ...,
        description=(
            "planning | research | coding | writing | checking; runs made before version 3 "
            "have research | coding | synthesis."
        ),
    )
    agent: str = Field(..., description="Display name of the agent running this stage.")
    status: StageStatus
    started_at: datetime | None = None
    finished_at: datetime | None = None
    attempts: int = 0
    searches: int = 0
    pages: int = Field(default=0, description="Pages read.")
    llm_calls: int = 0
    tokens: int = 0
    seconds_before: float = Field(
        default=0, description="How long the agent worked before the run was last resumed."
    )


class JobOptions(BaseModel):
    depth: Depth
    report_style: ReportStyle
    model: str
    instructions: str | None = None
    plan: PlanIO | None = Field(default=None, description="Null if the Planner made the plan.")
    team: TeamIO | None = Field(default=None, description="Null for the standard team.")


class JobError(BaseModel):
    code: str
    message: str


class ContinuedRun(BaseModel):
    """The earlier run that a run continues."""

    id: str | None = Field(
        ...,
        description="Null when it was deleted, and for everyone outside the workspace: an id "
        "opens the report.",
    )
    topic: str
    finished_on: str = Field(..., description="Day, like `2027-01-02`.")


class JobOut(BaseModel):
    """Public view of a research job."""

    id: str
    status: JobStatus
    topic: str
    options: JobOptions
    stages: list[StageOut]
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    queue_position: int | None = Field(
        default=None, description="1-based position while queued; null otherwise."
    )
    error: JobError | None = None
    cached: bool = Field(default=False, description="True when served from a recent identical run.")
    result_available: bool = False
    resumable: bool = Field(
        default=False, description="Whether `POST /research/{id}/resume` lets it go on."
    )
    continues: ContinuedRun | None = Field(
        default=None, description="The finished run whose findings this one started with."
    )


class JobCreated(JobOut):
    """Response to job creation. ``owner_token`` is returned exactly once."""

    owner_token: str | None = Field(
        default=None,
        description=(
            "Secret required to cancel this job (send as `X-Owner-Token`). "
            "Null when an existing job was returned."
        ),
    )


class RunStats(BaseModel):
    """Figures of a finished run."""

    duration_seconds: float
    tokens: int | None = None
    statements: dict[str, int] = Field(
        default_factory=dict, description=f"How many statements ended as {_values(Outcome)}."
    )
    pages_read: int = 0
    pages_failed: int = 0
    pages_cited: int = 0
    open_questions: int = 0


class RunOut(JobOut):
    """A run as its workspace lists it."""

    project_id: str | None = None
    pinned: bool = False
    expires_at: datetime | None = Field(..., description="Null for a pinned run.")
    stats: RunStats | None = Field(
        default=None, description="Null until it has succeeded, and for runs before version 3."
    )


class RunList(BaseModel):
    runs: list[RunOut]
    total: int = Field(..., description="Runs that match the filter, on all pages.")
    next: str | None = Field(..., description="Value of `after` for the next page.")


class ProjectOut(BaseModel):
    id: str
    name: str
    objective: str | None
    instructions: str | None
    depth: Depth
    report_style: ReportStyle
    model: str | None
    created_at: datetime
    updated_at: datetime
    archived: bool
    runs: int = Field(..., description="Runs in this project.")
    active_runs: int
    last_run_at: datetime | None


class WorkspaceOut(BaseModel):
    exists: bool = Field(..., description="False until something is saved under this key.")
    created_at: datetime | None = None
    projects: int = 0
    runs: dict[str, int] = Field(default_factory=dict, description="Number of runs by status.")
    pinned_runs: int = 0
    max_projects: int
    max_pinned_runs: int
    run_retention_days: int
    idle_days: int = Field(..., description="Unused for this long, a workspace is deleted.")


class ClaimOut(BaseModel):
    claimed: list[str] = Field(..., description="Ids of the runs that are in the workspace now.")


class SourceUse(BaseModel):
    """A run that read a page."""

    job_id: str
    topic: str
    number: int | None = Field(..., description="Number of the page in that report.")
    statements: int = Field(..., description="Statements of that report that rest on it.")


class LibrarySource(BaseModel):
    """A page with all runs of the workspace that read it."""

    url: str
    title: str
    kind: str | None
    published: str | None
    statements: int
    last_used: datetime
    problem: str = Field(..., description="Why it could not be read the last time, if so.")
    runs: list[SourceUse]


class SourceLibrary(BaseModel):
    sources: list[LibrarySource]
    total: int
    kinds: dict[str, int] = Field(..., description="Pages by kind, without the kind filter.")


class DayCount(BaseModel):
    date: str
    succeeded: int = 0
    failed: int = 0
    cancelled: int = 0


class AgentFigures(BaseModel):
    stage: str
    name: str
    runs: int = Field(..., description="Runs in which it worked.")
    failed: int = Field(..., description="Runs that ended while it was at work.")
    requests: int
    tokens: int
    median_seconds: float | None = Field(..., description="Without resumed runs.")


class ModelFigures(BaseModel):
    model: str
    requests: int
    failed: int
    prompt_tokens: int
    completion_tokens: int
    cost: float | None = Field(
        ..., description="In US dollars at the prices the operator entered; null without them."
    )


class AnalyticsOut(BaseModel):
    """What the runs of a workspace did, counted from what was stored about them."""

    days: int
    runs: dict[str, int] = Field(..., description="Runs by status.")
    reused: int = Field(..., description="Runs answered with a recent report; not in the rest.")
    per_day: list[DayCount]
    errors: dict[str, int]
    median_seconds: float | None = Field(..., description="Without resumed runs.")
    slowest_seconds: float | None
    tokens: int
    cost: float | None = Field(
        ..., description="In US dollars; null unless every model that was used has a price."
    )
    median_tokens: float | None = Field(..., description="Per finished run.")
    statements: dict[str, int]
    searches: int
    pages_read: int
    pages_failed: int
    pages_cited: int
    agents: list[AgentFigures]
    models: list[ModelFigures]


class SourceOut(BaseModel):
    title: str
    url: str
    snippet: str
    published: str | None = None
    provider: str
    query: str


class CitationCheckOut(BaseModel):
    matched: list[str] = Field(..., description="Report links found in retrieved search results.")
    unmatched: list[str] = Field(
        ..., description="Report links NOT found in search results; treat as unverified."
    )


class QuestionOut(BaseModel):
    text: str
    asked_by: str = Field(default="", description="The visitor's own Researcher, if any.")
    query: str = Field(..., description="The search made for this question.")
    gap: str = Field(..., description="What the pages did not answer; empty if nothing is open.")
    asked_on: str | None = Field(
        default=None, description="Day of the earlier run it comes from; null for this run."
    )


class PaperOut(BaseModel):
    """What PubMed or OpenAlex states about a paper; empty where they state nothing."""

    title: str
    doi: str
    authors: list[str] = Field(
        ..., description='"First Last" or "Last, First"; ends with "others" if there are more.'
    )
    groups: list[str] = Field(..., description="Authors that are a group and not a person.")
    year: str
    journal: str
    volume: str
    issue: str
    pages: str


class PageOut(BaseModel):
    number: int | None = Field(..., description="Its number in the report; null if not cited.")
    url: str
    title: str
    kind: str | None = Field(
        ...,
        description=f"{_values(SourceKind)}; judged by the address, or paper if OpenAlex "
        "lists it. Null if the page was not read.",
    )
    published: str | None = None
    problem: str = Field(..., description="Why the page could not be read; empty if it was.")
    accessed: str | None = Field(
        default=None, description="Day on which it was read; null if that was not noted."
    )
    reused: bool = Field(default=False, description="An earlier run read it, and this one did not.")
    abstract: bool = Field(default=False, description="Only the abstract of a paper was read.")
    paper: PaperOut | None = None


class QuoteOut(BaseModel):
    url: str
    text: str = Field(..., description="Copied from the page, never written by a model.")
    link: str = Field(..., description="Address that makes the browser scroll to the quote.")
    before: str = Field(default="", description="The sentence before it on the page.")
    after: str = Field(default="", description="The sentence after it.")


class FindingOut(BaseModel):
    id: int
    question: int | None = Field(
        ..., description="Position in `questions`; null if the check found it."
    )
    statement: str
    quotes: list[QuoteOut]
    found_on: str | None = Field(
        default=None, description="Day of the earlier run that found it; null for this run."
    )


class StatementOut(BaseModel):
    text: str
    section: str
    outcome: str = Field(..., description=f"{_values(Outcome)}.")
    findings: list[int] = Field(..., description="Ids of the findings it cites.")
    before: str = Field(..., description="Wording before it was corrected; empty if unchanged.")
    problem: str = Field(..., description="What the fact-checker objected to.")
    origins: list[str] = Field(
        default_factory=list,
        description="Who stands behind it: the sites of its pages, or single papers.",
    )
    labels: list[str] = Field(
        default_factory=list,
        description="single_source | forum_or_blog; only in the summary and the key findings.",
    )


class EvidenceOut(BaseModel):
    """What the report rests on: from a statement to the words on the page."""

    questions: list[QuestionOut]
    sources: list[PageOut]
    findings: list[FindingOut]
    statements: list[StatementOut]


class ResultOut(BaseModel):
    """Final output of a succeeded job."""

    job_id: str
    topic: str
    report_markdown: str = Field(..., description="The checked report with its references.")
    document_markdown: str = Field(
        ..., description="Report + retrieved sources + methodology (the download)."
    )
    research_notes: str = Field(..., description="The findings with their quotes.")
    code_examples: str = Field(..., description="The code example; empty if the topic needs none.")
    methodology_markdown: str
    sources: list[SourceOut]
    citation_check: CitationCheckOut
    search_queries: list[str]
    model: str
    provider: str
    duration_seconds: float
    token_usage: dict[str, Any]
    truncated: bool
    evidence: EvidenceOut | None = Field(
        default=None, description="Null for runs made before version 3."
    )
    created_at: datetime


class OwnRun(BaseModel):
    """Where a run is kept, for the workspace that it belongs to."""

    project_id: str | None
    pinned: bool
    expires_at: datetime | None = Field(..., description="Null while it is pinned.")


class JobDetail(JobOut):
    """A job plus its result (``null`` until the job has succeeded)."""

    result: ResultOut | None = None
    own: OwnRun | None = Field(
        default=None,
        description="Only for the caller's own workspace, which can change and delete the run.",
    )


class EventOut(BaseModel):
    id: int
    type: str
    stage: str | None = None
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class HealthOut(BaseModel):
    status: str
    version: str


class ReadinessCheck(BaseModel):
    name: str
    ok: bool
    detail: str


class ServiceOut(BaseModel):
    """How the last requests to a model or a search provider went, since the server started."""

    kind: str = Field(..., description="model | search")
    name: str
    requests: int = Field(..., description="Requests that are remembered, at most 20")
    failed: int
    last_outcome: str = Field(..., description="'ok' or the name of the error")
    seconds_ago: int
    failing: bool = Field(..., description="The last three failed, within 15 minutes")


class ReadinessOut(BaseModel):
    status: str = Field(..., description="ready | degraded | unavailable")
    version: str
    checks: list[ReadinessCheck]
    services: list[ServiceOut] = Field(default_factory=list)


class LimitsOut(BaseModel):
    max_topic_chars: int
    max_instructions_chars: int
    jobs_per_ip_per_hour: int
    jobs_per_ip_per_day: int
    global_jobs_per_day: int
    plans_per_ip_per_hour: int
    job_timeout_seconds: int
    max_concurrent_jobs: int


class ModelOut(BaseModel):
    id: str
    provider: str
    default: bool


class AgentOut(BaseModel):
    stage: str
    name: str
    task: str
    optional: bool = Field(..., description="Works only when the plan asks for it.")


class DepthOut(BaseModel):
    """What a run of this depth may use at most."""

    id: Depth
    questions: int
    pages: int
    papers: int = Field(..., description="Papers on top of the pages; 0 without a search for them.")


class MetaOut(BaseModel):
    version: str
    repository_url: str
    agents: list[AgentOut] = Field(..., description="The team, in the order of a run.")
    models: list[ModelOut]
    search_providers: list[str]
    depths: list[Depth]
    depth_limits: list[DepthOut] = Field(..., description="What a run may use, by its depth.")
    report_styles: list[ReportStyle]
    limits: LimitsOut
    persistence: str = Field(..., description="'persistent' or 'ephemeral' storage.")
    api_docs: bool = Field(..., description="Whether interactive docs are served at /api/docs.")


class UsageOut(BaseModel):
    """The caller's remaining quota (by client IP)."""

    jobs_this_hour: int
    jobs_per_ip_per_hour: int
    jobs_today: int
    jobs_per_ip_per_day: int
    global_jobs_today: int
    global_jobs_per_day: int
    active_jobs: int
    max_concurrent_jobs: int
    queued_jobs: int
    max_queued_jobs: int
