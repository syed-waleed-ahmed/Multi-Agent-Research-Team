# HTTP API

The contract of the API for client developers. A running server also serves it as an OpenAPI document at
`/api/openapi.json`, with an interactive page at `/api/docs` and ReDoc at `/api/redoc`, unless `ENABLE_API_DOCS` is
`false`.

Contents: [Conventions](#conventions) · [Endpoints](#endpoints) · [Start a run](#start-a-run) · [Follow a
run](#follow-a-run) · [Read the result](#read-the-result) · [Plan and team](#plan-and-team) · [Ask further
questions](#ask-further-questions) · [Cancel, resume and delete](#cancel-resume-and-delete) · [Workspaces](#workspaces)
· [Limits](#limits) · [Errors](#errors) · [Health](#health)

## Conventions

- Resources are under `/api/v1`, health checks under `/api/health`.
- Requests and responses are JSON, except the event stream and the Markdown download. Times are ISO 8601 in UTC.
- A field that an endpoint does not know is refused with `422`. Responses can gain fields, and events can gain types, so
  ignore what you do not know.
- Every response has an `X-Request-ID` header. Send your own (8 to 64 characters of `A-Za-z0-9._-`) to find a request in
  the server log.
- There are no accounts. A run is opened by its id, a 128-bit random value: whoever has the link can read the run.
  Changing it takes the owner token or the key of its [workspace](#workspaces).
- A browser can call the API from another origin only if the server lists that origin in `CORS_ORIGINS`.

The examples use a local server:

```bash
API=http://localhost:8000/api/v1
```

## Endpoints

| Method | Path | Purpose | Success |
| --- | --- | --- | --- |
| GET | `/api/health` | The process answers | 200 |
| GET | `/api/health/ready` | Database, configuration, job runner, model provider and search | 200 or 503 |
| GET | `/api/v1/meta` | Agents, models, depths and their limits, report styles, quotas, version | 200 |
| GET | `/api/v1/usage` | What the caller's address and the whole server have used of their quotas | 200 |
| POST | `/api/v1/plan` | The questions a run would work on, without starting it | 200 |
| POST | `/api/v1/research` | Start a run | 202, or 200 for an existing one |
| GET | `/api/v1/research/{id}` | The run, with its result when it has succeeded | 200 |
| GET | `/api/v1/research/{id}/status` | The same without the result, for polling | 200 |
| GET | `/api/v1/research/{id}/events` | Progress as Server-Sent Events | 200 |
| GET | `/api/v1/research/{id}/log` | The same events as a JSON list | 200 |
| GET | `/api/v1/research/{id}/result` | The result | 200 |
| GET | `/api/v1/research/{id}/download` | The report as a file, `?format=md` (default) or `json`, or its sources as `bib` | 200 |

These need the `X-Owner-Token` of the run or the `X-Workspace-Key` of its workspace:

| Method | Path | Purpose | Success |
| --- | --- | --- | --- |
| POST | `/api/v1/research/{id}/cancel` | Stop a queued or running run | 202 |
| POST | `/api/v1/research/{id}/resume` | Let a run that failed or was cancelled go on | 202 |
| DELETE | `/api/v1/research/{id}` | Delete a run with its report and events | 204 |

These need `X-Workspace-Key`:

| Method | Path | Purpose | Success |
| --- | --- | --- | --- |
| GET | `/api/v1/workspace` | What the workspace holds, and its limits | 200 |
| DELETE | `/api/v1/workspace` | Delete it with everything in it | 204 |
| POST | `/api/v1/workspace/claim` | Take over runs that were started without a workspace | 200 |
| GET | `/api/v1/research` | Its runs | 200 |
| PATCH | `/api/v1/research/{id}` | Pin a run or move it to a project | 200 |
| GET, POST | `/api/v1/projects` | List or create projects | 200, 201 |
| PATCH, DELETE | `/api/v1/projects/{id}` | Change, archive or delete a project | 200, 204 |
| GET, PUT | `/api/v1/team` | The saved team settings | 200 |
| GET | `/api/v1/sources` | The pages that its runs read | 200 |
| GET | `/api/v1/analytics` | Its runs in figures | 200 |

## Start a run

```bash
curl -s -X POST $API/research \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: vector-db-2027-01' \
  -d '{"topic": "How to choose a vector database for RAG", "depth": "quick"}'
```

| Field | Type | Meaning |
| --- | --- | --- |
| `topic` | string, required | 3 to `MAX_TOPIC_CHARS` (300) characters |
| `instructions` | string | Up to `MAX_INSTRUCTIONS_CHARS` (1,000) characters, for example the audience |
| `depth` | `quick`, `standard`, `deep` | How much is searched and read; default `standard` |
| `report_style` | `technical_report`, `executive_brief`, `tutorial` | Form of the report; default `technical_report` |
| `model` | string | An id from `models` in `/meta`; default is the model of the server |
| `plan` | object | Questions to use instead of asking the Planner, see [Plan and team](#plan-and-team) |
| `team` | object | What is different from the standard team, see [Plan and team](#plan-and-team) |
| `project_id` | string | A project of the workspace whose key comes with the request |
| `continues` | string | A finished run of the workspace to continue, see [Ask further questions](#ask-further-questions) |

`depth_limits` in `/meta` gives the limits of each depth:

| Depth | Questions | Pages at most | Papers at most |
| --- | --- | --- | --- |
| `quick` | 2 | 4 | 2 |
| `standard` | 4 | 10 | 4 |
| `deep` | 6 | 16 | 6 |

Papers come on top of the pages, if the [plan](#plan-and-team) asks for them. Their number in `/meta` is 0 if the server
has no key for OpenAlex.

The answer is `202` with the run and its `owner_token`. **The token is returned only once.** Keep it to cancel, resume
or delete the run; with a workspace key you do not need it. The `Location` header has the address of the run.

The answer is `200` when no new run is needed:

- The same `Idempotency-Key` (8 to 100 characters of `A-Za-z0-9._:-`) was sent within 24 hours, or an identical run of
  the same caller is still active. You get that run.
- An identical request succeeded within `RESULT_CACHE_TTL_HOURS` (24), no matter who made it. `cached` is then `true`.
  With a workspace key you get a copy of your own. Without one you get the existing run, which you can read but not
  delete.

Neither of them uses quota.

### The run object

```json
{
  "id": "1f110bf132d11602591a555a38dd8cfa",
  "status": "running",
  "topic": "How to choose a vector database for RAG",
  "options": {
    "depth": "quick", "report_style": "technical_report", "model": "openai/gpt-oss-120b",
    "instructions": null, "plan": null, "team": null
  },
  "stages": [
    {
      "stage": "planning", "agent": "Planner", "status": "completed",
      "started_at": "2027-01-02T10:00:01Z", "finished_at": "2027-01-02T10:00:03Z",
      "attempts": 1, "searches": 0, "pages": 0, "llm_calls": 1, "tokens": 700,
      "seconds_before": 0
    }
  ],
  "created_at": "2027-01-02T10:00:00Z",
  "started_at": "2027-01-02T10:00:01Z",
  "finished_at": null,
  "queue_position": null,
  "error": null,
  "cached": false,
  "result_available": false,
  "resumable": false,
  "continues": null
}
```

- `status` goes from `queued` to `running` and ends as `succeeded`, `failed` or `cancelled`.
- `stages` lists the agents in their order. The example shows only the first of the five: `planning`, `research`,
  `coding`, `writing`, `checking`. Runs made before version 3 have `research`, `coding` and `synthesis`, so take names
  and order from the response.
- The status of a stage is `pending`, `running`, `completed`, `skipped`, `failed` or `cancelled`. The Coder is `skipped`
  when the plan asks for no code example.
- `seconds_before` is the time that an agent worked before the run was last resumed. The time from `started_at` to
  `finished_at` comes on top.
- `continues` names the run that this one [continues](#ask-further-questions), with `id`, `topic` and `finished_on`.
- `queue_position` starts at 1 and is `null` unless the run is queued.
- `GET /research/{id}` adds `result` (`null` until the run has succeeded) and `own`, which says where the run is kept if
  the key of its workspace was sent.

## Follow a run

```bash
curl -N $API/research/$ID/events
```

```text
retry: 3000

id: 5
data: {"id":5,"type":"search","stage":"research","message":"Searched: vector database benchmarks","data":{...},"timestamp":"..."}

event: end
data: {"status": "succeeded"}
```

Each message is one event as JSON. The stream starts with the events so far, sends new ones as they happen and a comment
about every 15 seconds if there are none, and closes with the named event `end`. After a lost connection it continues
behind the id in `Last-Event-ID`, which browsers send by themselves, or in `?after=`.

| Type | Meaning |
| --- | --- |
| `queued`, `run_started` | The run was accepted, or its work began |
| `stage_started`, `stage_completed`, `stage_skipped`, `stage_failed` | An agent began, finished, was not needed or failed |
| `llm_call`, `search`, `page_read` | One model request, one search (also one for papers) or one page; `data` says whether it worked |
| `findings_reused` | A question starts with findings of earlier runs; `from_memory` in `data` is `false` if the run continues another |
| `findings` | The Researcher finished one question |
| `quota_wait`, `retry` | The engine waits for the provider's limit, or repeats a request |
| `provider_fallback` | Another model takes over for the rest of the run |
| `resumed` | The run goes on after it had stopped |
| `run_completed`, `run_failed`, `run_cancelled` | The end. A run that exceeds its time limit ends with `run_failed`. |

`GET /research/{id}/log` returns the same events as a list, up to 1,000 at once. Pass the last id as `after` for more.
For simple clients, `GET /research/{id}/status` every few seconds is enough.

## Read the result

`GET /research/{id}/result` answers `409` (`not_ready`) until the run has succeeded.

| Field | Content |
| --- | --- |
| `job_id`, `topic` | The run and its topic |
| `report_markdown` | The checked report with its references. Citations open the page at the quoted words. |
| `evidence` | What each statement rests on, see below; `null` for runs made before version 3 |
| `document_markdown` | The Markdown download: report, pages that were read, methodology |
| `methodology_markdown` | How the report was made: questions, pages, checks, models and limits |
| `research_notes` | The findings with their quotes as Markdown |
| `code_examples` | The code example; empty if there is none |
| `sources` | Pages that were cited or read: `title`, `url`, `snippet`, `published`, `provider`, `query` |
| `citation_check` | `matched` and `unmatched`: links of the report that a search did or did not return |
| `search_queries`, `model`, `provider`, `duration_seconds`, `token_usage`, `truncated`, `created_at` | Facts about the run; `truncated` means that the report was cut at `MAX_REPORT_CHARS`, and `duration_seconds` leaves out the time in which a stopped run stood still |

### Evidence

`evidence` leads from a statement to the words on a page:

```json
{
  "questions": [
    {"text": "Which index types exist?", "query": "vector index types", "asked_by": "", "gap": "", "asked_on": null}
  ],
  "sources": [
    {
      "number": 1, "url": "https://example.org/indexes", "title": "Index types",
      "kind": "documentation", "published": null, "problem": "",
      "accessed": "2027-01-02", "reused": false, "abstract": false, "paper": null
    }
  ],
  "findings": [
    {
      "id": 4, "question": 0, "statement": "An HNSW index needs more memory than IVFFlat.", "found_on": null,
      "quotes": [
        {
          "url": "https://example.org/indexes", "text": "HNSW uses more memory than IVFFlat.",
          "link": "https://example.org/indexes#:~:text=HNSW%20uses%20more%20memory",
          "before": "There are two index types.", "after": ""
        }
      ]
    }
  ],
  "statements": [
    {
      "text": "HNSW needs more memory than IVFFlat.", "section": "Key findings", "outcome": "corrected",
      "findings": [4], "before": "HNSW needs twice the memory of IVFFlat.",
      "problem": "The source gives no factor.",
      "origins": ["example.org"], "labels": ["single_source"]
    }
  ]
}
```

**Statements**

- `outcome` is `supported`, `corrected`, `unchecked` (in the report and marked there) or `removed` (not in the report).
  It is the verdict of a language model and can be wrong.
- `origins` says who stands behind a statement: the sites of the pages that it cites. In an archive such as arXiv or
  PubMed each paper counts for itself.
- `labels` is filled for statements in the first section and under headings such as "Key findings". `single_source`
  means that everything a statement cites has one origin, `forum_or_blog` that it cites only forums and blogs. Code
  counts this from the cited pages. It does not say whether another page confirms the statement.

**Questions and findings**

- `quotes[].text` is copied from the page by code. `link` makes browsers that support text fragments scroll to it.
  `before` and `after` are the sentences next to it, if there are any.
- `findings[].question` is a position in `questions`, or `null` if the check found the evidence.
- `questions[].gap` says what the pages did not answer.
- `asked_on` and `found_on` give the day of the earlier run that a question or a finding comes from, and are `null` for
  this run.

**Sources**

- `number` is the number in the report, or `null` if the page is not cited. `problem` says why a page could not be read.
- `kind` is judged by the address: `paper`, `government`, `documentation`, `code`, `reference`, `news`, `blog`, `forum`
  or `web`. What OpenAlex lists is always a `paper`. `kind` is `null` for a page that was not read.
- `accessed` is the day on which the page was read. `reused` is `true` if an earlier run read it and this one did not.
- `abstract` is `true` if only the abstract of a paper was read.
- `paper` has what PubMed or OpenAlex states about a paper, and is `null` for other pages: `title`, `doi`, `authors`,
  `groups`, `year`, `journal`, `volume`, `issue` and `pages`. A field is empty if they state nothing, and `authors` ends
  with `others` if there are more.

Results that an earlier version stored have `null`, `false`, or empty text and lists in the fields that it did not know.

### Sources as BibTeX

`GET /research/{id}/download?format=bib` returns the cited pages in the order of their numbers. A paper with a known
journal and year is an `@article`, every other page a `@misc`. What nobody stated is left out. `urldate` is the day on
which the page was read. The key of an entry, such as `postgresql-1a2b3c4d`, depends on the address alone, so it is the
same in every export.

## Plan and team

`POST /plan` takes `topic`, `instructions`, `depth` and `team`, asks the Planner and returns its plan. Change it as you
like and send it as `plan` with the run, which then does not ask the Planner again:

```json
{
  "questions": [
    {
      "text": "Which attacks does a SameSite cookie not stop?",
      "query": "SameSite cookie limitations CSRF",
      "asked_by": "Skeptic"
    }
  ],
  "code": false,
  "papers": false
}
```

A plan has one question up to the limit of the depth. A question has 3 to 300 characters, a query 2 to 200. `asked_by`
names one of your own Researchers or stays empty. `code` says whether the report gets a code example. `papers` says
whether papers are searched for too, one search for each question; it has no effect on a server without a key for
OpenAlex.

`team` says what the run does differently. Every field is optional:

```json
{
  "planner_note": "Ask about costs too.",
  "researcher_note": "",
  "writer_note": "Write for nurses.",
  "researchers": [{"name": "Skeptic", "focus": "risks and how they are prevented"}],
  "code": "auto",
  "only_sites": ["who.int"],
  "blocked_sites": ["example.org"],
  "memory": false
}
```

- A note has up to 500 characters.
- Up to three own Researchers (name up to 60 characters, focus 3 to 300) take the first questions of the plan. A run
  costs no more with them than without.
- `code` is `auto` (the Planner decides), `always` or `never`. If the request has a `plan`, its `code` decides.
- `only_sites` takes up to 10 sites, `blocked_sites` up to 20. A site includes its subdomains. Both also apply to
  findings of earlier runs.
- `memory` offers each question up to three confirmed findings of earlier runs of the workspace. The run makes the same
  searches as without it. It needs the workspace key. `POST /plan` ignores it.
- Nothing can be set for the Fact-checker, so that its verdict means the same in every report.

The methodology of the report names what was changed. `GET` and `PUT /team` keep the settings in a workspace as a
default for a form; the server never applies them by itself.

## Ask further questions

A finished run can be continued. That starts a new run, which keeps the findings of the earlier one, researches only the
new questions, and writes and checks one report from both. The earlier run does not change.

```bash
curl -s -X POST $API/research \
  -H "X-Workspace-Key: $KEY" \
  -H 'Content-Type: application/json' \
  -d '{
    "topic": "pgvector index settings",
    "depth": "quick",
    "continues": "1f110bf132d11602591a555a38dd8cfa",
    "plan": {"questions": [{"text": "How good is the recall of HNSW with filters?", "query": "hnsw recall filters"}]}
  }'
```

- Both runs belong to the workspace of the key. `topic` is the title of the new report.
- `plan` holds the further questions, as many as the depth allows.
- It is a run like any other for the quota.
- If the pages do not answer the new questions, the run fails with `no_sources`.
- If the earlier run is deleted, the new one keeps what it took over. `continues.id` is then `null`. It is also `null`
  for everybody without the workspace key, because an id opens the report.

## Cancel, resume and delete

```bash
curl -s -X POST $API/research/$ID/cancel -H "X-Owner-Token: $TOKEN"
```

- **Cancel** takes effect at the next step of the engine, so the run can stay `running` for a moment.
- **Resume** works while `resumable` is `true`, at most three times for one run. Model requests, searches and pages that
  the run already had are kept for three days and are not repeated. It uses no quota for runs.
- **Delete** removes the run at once. It still counts for the quota of its day. What a later run took over from it stays
  in the report of that run.

## Workspaces

A workspace keeps runs, projects and team settings together. Its key is 32 random bytes as base64url without padding, 43
characters long. The client makes it and sends it as `X-Workspace-Key`:

```bash
KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
curl -s $API/research -H "X-Workspace-Key: $KEY"
```

- The server stores only a hash. **A lost key cannot be replaced**, and whoever has the key has full access.
- The workspace comes into being when something is first saved under its key.
- Its runs stay for `WORKSPACE_RETENTION_DAYS` (90); other runs are deleted after `JOB_RETENTION_DAYS` (7). A pinned run
  does not expire.
- A workspace that is not opened for `WORKSPACE_IDLE_DAYS` (180) is deleted with everything in it.

### Runs

`GET /research` takes these parameters:

| Parameter | Meaning |
| --- | --- |
| `q` | Text in the topic |
| `status` | One status; repeat it for several |
| `project` | The id of a project, or `none` for runs without one |
| `pinned` | `true` or `false` |
| `limit` | 1 to 100, default 25 |
| `after` | The value of `next` from the page before |

The answer has `runs`, `total` and `next`. A run in this list has the fields of the run object and `project_id`,
`pinned`, `expires_at` and `stats` (duration, tokens, statements by outcome, pages).

`PATCH /research/{id}` takes `pinned` and `project_id`; `null` takes the run out of its project. `POST /workspace/claim`
takes `{"runs": [{"id": "...", "owner_token": "..."}]}` with up to 50 runs and returns the ids of those that are in the
workspace afterwards.

### Projects

A project has a `name` (up to 120 characters), an `objective` for people (up to 1,000) and the defaults `instructions`,
`depth`, `report_style` and `model` for a form. The server does not apply the defaults by itself. `PATCH` changes what
is sent and archives with `{"archived": true}`. `DELETE` keeps the runs without a project; `?with_runs=true` deletes
them too.

### Sources and analytics

`GET /sources` lists each page once, with all runs that read it. Parameters are `q` (title or address), `kind`,
`project`, `cited` (only cited pages), `order` (`recent`, or `used` for most statements first), `limit` (1 to 100,
default 50) and `offset`. `kinds` in the answer counts the pages of each kind without the `kind` filter.

`GET /analytics?days=30` takes 1 to 366 days and returns runs by status and day, errors, durations, tokens, statements
by outcome, pages, and the work of each agent and model. A run that was answered with a recent report is counted only
under `reused`. The durations describe runs without an interruption, so resumed runs are left out.
`cost` is `null` unless the operator entered a price in `MODEL_PRICES` for every model that was used.

## Limits

`/meta` names the limits of a server and `/usage` what is used. The defaults:

| Limit | Variable | Default |
| --- | --- | --- |
| Runs per address and hour | `JOBS_PER_IP_PER_HOUR` | 5 |
| Runs per address and day | `JOBS_PER_IP_PER_DAY` | 10 |
| Runs of all visitors per day | `GLOBAL_JOBS_PER_DAY` | 100 |
| Plans per address and hour | `PLANS_PER_IP_PER_HOUR` | 10 |
| Plans of all visitors per day | `PLANS_PER_DAY` | 30 |
| API requests per address and minute, without health checks | `API_REQUESTS_PER_IP_PER_MINUTE` | 300 |
| Open event streams per address | `MAX_EVENT_STREAMS_PER_IP` | 4 |
| Open event streams of all visitors | `MAX_EVENT_STREAMS` | 200 |
| New workspaces per address and day | `WORKSPACES_PER_IP` | 20 |
| Size of a request body in bytes | `MAX_REQUEST_BYTES` | 16384 |

An hour and a day are the last 60 minutes and the last 24 hours. All IPv6 addresses of one /64 network count as one
address.

## Errors

All errors have the same form:

```json
{
  "error": {
    "code": "daily_limit",
    "message": "You have reached the daily limit of 10 research runs. ...",
    "request_id": "9f2c41d07a3be865",
    "retry_after_seconds": 86400
  }
}
```

Decide by `code`; `message` is for people and can change. `retry_after_seconds` is `null` if waiting does not help, and
otherwise also in the `Retry-After` header.

| HTTP | Code | Meaning |
| --- | --- | --- |
| 400 | `invalid_request` | The address contains a null character |
| 401 | `workspace_required`, `invalid_workspace_key` | The workspace key is missing, or is not a key |
| 403 | `forbidden` | Neither the owner token nor the workspace key belongs to this run |
| 404 | `not_found` | The run or the project does not exist or has expired |
| 405 | `method_not_allowed` | The path exists, but not for this method |
| 409 | `not_ready` | The run has no result (yet), so it cannot be read or continued |
| 409 | `no_evidence` | The run to continue was made before version 3, which did not store its findings |
| 409 | `already_finished`, `not_resumable` | The run cannot be cancelled, or cannot be resumed |
| 409 | `too_many_projects`, `too_many_pinned` | The workspace is full |
| 413 | `payload_too_large` | The body is larger than `MAX_REQUEST_BYTES` |
| 422 | `invalid_request` | A field is missing, unknown or malformed |
| 422 | `invalid_topic`, `topic_too_long`, `instructions_too_long`, `invalid_name` | A text is too short or too long |
| 422 | `invalid_model`, `invalid_idempotency_key` | The model is not offered, or the key has a wrong form |
| 422 | `plan_required` | `continues` was sent without a `plan` |
| 422 | `too_many_questions`, `unknown_researcher` | The plan does not fit the depth or the team |
| 429 | `too_many_requests`, `too_many_streams`, `too_many_workspaces` | A limit of the API |
| 429 | `hourly_limit`, `daily_limit`, `global_daily_limit` | A limit of runs |
| 429 | `hourly_plan_limit`, `global_plan_limit` | A limit of plans; a run can still start |
| 500 | `internal_error` | An unexpected error; the server log has the details under the request id |
| 503 | `server_busy` | The queue is full |
| 503 | `not_configured` | The server has no valid keys |
| 503 | `plan_failed`, `rate_limited` | The Planner gave no answer in time |

A run that fails has an `error` with a `code` of its own:

| Code | Meaning |
| --- | --- |
| `no_sources` | The search failed or found nothing, no page could be read, the pages did not answer the questions, or no statement passed the check. There is no report. |
| `rate_limited` | The quota of the model provider is used up |
| `provider_unavailable` | The model provider does not answer or refused the request |
| `timeout` | The run exceeded `JOB_TIMEOUT_SECONDS` (600) |
| `cancelled` | Somebody cancelled it |
| `interrupted` | The server stopped, and the run could not resume by itself |
| `configuration`, `invalid_request` | The engine refused its configuration or the request |
| `workflow_error`, `internal_error` | An unexpected answer or error |

## Health

`GET /api/health` answers as long as the process runs. `GET /api/health/ready` returns a `status`, a list of `checks`
and a list of `services`.

| Status | HTTP | Meaning |
| --- | --- | --- |
| `ready` | 200 | Everything works |
| `degraded` | 200 | The model provider or the search is not usable, or a service is failing |
| `unavailable` | 503 | The database, the configuration or the job runner fails |

`services` says how the last requests of real runs went, at most 20 for each model and each search provider since the
start of the server. Nothing is asked for it, because a test request would use quota:

```json
{
  "kind": "search", "name": "serper", "requests": 20, "failed": 3,
  "last_outcome": "WorkflowError", "seconds_ago": 41, "failing": true
}
```

`failing` is `true` if the last three requests failed and the last one is less than 15 minutes old.

`persistence` in `/meta` and in the database check is `ephemeral` for a database in memory and for SQLite with
`EPHEMERAL_DISK=true`, otherwise `persistent`.
