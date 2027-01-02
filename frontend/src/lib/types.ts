/**
 * TypeScript mirror of the backend API contract
 * (`src/research_team/web/schemas.py`). Datetimes are ISO-8601 strings in UTC.
 */

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export type StageStatus = "pending" | "running" | "completed" | "failed" | "cancelled" | "skipped";

export type Depth = "quick" | "standard" | "deep";

export type ReportStyle = "technical_report" | "executive_brief" | "tutorial";

// --------------------------------------------------------------------------
// Requests
// --------------------------------------------------------------------------
/** Shortest topic the API accepts; the longest one is a setting of the server (`LimitsOut`). */
export const MIN_TOPIC_CHARS = 3;

export interface PlanQuestion {
  text: string;
  /** What is typed into the search engine for it. */
  query: string;
  /** Name of one of the visitor's own Researchers; empty for the standard one. */
  asked_by: string;
}

export interface Plan {
  questions: PlanQuestion[];
  /** Whether the report gets a code example. */
  code: boolean;
  /** Whether papers are searched for too. */
  papers?: boolean;
}

export type CodeChoice = "auto" | "always" | "never";

export interface OwnResearcher {
  name: string;
  /** What it looks for. */
  focus: string;
}

/** What a run does differently from the standard team. */
export interface Team {
  planner_note: string;
  researcher_note: string;
  writer_note: string;
  researchers: OwnResearcher[];
  code: CodeChoice;
  only_sites: string[];
  blocked_sites: string[];
  /** Offer findings of earlier runs of the workspace; off if it is left out. */
  memory?: boolean;
}

export interface ResearchCreate {
  topic: string;
  instructions?: string | null;
  depth: Depth;
  report_style: ReportStyle;
  model?: string | null;
  project_id?: string | null;
  plan?: Plan | null;
  team?: Team | null;
  /** A finished run of the workspace whose findings are kept; `plan` has the further questions. */
  continues?: string | null;
}

export interface PlanRequest {
  topic: string;
  instructions?: string | null;
  depth: Depth;
  team?: Team | null;
}

export interface ProjectIn {
  name: string;
  objective: string | null;
  instructions: string | null;
  depth: Depth;
  report_style: ReportStyle;
  model: string | null;
}

export type ProjectChange = Partial<ProjectIn> & { archived?: boolean };

/** What is left out stays as it is; a `project_id` of null takes the run out of its project. */
export interface RunChange {
  project_id?: string | null;
  pinned?: boolean;
}

export interface RunQuery {
  q?: string;
  status?: readonly JobStatus[];
  /** Id of a project, or "none". */
  project?: string;
  pinned?: boolean;
  after?: string;
  limit?: number;
}

export type SourceOrder = "recent" | "used";

export interface SourceQuery {
  q?: string;
  kind?: string;
  project?: string;
  cited?: boolean;
  order?: SourceOrder;
  offset?: number;
  limit?: number;
}

// --------------------------------------------------------------------------
// Responses
// --------------------------------------------------------------------------
export interface ErrorBody {
  code: string;
  message: string;
  request_id: string | null;
  retry_after_seconds: number | null;
}

export interface StageOut {
  /** planning | research | coding | writing | checking (older runs: research | coding | synthesis) */
  stage: string;
  /** Display name of the agent running this stage. */
  agent: string;
  status: StageStatus;
  started_at: string | null;
  finished_at: string | null;
  attempts: number;
  searches: number;
  /** Pages read. */
  pages: number;
  llm_calls: number;
  tokens: number;
  /** How long the agent worked before the run was last resumed. */
  seconds_before: number;
}

export interface JobOptions {
  depth: Depth;
  report_style: ReportStyle;
  model: string;
  instructions: string | null;
  /** Null if the Planner made the plan. */
  plan: Plan | null;
  /** Null for the standard team. */
  team: Team | null;
}

export interface JobError {
  code: string;
  message: string;
}

/** The finished run that a run continues. */
export interface ContinuedRun {
  /** Null when it was deleted, and for everyone outside the workspace. */
  id: string | null;
  topic: string;
  /** UTC, e.g. "2027-01-02". */
  finished_on: string;
}

export interface JobOut {
  id: string;
  status: JobStatus;
  topic: string;
  options: JobOptions;
  stages: StageOut[];
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** 1-based position while queued; null otherwise. */
  queue_position: number | null;
  error: JobError | null;
  /** True when served from a recent identical run (only on creation responses). */
  cached: boolean;
  result_available: boolean;
  /** It stopped, and can go on without repeating what it already has. */
  resumable: boolean;
  /** Null or left out for a run that started with nothing. */
  continues?: ContinuedRun | null;
}

/** Figures of a finished run. */
export interface RunStats {
  duration_seconds: number;
  tokens: number | null;
  /** How many statements ended with each outcome. */
  statements: Partial<Record<StatementOutcome, number>>;
  pages_read: number;
  pages_failed: number;
  pages_cited: number;
  open_questions: number;
}

/** Where a run is kept; only its own workspace gets to know. */
export interface OwnRun {
  project_id: string | null;
  pinned: boolean;
  /** Null while it is pinned. */
  expires_at: string | null;
}

/** A run as its workspace lists it. */
export interface RunOut extends JobOut, OwnRun {
  stats: RunStats | null;
}

export interface RunList {
  runs: RunOut[];
  total: number;
  /** Pass it as `after` for the next page; null on the last one. */
  next: string | null;
}

export interface ProjectOut extends ProjectIn {
  id: string;
  created_at: string;
  updated_at: string;
  archived: boolean;
  runs: number;
  active_runs: number;
  last_run_at: string | null;
}

export interface WorkspaceOut {
  /** False until something is saved under this key. */
  exists: boolean;
  created_at: string | null;
  projects: number;
  /** Number of runs by status. */
  runs: Partial<Record<JobStatus, number>>;
  pinned_runs: number;
  max_projects: number;
  max_pinned_runs: number;
  run_retention_days: number;
  idle_days: number;
}

export interface SourceUse {
  job_id: string;
  topic: string;
  number: number | null;
  statements: number;
}

/** A page with all runs of the workspace that read it. */
export interface LibrarySource {
  url: string;
  title: string;
  kind: string | null;
  published: string | null;
  statements: number;
  last_used: string;
  /** Why it could not be read the last time, if so. */
  problem: string;
  runs: SourceUse[];
}

export interface SourceLibrary {
  sources: LibrarySource[];
  total: number;
  /** Pages by kind, without the kind filter. */
  kinds: Record<string, number>;
}

export interface DayCount {
  /** UTC, e.g. "2027-01-02". */
  date: string;
  succeeded: number;
  failed: number;
  cancelled: number;
}

export interface AgentFigures {
  stage: string;
  name: string;
  runs: number;
  failed: number;
  requests: number;
  tokens: number;
  median_seconds: number | null;
}

export interface ModelFigures {
  model: string;
  requests: number;
  failed: number;
  prompt_tokens: number;
  completion_tokens: number;
  /** US dollars; null unless the operator entered a price. */
  cost: number | null;
}

export interface AnalyticsOut {
  days: number;
  runs: Partial<Record<JobStatus, number>>;
  /** Answered with a recent report; not in the other figures. */
  reused: number;
  per_day: DayCount[];
  errors: Record<string, number>;
  median_seconds: number | null;
  slowest_seconds: number | null;
  tokens: number;
  cost: number | null;
  median_tokens: number | null;
  statements: Partial<Record<StatementOutcome, number>>;
  searches: number;
  pages_read: number;
  pages_failed: number;
  pages_cited: number;
  agents: AgentFigures[];
  models: ModelFigures[];
}

export interface JobCreated extends JobOut {
  /** Secret required to cancel the job. Returned once; null for existing jobs. */
  owner_token: string | null;
}

export interface SourceOut {
  title: string;
  url: string;
  snippet: string;
  published: string | null;
  provider: string;
  query: string;
}

export interface CitationCheckOut {
  /** Report links found in retrieved search results. */
  matched: string[];
  /** Report links NOT found in search results; treat as unverified. */
  unmatched: string[];
}

export interface QuestionOut {
  text: string;
  /** The search made for this question. */
  query: string;
  /** The visitor's own Researcher, if any. */
  asked_by: string;
  /** What the pages did not answer; empty if nothing is open. */
  gap: string;
  /** Day of the earlier run that it comes from; nothing for a question of this run. */
  asked_on?: string | null;
}

export interface PageOut {
  /** Its number in the report; null if it is not cited. */
  number: number | null;
  url: string;
  title: string;
  /** `retrieval.SourceKind`, judged by the address; null if the page was not read. */
  kind: string | null;
  published: string | null;
  /** Why the page could not be read; empty if it was. */
  problem: string;
  /** Day on which it was read; nothing if that was not noted. */
  accessed?: string | null;
  /** An earlier run read it, and this one did not. */
  reused?: boolean;
  /** Only the abstract of a paper was read. */
  abstract?: boolean;
  paper?: PaperOut | null;
}

/** What PubMed or OpenAlex states about a paper; empty where they state nothing. */
export interface PaperOut {
  title: string;
  doi: string;
  /** Ends with "others" if there are more. */
  authors: string[];
  /** Authors that are a group and not a person. */
  groups: string[];
  year: string;
  journal: string;
  volume: string;
  issue: string;
  pages: string;
}

export interface QuoteOut {
  url: string;
  /** Copied from the page, never written by a model. */
  text: string;
  /** Address that makes the browser scroll to the quote. */
  link: string;
  /** The sentences next to it on the page; empty or left out if there are none. */
  before?: string;
  after?: string;
}

export interface FindingOut {
  id: number;
  /** Position in `questions`; null if the fact check found it. */
  question: number | null;
  statement: string;
  quotes: QuoteOut[];
  /** Day of the earlier run that found it; nothing for a finding of this run. */
  found_on?: string | null;
}

export type StatementOutcome = "supported" | "corrected" | "unchecked" | "removed";

export interface StatementOut {
  text: string;
  section: string;
  outcome: StatementOutcome;
  /** Ids of the findings it cites. */
  findings: number[];
  /** Wording before it was corrected; empty if unchanged. */
  before: string;
  /** What the fact-checker objected to. */
  problem: string;
  /** Who stands behind it: the sites of its pages, or single papers. */
  origins?: string[];
  /** "single_source" or "forum_or_blog"; only in the summary and the key findings. */
  labels?: string[];
}

/** What a report rests on: from a statement to the words on the page. */
export interface EvidenceOut {
  questions: QuestionOut[];
  sources: PageOut[];
  findings: FindingOut[];
  statements: StatementOut[];
}

export interface ResultOut {
  job_id: string;
  topic: string;
  report_markdown: string;
  document_markdown: string;
  research_notes: string;
  code_examples: string;
  methodology_markdown: string;
  sources: SourceOut[];
  citation_check: CitationCheckOut;
  search_queries: string[];
  model: string;
  provider: string;
  duration_seconds: number;
  token_usage: Record<string, unknown>;
  truncated: boolean;
  /** Null for runs made before version 3. */
  evidence: EvidenceOut | null;
  created_at: string;
}

export interface JobDetail extends JobOut {
  result: ResultOut | null;
  /** Null for a run of another workspace. */
  own: OwnRun | null;
}

/** Event types emitted by the engine (`progress.EventType`) plus job-runner events. */
export type KnownEventType =
  | "queued"
  | "run_started"
  | "stage_started"
  | "stage_completed"
  | "stage_failed"
  | "stage_skipped"
  | "llm_call"
  | "search"
  | "page_read"
  | "findings"
  | "findings_reused"
  | "retry"
  | "quota_wait"
  | "provider_fallback"
  | "run_completed"
  | "run_failed"
  | "run_cancelled";

export interface EventOut {
  id: number;
  /** One of {@link KnownEventType}; unknown future types are displayed generically. */
  type: string;
  stage: string | null;
  message: string;
  data: Record<string, unknown>;
  timestamp: string;
}

export interface LimitsOut {
  max_topic_chars: number;
  max_instructions_chars: number;
  jobs_per_ip_per_hour: number;
  jobs_per_ip_per_day: number;
  global_jobs_per_day: number;
  plans_per_ip_per_hour: number;
  job_timeout_seconds: number;
  max_concurrent_jobs: number;
}

export interface ModelOut {
  id: string;
  provider: string;
  default: boolean;
}

/** One role of the team. */
export interface AgentOut {
  stage: string;
  name: string;
  task: string;
  /** Works only when the plan asks for it. */
  optional: boolean;
}

/** What a run of this depth may use at most. */
export interface DepthOut {
  id: Depth;
  questions: number;
  pages: number;
  /** Papers on top of the pages; 0 without a search for them. */
  papers?: number;
}

export interface MetaOut {
  version: string;
  repository_url: string;
  /** The team, in the order of a run. */
  agents: AgentOut[];
  models: ModelOut[];
  search_providers: string[];
  depths: Depth[];
  depth_limits: DepthOut[];
  report_styles: ReportStyle[];
  limits: LimitsOut;
  /** "persistent" or "ephemeral" storage. */
  persistence: string;
  /** Whether interactive docs are served at /api/docs. */
  api_docs: boolean;
}

export interface UsageOut {
  jobs_this_hour: number;
  jobs_per_ip_per_hour: number;
  jobs_today: number;
  jobs_per_ip_per_day: number;
  global_jobs_today: number;
  global_jobs_per_day: number;
  active_jobs: number;
  max_concurrent_jobs: number;
  queued_jobs: number;
  max_queued_jobs: number;
}

export const TERMINAL_STATUSES: ReadonlySet<JobStatus> = new Set([
  "succeeded",
  "failed",
  "cancelled",
]);

export function isTerminal(status: JobStatus): boolean {
  return TERMINAL_STATUSES.has(status);
}

export function isActive(status: JobStatus): boolean {
  return status === "queued" || status === "running";
}
