# Architecture

The components of the Multi-Agent Research Team, what happens during a run, and
where to extend it. [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) gives the reasons
behind the design.

## System context

```mermaid
flowchart LR
    visitor([Visitor's browser]) -->|HTTPS| app
    operator([Operator / script]) -->|CLI| cli[CLI]
    subgraph app[Docker container]
        web[React website]
        api[FastAPI /api]
        runner[Job runner]
    end
    api --> runner
    cli --> engine
    runner --> engine[Research engine]
    engine -->|chat completions| llm[(Groq · Gemini · OpenRouter · Ollama)]
    engine -->|web search| search[(Serper · Tavily)]
    engine -->|guarded reader| pages[(Public web pages)]
    runner --> db[(SQLite or Postgres)]
```

The **research engine** is a reusable Python library. The **CLI** and the **web
app** are two thin interfaces over the same entry point,
`run_research_workflow(topic, config, options, on_progress=..., control=...)`,
which returns a structured `ResearchResult`.

## Component view

```mermaid
flowchart TD
    subgraph Interfaces
        cli[cli.py]
        subgraph web[web/]
            app[app.py · routes.py · *_routes.py · middleware.py]
            jobs[jobs.py · repository.py · workspaces.py · insights.py]
            dbm[db.py · models.py · migrations/]
        end
    end
    subgraph Engine
        workflow[workflow.py<br/><i>entry point · result</i>]
        pipeline[pipeline.py<br/><i>order of steps · limits · fallback</i>]
        roles[roles.py<br/><i>prompts · answer formats</i>]
        retrieval[retrieval.py<br/><i>search · rank · read · passages</i>]
        verification[verification.py<br/><i>check · correct · remove</i>]
        evidence[evidence.py · draft.py<br/><i>findings · statements</i>]
        assembly[assembly.py · report.py<br/><i>links · methodology</i>]
        llm[llm.py · providers.py<br/><i>chat client · quota · retries</i>]
        sources[search.py · pages.py<br/><i>Serper/Tavily · page reader</i>]
        claims[claims.py<br/><i>second look, CLI only</i>]
    end
    subgraph Platform
        config[config.py]
        progress[progress.py<br/><i>events · RunControl</i>]
        exceptions[exceptions.py]
        logging[logging_config.py]
    end
    cli --> workflow
    cli --> claims
    claims --> llm & sources
    app --> jobs --> workflow
    jobs --> dbm
    workflow --> pipeline & assembly
    pipeline --> roles & retrieval & verification
    roles --> llm & evidence
    verification --> evidence & retrieval
    retrieval --> sources
    llm --> config & progress
```

Dependency direction is strict: interfaces → engine → platform. The engine
never imports the web layer.

| Module | Responsibility |
| --- | --- |
| `workflow.py` | `run_research_workflow()`: runs the pipeline and turns what it found into a `ResearchResult`. Called by the CLI, the web app and the evaluation. |
| `pipeline.py` | The order of the steps, the limits of each depth, the two model tiers, and the switch to another model when one is not available. |
| `roles.py` | One function per agent: its prompt, the JSON it must answer with, and the checks on that answer. |
| `retrieval.py` | Parallel searches, merged rankings, source types, reading in parallel, copies of the same text, and the passages that fit a question (BM25). |
| `pages.py` | Reads one public web page with SSRF guards, a size limit and a time limit, and returns its visible text. |
| `evidence.py` | Numbered sentences for a model, and the findings made from the numbers it returns. The words of a quote always come from the page. |
| `draft.py` | The report as a list of statements with the findings they cite; takes out statements without one. |
| `verification.py` | Checks the statements in batches, offers other passages for the ones that fail, and checks the corrections. |
| `assembly.py`, `report.py` | Links that open a page at the quoted words, the numbered references, the methodology and the evidence for the API. |
| `llm.py` | One client for OpenAI-compatible chat APIs: strict JSON answers, usage, and a meter that reads quota headers and waits before a limit is hit. |
| `providers.py` | The known providers and their models; `CallGuard` retries one request with backoff and jitter, honours `Retry-After` and checks cancellation. |
| `search.py` | Serper and Tavily behind one interface, with fallback and cleaned addresses. |
| `claims.py` | A second look at a finished report: reads the cited pages again and asks a model for a verdict with a quote. Used by `--check-claims` and by the evaluation. |
| `team.py` | What a visitor can change about the team, and what not. |
| `journal.py` | What a run has asked and got, so that it can go on after a stop without repeating it. |
| `progress.py` | The team (`AGENTS`), `ProgressEvent` types and `RunControl` (cancellation and deadline). |
| `web/jobs.py` | Persist-then-execute job runner, bounded thread pool, restart recovery, cancellation, janitor. |
| `web/routes.py` | Runs: submit, follow, continue, download; validation, quotas, caching, idempotency. |
| `web/team_routes.py` | The plan before a run and the saved team settings. |
| `web/workspace_routes.py`, `web/workspaces.py` | Workspaces, projects and the lists of runs: the endpoints and their queries. |
| `web/insight_routes.py`, `web/insights.py` | The sources and the figures of a workspace: the endpoints and their queries. |
| `web/state.py` | Who is asking (`X-Workspace-Key`), and what all route modules share. |
| `web/middleware.py` | Request IDs, security headers/CSP, body limit, per-IP rate limit (pure ASGI). |

## Runtime flow of one research job

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as Database
    participant W as Worker thread
    participant E as Engine
    participant P as Models, search, pages

    B->>A: POST /api/v1/research
    A->>D: validate, quotas, dedup/cache, insert job (queued)
    A-->>B: 202 {id, owner_token}
    B->>A: GET /research/{id}/events (SSE)
    A->>W: submit(id)
    W->>D: queued → running
    W->>E: run_research_workflow(...)
    E->>P: Planner: questions and searches
    loop each question
        E->>P: search, then read the best pages
        E->>P: Researcher: numbers of the sentences that answer it
    end
    opt the plan asks for code
        E->>P: Coder: example from the findings
    end
    E->>P: Writer: report from the findings
    E->>P: Fact-checker: verdict for each statement
    opt some do not hold
        E->>P: correct once, check again, or remove
    end
    Note over E,D: every step, search, page, request and wait is stored as an event
    E-->>W: ResearchResult
    W->>D: save result, running → succeeded
    A-->>B: events streamed as they are stored, then "end"
    B->>A: GET /research/{id} (report, evidence, sources)
```

**Failure handling.** A transient error repeats one request. If a model stays rate-limited or
unavailable, the same request goes to the next one; finished work is never repeated. A run that stopped, because the server restarted or an error
ended it, goes on where it was: model answers, searches and pages are in its journal until it
succeeds. An answer
that cannot be used does not end a run either: without a plan the topic itself is searched, and
statements without a verdict stay and are marked as not checked. A run without a readable page or
without a finding ends with `no_sources`. Cancellation and the time budget are checked before
every request.

**Two model tiers.** `openai/gpt-oss-120b` selects the evidence, writes and corrects, and
`openai/gpt-oss-20b` plans and checks. On Groq each has its own free quota, so a run draws on
both. With another model or provider, one model does everything.

## From a page to a citation

```mermaid
flowchart LR
    page[Page] -->|visible text| sent[Numbered sentences]
    sent -->|"[12] WAL does not work over…"| model[Researcher]
    model -->|"sentences: [12]"| card[Finding with the copied sentence]
    card -->|"[E4]"| writer[Writer]
    writer -->|"statement [E4]"| check[Fact-checker]
    check -->|holds| link["link to page#:~:text=…"]
    check -->|does not| fix[correct once or remove]
```

A model only ever returns numbers: of sentences, of findings, of statements. Code looks them up,
rejects unknown ones, copies the words and builds the link. A link, an image or HTML that a model
writes anyway becomes plain text. So every quote in a report is on the page it names, and every link
leads to a page that the search returned. What can still be wrong is the wording around it,
and that is what the Fact-checker looks at.

## Key data structures

```mermaid
classDiagram
    class ResearchJob {
        id (128-bit random)
        status: queued|running|succeeded|failed|cancelled
        topic, instructions, depth, report_style, model
        stages: per-agent status, timestamps, counters
        plan, team: what the visitor set
        stats: figures of a finished run
        cache_key, owner_token_hash, client_hash
        error_code, error_message, expires_at, pinned
    }
    class Workspace {
        id, key_hash, team, last_seen_at
    }
    class Project {
        id, name, objective, defaults for its runs
    }
    class RunSource {
        job_id, url, title, kind, number, statements, problem
    }
    class JournalEntry {
        job_id, key, value (compressed)
    }
    class JobEvent {
        id, job_id, type, stage, message, data, created_at
    }
    class ResearchResultRow {
        job_id, payload (ResultOut)
    }
    ResearchJob "1" --> "*" JobEvent
    ResearchJob "1" --> "0..1" ResearchResultRow
    ResearchJob "1" --> "*" RunSource
    ResearchJob "1" --> "*" JournalEntry
    Workspace "1" --> "*" Project
    Workspace "1" --> "*" ResearchJob
    Project "1" --> "*" ResearchJob
```

`AppConfig` (engine) and `WebSettings` (server) are frozen, validated
dataclasses built from environment variables.

## Cross-cutting concerns

* **Resilience** — retries and fallback for each request, bounded queues, timeouts,
  restart recovery, graceful shutdown (running jobs are stopped and continued by the next
  instance).
* **Security & abuse protection** — see [SECURITY.md](../SECURITY.md).
* **Observability** — logs under the `research_team` logger
  namespace (stderr), request ids, readiness checks that probe the LLM provider
  cheaply (model list) and confirm the configured model is still served.
* **Performance** — searches and pages are fetched four at a time; runs happen in worker
  threads, never on the event loop; the SSE endpoint is async and polls the database once per
  second; finished jobs expire.
* **Privacy** — salted IP hashes only, no accounts; the app sends no telemetry.
* **Report quality** — measured outside the app, in `evals/`; see
  [EVALUATION.md](EVALUATION.md).

## Extensibility

* **Another LLM provider** — add it to `providers.provider_spec` and its address to
  `llm.py`. It needs an OpenAI-compatible chat API with JSON answers.
* **Another search provider** — implement `SearchProvider.search()` in `search.py`,
  build it in `build_search_provider`, and add its key and name to `config.py`.
* **Another agent** — add it to `AGENTS` in `progress.py`, its request to `roles.py` and its
  step to `ResearchRun.run`. The run page takes the team from the API; the public pages
  describe it in `frontend/src/lib/team.ts`, and a browser test compares the two.
* **Scale out** — move `JobManager._execute` into a separate worker process that
  polls `queued` jobs (the database already holds all state), then run several
  API instances behind a load balancer (move the in-memory API rate limiter to a
  shared store at that point).

## Known constraints

* **Free-tier quotas** bound throughput (Groq: 8K tokens/minute per model);
  see [FREE_TIER_INFRASTRUCTURE.md](FREE_TIER_INFRASTRUCTURE.md).
* **Single instance.** The API rate limiter and concurrency caps are in-memory;
  job quotas are in the database.
* **One request at a time.** Searches and pages are fetched in parallel, model requests are
  not: the free quota of 8,000 tokens a minute is used up by one request after the other.
