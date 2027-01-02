/**
 * Typed client for the backend HTTP API.
 *
 * Calls are same-origin by default (the FastAPI app serves this build). For
 * split hosting set `VITE_API_BASE_URL` (e.g. `https://api.example.com`) at
 * build time; the backend must then list this site in `CORS_ORIGINS`.
 */
import { recordServerDate } from "./clock";
import type {
  AnalyticsOut,
  ErrorBody,
  EventOut,
  JobCreated,
  JobDetail,
  JobOut,
  MetaOut,
  Plan,
  PlanRequest,
  ProjectChange,
  ProjectIn,
  ProjectOut,
  ResearchCreate,
  RunChange,
  RunList,
  RunOut,
  RunQuery,
  SourceLibrary,
  SourceQuery,
  Team,
  UsageOut,
  WorkspaceOut,
} from "./types";
import { workspaceKey } from "./workspaceKey";

function normalizeBase(value: string | undefined): string {
  const base = (value ?? "").trim();
  return base.endsWith("/") ? base.slice(0, -1) : base;
}

export const API_BASE = normalizeBase(import.meta.env.VITE_API_BASE_URL);

/** Absolute or same-origin URL for an API path such as `/api/v1/meta`. */
export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/** An error from the API (or the network), always carrying a user-safe message. */
export class ApiError extends Error {
  /** HTTP status; 0 when the server could not be reached. */
  readonly status: number;
  /** Stable machine-readable code, e.g. `daily_limit` or `network_error`. */
  readonly code: string;
  readonly requestId: string | null;
  readonly retryAfterSeconds: number | null;

  constructor(
    status: number,
    code: string,
    message: string,
    options: { requestId?: string | null; retryAfterSeconds?: number | null } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = options.requestId ?? null;
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }
}

const FALLBACK_MESSAGES: Record<number, string> = {
  400: "The request was not accepted by the server.",
  403: "You are not allowed to do that.",
  404: "The requested resource was not found.",
  409: "That action is not possible right now.",
  413: "The request is too large.",
  422: "Some of the information you entered is not valid.",
  429: "Too many requests. Please wait a moment and try again.",
  500: "The server ran into an unexpected problem.",
  502: "The server is starting or temporarily unreachable. Please try again shortly.",
  503: "The service is temporarily unavailable. Please try again shortly.",
  504: "The server took too long to respond. Please try again.",
};

export const NETWORK_ERROR_MESSAGE =
  "Could not reach the server. Check your connection and try again.";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseRetryAfterHeader(value: string | null): number | null {
  if (!value) return null;
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) return Math.round(seconds);
  const date = Date.parse(value);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.round((date - Date.now()) / 1000));
}

/**
 * Extract the `{"error": {...}}` envelope from a JSON body, if present.
 * Returns null for anything that does not match the contract.
 */
export function parseErrorBody(body: unknown): ErrorBody | null {
  if (!isRecord(body) || !isRecord(body.error)) return null;
  const { code, message, request_id: requestId, retry_after_seconds: retry } = body.error;
  if (typeof code !== "string" || typeof message !== "string" || !code || !message) return null;
  return {
    code,
    message,
    request_id: typeof requestId === "string" ? requestId : null,
    retry_after_seconds: typeof retry === "number" && Number.isFinite(retry) ? retry : null,
  };
}

/** Convert a non-OK response into an {@link ApiError}; never throws. */
export async function errorFromResponse(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    const text = await response.text();
    body = text ? (JSON.parse(text) as unknown) : null;
  } catch {
    body = null; // HTML error pages from proxies, empty bodies, ...
  }
  const envelope = parseErrorBody(body);
  const headerRetry = parseRetryAfterHeader(response.headers.get("Retry-After"));
  const requestId = response.headers.get("X-Request-ID");
  if (envelope) {
    return new ApiError(response.status, envelope.code, envelope.message, {
      requestId: envelope.request_id ?? requestId,
      retryAfterSeconds: envelope.retry_after_seconds ?? headerRetry,
    });
  }
  const message =
    FALLBACK_MESSAGES[response.status] ??
    (response.status >= 500
      ? "The server ran into an unexpected problem."
      : "The request could not be completed.");
  return new ApiError(response.status, `http_${response.status}`, message, {
    requestId,
    retryAfterSeconds: headerRetry,
  });
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Send the key of the visitor's workspace along. */
  workspace?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.workspace) headers["X-Workspace-Key"] = workspaceKey.get();
  const sentAt = Date.now();
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
      credentials: "same-origin",
    });
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(0, "network_error", NETWORK_ERROR_MESSAGE);
  }
  recordServerDate(response.headers.get("Date"), sentAt, Date.now());
  if (!response.ok) throw await errorFromResponse(response);
  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(response.status, "invalid_response", "The server sent an unexpected response.");
  }
}

const jobPath = (id: string) => `/api/v1/research/${encodeURIComponent(id)}`;
const projectPath = (id: string) => `/api/v1/projects/${encodeURIComponent(id)}`;

/** "?a=1&b=2" without the values that are not set. */
export function queryString(values: object): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(values) as [string, unknown][]) {
    for (const one of Array.isArray(value) ? (value as unknown[]) : [value]) {
      if (typeof one === "string" ? one !== "" : typeof one === "number" || typeof one === "boolean") {
        query.append(name, String(one));
      }
    }
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

export const api = {
  meta: (signal?: AbortSignal) => request<MetaOut>("/api/v1/meta", { signal }),

  usage: (signal?: AbortSignal) => request<UsageOut>("/api/v1/usage", { signal }),

  /** A new job, or the existing or cached one that answers the same request. */
  createResearch: (body: ResearchCreate, idempotencyKey: string, signal?: AbortSignal) =>
    request<JobCreated>("/api/v1/research", {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
      signal,
      workspace: true,
    }),

  /** The questions a run would work on; asks the Planner. */
  plan: (body: PlanRequest, signal?: AbortSignal) =>
    request<Plan>("/api/v1/plan", { method: "POST", body, signal }),

  getJob: (id: string, signal?: AbortSignal) => request<JobDetail>(jobPath(id), { signal, workspace: true }),

  log: (id: string, signal?: AbortSignal) => request<EventOut[]>(`${jobPath(id)}/log`, { signal }),

  getStatus: (id: string, signal?: AbortSignal) => request<JobOut>(`${jobPath(id)}/status`, { signal, workspace: true }),

  cancel: (id: string) => request<JobOut>(`${jobPath(id)}/cancel`, { method: "POST", workspace: true }),

  resume: (id: string) => request<JobOut>(`${jobPath(id)}/resume`, { method: "POST", workspace: true }),

  // --- the workspace --------------------------------------------------------
  workspace: (signal?: AbortSignal) => request<WorkspaceOut>("/api/v1/workspace", { signal, workspace: true }),

  deleteWorkspace: () => request<void>("/api/v1/workspace", { method: "DELETE", workspace: true }),

  /** Take over runs that this browser started before it had a workspace; returns their ids. */
  claim: (runs: { id: string; owner_token: string }[], signal?: AbortSignal) =>
    request<{ claimed: string[] }>("/api/v1/workspace/claim", {
      method: "POST",
      body: { runs },
      signal,
      workspace: true,
    }),

  runs: (query: RunQuery, signal?: AbortSignal) =>
    request<RunList>(`/api/v1/research${queryString(query)}`, { signal, workspace: true }),

  changeRun: (id: string, change: RunChange) =>
    request<RunOut>(jobPath(id), { method: "PATCH", body: change, workspace: true }),

  deleteRun: (id: string) => request<void>(jobPath(id), { method: "DELETE", workspace: true }),

  projects: (signal?: AbortSignal) => request<ProjectOut[]>("/api/v1/projects", { signal, workspace: true }),

  createProject: (body: ProjectIn) =>
    request<ProjectOut>("/api/v1/projects", { method: "POST", body, workspace: true }),

  changeProject: (id: string, body: ProjectChange) =>
    request<ProjectOut>(projectPath(id), { method: "PATCH", body, workspace: true }),

  deleteProject: (id: string, withRuns: boolean) =>
    request<void>(`${projectPath(id)}${queryString({ with_runs: withRuns })}`, { method: "DELETE", workspace: true }),

  sources: (query: SourceQuery, signal?: AbortSignal) =>
    request<SourceLibrary>(`/api/v1/sources${queryString(query)}`, { signal, workspace: true }),

  analytics: (days: number, signal?: AbortSignal) =>
    request<AnalyticsOut>(`/api/v1/analytics${queryString({ days })}`, { signal, workspace: true }),

  team: (signal?: AbortSignal) => request<Team>("/api/v1/team", { signal, workspace: true }),

  saveTeam: (team: Team) => request<Team>("/api/v1/team", { method: "PUT", body: team, workspace: true }),

  downloadUrl: (id: string, format: "md" | "json" | "bib") =>
    apiUrl(`${jobPath(id)}/download?format=${format}`),

  eventsUrl: (id: string, after: number) =>
    apiUrl(`${jobPath(id)}/events${after > 0 ? `?after=${after}` : ""}`),
};

/** Normalize anything thrown by the client into an {@link ApiError}. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError(0, "unknown_error", "Something went wrong. Please try again.");
}
