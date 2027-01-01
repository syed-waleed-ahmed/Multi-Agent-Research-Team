# HTTP API

Interactive documentation (OpenAPI / Swagger UI) is served by the app at
**`/api/docs`** (ReDoc at `/api/redoc`, schema at `/api/openapi.json`). This
page summarises the contract; `src/research_team/web/schemas.py` is the
source of truth.

* Base path: `/api/v1` for resources; `/api/health*` for infrastructure.
* All responses are JSON except the event stream and downloads.
* Every response carries an `X-Request-ID` header (send your own to correlate).
* There are no accounts. What belongs to somebody is opened with the key of a
  [workspace](#workspaces).

## Endpoints

| Method | Path | Purpose | Success |
| --- | --- | --- | --- |
| GET | `/api/health` | Liveness | 200 |
| GET | `/api/health/ready` | Readiness: database, configuration, job runner, LLM provider, search | 200 (`ready`/`degraded`) or 503 |
| GET | `/api/v1/meta` | The agents and their tasks, models, depths and their limits, report styles, quotas, persistence mode, version | 200 |
| GET | `/api/v1/usage` | The caller's quota usage in the last hour and day (by client IP) | 200 |
| POST | `/api/v1/plan` | The questions a run would work on, without starting it | 200 |
| POST | `/api/v1/research` | Submit a research job | 202 new · 200 existing/cached |
| GET | `/api/v1/research/{id}` | Job + result (when succeeded) | 200 |
| GET | `/api/v1/research/{id}/status` | Lightweight status for polling | 200 |
| GET | `/api/v1/research/{id}/events` | Live progress (Server-Sent Events) | 200 stream |
| GET | `/api/v1/research/{id}/log` | The same events at once, as a JSON list | 200 |
| GET | `/api/v1/research/{id}/result` | Final result | 200 · 409 until succeeded |
| POST | `/api/v1/research/{id}/cancel` | Cancel (`X-Owner-Token`, or the key of its workspace) | 202 |
| POST | `/api/v1/research/{id}/resume` | Continue a run that failed or was cancelled (the same) | 202 |
| DELETE | `/api/v1/research/{id}` | Delete a run with its report (the same) | 204 |
| GET | `/api/v1/research/{id}/download?format=md\|json` | Attachment download | 200 |

These need the header `X-Workspace-Key`, see [Workspaces](#workspaces):

| Method | Path | Purpose |
| --- | --- | --- |
| GET, DELETE | `/api/v1/workspace` | What it holds and its limits · delete it with everything in it |
| POST | `/api/v1/workspace/claim` | Take over runs that were started without a workspace |
| GET | `/api/v1/research` | Its runs: `q`, `status` (repeatable), `project`, `pinned`, `after`, `limit` |
| PATCH | `/api/v1/research/{id}` | Pin a run, or move it to a project |
| GET, POST | `/api/v1/projects` | List or create projects |
| PATCH, DELETE | `/api/v1/projects/{id}` | Change, archive or delete a project (`?with_runs=true` deletes its runs too) |
| GET | `/api/v1/sources` | The pages its runs read: `q`, `kind`, `project`, `cited`, `order`, `offset`, `limit` |
| GET | `/api/v1/analytics?days=30` | Its runs, agents, models and checks in figures |
| GET, PUT | `/api/v1/team` | The saved team settings |

## Submitting a job

```bash
curl -s -X POST http://localhost:8000/api/v1/research \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 7d3c2a7e-6a4e-4a58-9d6b-1f0b8f1b2c3d' \
  -d '{
        "topic": "How to choose a vector database for RAG",
        "instructions": "Audience: backend engineers",
        "depth": "standard",
        "report_style": "technical_report",
        "model": "openai/gpt-oss-120b"
      }'
```

| Field | Type | Notes |
| --- | --- | --- |
| `topic` | string | 3 – `MAX_TOPIC_CHARS` (default 300) characters |
| `instructions` | string? | ≤ `MAX_INSTRUCTIONS_CHARS` (default 1000) |
| `depth` | `quick` \| `standard` \| `deep` | Questions and pages of a run; `GET /api/v1/meta` → `depth_limits` has the numbers |
| `report_style` | `technical_report` \| `executive_brief` \| `tutorial` | Shape of the final report |
| `model` | string? | One of `GET /api/v1/meta` → `models[].id` |
| `plan` | object? | Questions and searches to use instead of the Planner's, see [Plan and team](#plan-and-team) |
| `team` | object? | What is different about the team |
| `project_id` | string? | A project of the workspace whose key comes with the request |

Response (`202`): a job with `status: "queued"`, its `stages`, and an
`owner_token` that is returned **only once**. Keep it to cancel, continue or delete the
run without a workspace.
A `200` returns an existing job instead: the same `Idempotency-Key` (24 h), an
identical request from you that is still active, or an identical request
answered recently (`cached: true`, consumes no quota).

## Plan and team

`POST /api/v1/plan` takes `topic`, `instructions`, `depth` and `team`, asks the Planner and
returns the plan. It costs one small model request and has limits of its own
(`PLANS_PER_IP_PER_HOUR`, `PLANS_PER_DAY`). Change the plan as you like and send it as `plan`
with the run, which then does not ask the Planner again:

```json
{
  "questions": [
    {"text": "Which attacks does a SameSite cookie not stop?", "query": "SameSite cookie limitations CSRF", "asked_by": "Skeptic"}
  ],
  "code": false
}
```

A plan has at most as many questions as the depth allows (`depth_limits[].questions`).

`team` says what the run does differently from the standard team. Everything in it is optional:

```json
{
  "planner_note": "Ask about costs too.",
  "researcher_note": "", "writer_note": "Write for nurses.",
  "researchers": [{"name": "Skeptic", "focus": "risks and how they are prevented"}],
  "code": "auto",
  "only_sites": ["who.int"], "blocked_sites": ["example.org"]
}
```

* Up to three own `researchers` take the first questions of the plan, so a run costs no more
  than without them. `asked_by` in a plan names one of them.
* `code` is `auto` (the Planner decides), `always` or `never`. A `plan` in the same request
  decides for itself.
* A site includes its subdomains.
* The Fact-checker takes no settings, so that its verdict means the same in every report.

The report's methodology names what was changed. `GET` and `PUT /api/v1/team` keep the settings
in a workspace as a default for a form. The server never applies them by itself: a run does
only what its own request says.

## Workspaces

A workspace keeps runs, projects and team settings together. It belongs to whoever has its key:
32 random bytes as base64url without padding (43 characters), made by the client and sent as
`X-Workspace-Key`.

```bash
KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
curl -s localhost:8000/api/v1/research -H "X-Workspace-Key: $KEY"
```

* The server stores only a hash of the key. **A lost key cannot be replaced**, and there is no
  other way into the workspace.
* A workspace comes into being when something is first saved under its key.
* Its runs stay for `WORKSPACE_RETENTION_DAYS` (90) instead of `JOB_RETENTION_DAYS` (7). A pinned
  run does not expire; `GET /api/v1/workspace` names how many can be pinned.
* A workspace that nobody opens for `WORKSPACE_IDLE_DAYS` (180) is deleted.
* A run can be opened by everyone who has its link, in a workspace or not. With the key of its
  workspace, `GET /api/v1/research/{id}` also says where it is kept (`own`).
* The list of runs is paged: pass `next` of one page as `after` of the next.
* Figures in `analytics` are counted from the stored runs. A run answered with a recent report
  is counted under `reused` only. `cost` is `null` unless the operator has entered a price
  (`MODEL_PRICES`) for every model that was used.

## Job object

```json
{
  "id": "1f110bf132d11602591a555a38dd8cfa",
  "status": "running",
  "topic": "How to choose a vector database for RAG",
  "options": {"depth": "standard", "report_style": "technical_report", "model": "openai/gpt-oss-120b", "instructions": null, "plan": null, "team": null},
  "stages": [
    {"stage": "planning", "agent": "Planner", "status": "completed", "started_at": "…", "finished_at": "…", "attempts": 1, "searches": 0, "pages": 0, "llm_calls": 1, "tokens": 700},
    {"stage": "research", "agent": "Researcher", "status": "running", "started_at": "…", "finished_at": null, "attempts": 1, "searches": 4, "pages": 7, "llm_calls": 2, "tokens": 0},
    {"stage": "coding", "agent": "Coder", "status": "skipped", "started_at": null, "finished_at": null, "attempts": 0, "searches": 0, "pages": 0, "llm_calls": 0},
    {"stage": "writing", "agent": "Writer", "status": "pending", "started_at": null, "finished_at": null, "attempts": 0, "searches": 0, "pages": 0, "llm_calls": 0},
    {"stage": "checking", "agent": "Fact-checker", "status": "pending", "started_at": null, "finished_at": null, "attempts": 0, "searches": 0, "pages": 0, "llm_calls": 0}
  ],
  "created_at": "…", "started_at": "…", "finished_at": null,
  "queue_position": null, "error": null, "cached": false, "result_available": false, "resumable": false
}
```

Job `status`: `queued → running → succeeded | failed | cancelled`.
A run that stopped with `resumable: true` can go on with `POST …/resume`. It repeats no model
request, search or page that it already had, for three days and at most three times.
Stage `status`: `pending | running | completed | skipped | failed | cancelled`. The Coder is
`skipped` when the plan needs no code example.

Runs made before version 3 have the stages `research`, `coding` and `synthesis`. Take the names
and their order from the response instead of assuming them.

## Live progress (SSE)

```bash
curl -N http://localhost:8000/api/v1/research/$ID/events
```

```text
retry: 3000

id: 5
data: {"id":5,"type":"search","stage":"research","message":"Searched: vector database benchmarks","data":{"query":"vector database benchmarks","results":5,"ok":true},"timestamp":"…"}

event: end
data: {"status": "succeeded"}
```

* Each event is a default `message` event whose JSON matches `EventOut`.
* Event `type`s: `queued`, `run_started`, `stage_started`, `stage_completed`,
  `stage_skipped`, `stage_failed`, `llm_call`, `search`, `page_read`, `findings`, `quota_wait`,
  `retry`, `provider_fallback`, `run_completed`, `run_failed`, `run_cancelled`.
  New types can be added, so ignore the ones you do not know.
* A cancelled job ends with `run_cancelled`, whether it was queued or running; a job
  that exceeds its time limit ends with `run_failed`.
* Resume with `Last-Event-ID` (browsers do this automatically) or `?after=<id>`.
* The stream ends with a named `end` event once the job is terminal; a comment
  heartbeat is sent every 15 s.
* Every event reflects a real engine state transition — nothing is simulated.

## Result object (`GET …/result`)

| Field | Content |
| --- | --- |
| `report_markdown` | The checked report. Its citations open the page at the quoted words. |
| `evidence` | What the report rests on, see below. `null` for runs made before version 3. |
| `document_markdown` | The download: the report, the pages that were read, and the methodology. |
| `research_notes`, `code_examples`, `methodology_markdown` | The findings, the code example (empty if there is none) and the methodology, each as Markdown. |
| `sources[]` | The pages that the report cites and the ones that were read besides: `title`, `url`, `snippet`, `published`, `provider`, `query`. |
| `citation_check` | `matched[]` and `unmatched[]`: links of the report that a search did or did not return. |
| `search_queries[]`, `model`, `provider`, `duration_seconds`, `token_usage`, `truncated`, `created_at` | Facts about the run. |

`evidence` connects each statement to the words on a page:

```json
{
  "questions": [{"text": "…", "query": "…", "asked_by": "", "gap": "What the pages did not answer, or empty"}],
  "sources": [{"number": 1, "url": "…", "title": "…", "kind": "documentation", "published": null, "problem": ""}],
  "findings": [{"id": 4, "question": 0, "statement": "…", "quotes": [{"url": "…", "text": "Copied from the page.", "link": "https://…#:~:text=…"}]}],
  "statements": [{"text": "…", "section": "Key findings", "outcome": "corrected", "findings": [4], "before": "The first wording", "problem": "What the Fact-checker objected to"}]
}
```

* `outcome` is `supported`, `corrected`, `removed` (not in the report any more) or `unchecked`
  (in the report and marked there). It is the verdict of a language model.
* `sources[].number` is the number in the report, or `null` if the page is not cited. `problem`
  says why a page could not be read.
* `sources[].kind` is judged by the address alone.

## Errors

All errors share one envelope:

```json
{"error": {"code": "daily_limit", "message": "You have reached the daily limit …", "request_id": "9f2c…", "retry_after_seconds": 86400}}
```

| HTTP | `code` | Meaning |
| --- | --- | --- |
| 401 | `workspace_required`, `invalid_workspace_key` | `X-Workspace-Key` is missing · is not a key |
| 403 | `forbidden` | Neither the owner token nor the workspace key of this run |
| 404 | `not_found` | Unknown run or project (or expired and deleted) |
| 405 | `method_not_allowed` | The path exists, but not for this HTTP method |
| 409 | `not_ready`, `already_finished`, `not_resumable` | Result not available yet · job already terminal · the run cannot go on |
| 409 | `too_many_projects`, `too_many_pinned` | The workspace is full |
| 413 | `payload_too_large` | Body exceeds `MAX_REQUEST_BYTES` |
| 422 | `invalid_request`, `invalid_topic`, `topic_too_long`, `instructions_too_long`, `invalid_model`, `invalid_idempotency_key`, `invalid_name`, `too_many_questions`, `unknown_researcher` | Validation |
| 429 | `too_many_requests`, `hourly_limit`, `daily_limit`, `global_daily_limit`, `hourly_plan_limit`, `global_plan_limit`, `too_many_streams`, `too_many_workspaces` | Limits (`Retry-After` header set) |
| 503 | `server_busy`, `not_configured`, `plan_failed`, `rate_limited` | Queue full · engine not configured · the Planner gave no answer in time |
| 500 | `internal_error` | Unexpected error (details only in server logs) |

Failed jobs carry `error.code` ∈ `rate_limited`, `provider_unavailable`,
`no_sources`, `timeout`, `cancelled`, `interrupted`, `configuration`,
`workflow_error`, `internal_error`, with a user-safe `message`. `no_sources`
means that the web search failed or found nothing, that no page could be read, or that the
pages did not answer the questions. No report is written then.
