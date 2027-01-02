import { formatRetryAfter } from "./format";
import type { ApiError } from "./api";
import type { Depth, DepthOut, JobStatus, ReportStyle, StageStatus, StatementOutcome } from "./types";

/**
 * The entry for a value of the API, or undefined for one this page does not know:
 * the server may be newer than a page that is already open.
 */
export function lookup<T>(entries: Readonly<Record<string, T>>, value: string): T | undefined {
  return Object.hasOwn(entries, value) ? entries[value] : undefined;
}

/** "fact_check" as "Fact check": the name of a value without a label of its own. */
export function readable(value: string): string {
  const words = value.replaceAll("_", " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const DEPTH_INFO: Record<Depth, { label: string; description: string }> = {
  quick: { label: "Quick", description: "The fastest, good for a first overview." },
  standard: { label: "Standard", description: "Follows up on what the first pages leave open." },
  deep: { label: "Deep", description: "The broadest, and the slowest." },
};

/** What a depth means, with the server's own limits once they are known. */
export function depthDescription(depth: Depth, limits: readonly DepthOut[] | undefined): string {
  const { description } = DEPTH_INFO[depth];
  const limit = limits?.find((item) => item.id === depth);
  if (!limit) return description;
  const { questions, pages, papers } = limit;
  return `Up to ${questions} questions${papers ? `, ${pages} pages and ${papers} papers` : ` and ${pages} pages`}. ${description}`;
}

export const REPORT_STYLE_INFO: Record<ReportStyle, { label: string; description: string }> = {
  technical_report: {
    label: "Technical report",
    description: "Summary, findings by subject, recommendations, and what stays open.",
  },
  executive_brief: {
    label: "Executive brief",
    description: "A short summary, the key findings as bullets, and recommendations.",
  },
  tutorial: {
    label: "Tutorial",
    description: "What has to be in place, numbered steps, and common mistakes.",
  },
};

export const depthLabel = (depth: string) => lookup(DEPTH_INFO, depth)?.label ?? readable(depth);
export const reportStyleLabel = (style: string) => lookup(REPORT_STYLE_INFO, style)?.label ?? readable(style);

const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

const STAGE_STATUS_LABEL: Record<StageStatus, string> = {
  pending: "Waiting",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  skipped: "Not needed",
};

const SOURCE_KIND_LABEL: Record<string, string> = {
  paper: "Research paper",
  government: "Public authority",
  documentation: "Documentation",
  code: "Source code",
  reference: "Reference work",
  news: "News",
  blog: "Blog",
  forum: "Forum",
  web: "Website",
};

const OUTCOME_LABEL: Record<StatementOutcome, string> = {
  supported: "Confirmed",
  corrected: "Corrected, then confirmed",
  unchecked: "Not checked",
  removed: "Removed",
};

export const sourceKindLabel = (kind: string) => lookup(SOURCE_KIND_LABEL, kind) ?? readable(kind);
export const outcomeLabel = (outcome: string) => lookup(OUTCOME_LABEL, outcome) ?? readable(outcome);
export const jobStatusLabel = (status: string) => lookup(JOB_STATUS_LABEL, status) ?? readable(status);
export const stageStatusLabel = (status: string) => lookup(STAGE_STATUS_LABEL, status) ?? readable(status);

export interface ErrorPresentation {
  title: string;
  message: string;
  /** e.g. "Try again in about an hour." */
  hint: string | null;
}

const API_ERROR_TITLES: Record<string, string> = {
  hourly_limit: "Hourly limit reached",
  daily_limit: "Daily limit reached",
  global_daily_limit: "Daily capacity reached",
  server_busy: "The research queue is full",
  too_many_requests: "Too many requests",
  too_many_streams: "Too many open live views",
  not_configured: "Research is not available on this server",
  invalid_request: "Please check your request",
  invalid_topic: "Please check the topic",
  topic_too_long: "The topic is too long",
  instructions_too_long: "The instructions are too long",
  invalid_model: "That model is not available",
  invalid_idempotency_key: "Please try again",
  not_found: "Not found",
  forbidden: "Not allowed",
  already_finished: "This run has already finished",
  not_ready: "There is no report yet",
  payload_too_large: "The request is too large",
  invalid_name: "Please check the name",
  too_many_questions: "The plan has too many questions",
  unknown_researcher: "A question has no Researcher",
  plan_failed: "The Planner gave no plan",
  rate_limited: "The AI provider is busy",
  hourly_plan_limit: "No plan previews left for this hour",
  global_plan_limit: "No plan previews left for today",
  not_resumable: "This run cannot be resumed",
  no_evidence: "This report cannot be continued",
  plan_required: "A further question is missing",
  too_many_projects: "The workspace is full",
  too_many_pinned: "No more runs can be pinned",
  too_many_workspaces: "Too many new workspaces",
  workspace_required: "No workspace",
  invalid_workspace_key: "The workspace key is not valid",
  network_error: "Can't reach the server",
};

/** User-facing title, message and retry hint for an API error. */
export function describeApiError(error: ApiError): ErrorPresentation {
  const title =
    lookup(API_ERROR_TITLES, error.code) ??
    (error.status >= 500 ? "The server ran into a problem" : "Something went wrong");
  const hint =
    error.retryAfterSeconds !== null && error.retryAfterSeconds > 0
      ? `Try again in ${formatRetryAfter(error.retryAfterSeconds)}.`
      : null;
  return { title, message: error.message, hint };
}

const JOB_ERROR_INFO: Record<string, { title: string; hint: string | null }> = {
  rate_limited: {
    title: "AI provider rate limit reached",
    hint: "Free-tier model quotas are shared by everyone using this instance and apply per minute and per day.",
  },
  provider_unavailable: {
    title: "AI provider unavailable",
    hint: null,
  },
  no_sources: {
    title: "No sources to work with",
    hint: "A report is only written from web sources, never from the model's memory.",
  },
  timeout: {
    title: "Time limit exceeded",
    hint: "Try the Quick depth or a narrower topic so the run finishes within the limit.",
  },
  cancelled: { title: "Run cancelled", hint: null },
  interrupted: {
    title: "Interrupted by a server restart",
    hint: "The server restarted while this run was in progress. Start it again to get a report.",
  },
  configuration: {
    title: "Server configuration problem",
    hint: "The operator of this instance needs to fix its configuration.",
  },
  workflow_error: { title: "The research run failed", hint: "Starting the run again often helps." },
  invalid_request: { title: "The request could not be processed", hint: null },
  internal_error: { title: "Unexpected server error", hint: "Please try again later." },
};

/** Presentation for a job-level `error.code` (see `jobs._error_for`). */
export function describeJobError(code: string, message: string): ErrorPresentation {
  const info = lookup(JOB_ERROR_INFO, code) ?? { title: "The research run failed", hint: null };
  return { title: info.title, message: message || "The run did not complete.", hint: info.hint };
}
