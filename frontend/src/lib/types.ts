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

export interface ResearchCreate {
  topic: string;
  instructions?: string | null;
  depth: Depth;
  report_style: ReportStyle;
  model?: string | null;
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
}

export interface JobOptions {
  depth: Depth;
  report_style: ReportStyle;
  model: string;
  instructions: string | null;
}

export interface JobError {
  code: string;
  message: string;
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
  /** What the pages did not answer; empty if nothing is open. */
  gap: string;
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
}

export interface QuoteOut {
  url: string;
  /** Copied from the page, never written by a model. */
  text: string;
  /** Address that makes the browser scroll to the quote. */
  link: string;
}

export interface FindingOut {
  id: number;
  /** Position in `questions`; null if the fact check found it. */
  question: number | null;
  statement: string;
  quotes: QuoteOut[];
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
