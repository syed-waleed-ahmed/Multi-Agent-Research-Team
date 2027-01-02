# Architecture

How the code is organised and what happens during a run, for developers who want to change it.
[DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) explains why it is built this way; the numbers in brackets, such as D3, refer
to it.

Contents: [Overview](#overview) · [A run](#a-run) · [From a page to a citation](#from-a-page-to-a-citation) · [Building
on earlier runs](#building-on-earlier-runs) · [Engine](#engine) · [Web application](#web-application) · [Data](#data) ·
[Frontend](#frontend) · [Limits of the design](#limits-of-the-design) · [Extending it](#extending-it)

## Overview

```mermaid
flowchart LR
    visitor([Browser]) -->|HTTPS| api
    user([Terminal]) --> cli[Command line]
    subgraph container[One container]
        site[Website, static files]
        api[FastAPI] --> jobs[Job runner]
        jobs --> engine[Research engine]
    end
    cli --> engine
    jobs <--> db[(SQLite or Postgres)]
    engine -->|chat requests| llm[(Model provider)]
    engine -->|queries| search[(Serper, Tavily, OpenAlex)]
    engine -->|guarded reader| pages[(Public web pages)]
    engine -->|article numbers| ncbi[(PubMed)]
```

The repository has three parts:

- The **engine** is a Python library. Its entry point is `run_research_workflow(topic, config, options)` in
  `workflow.py`, which returns a `ResearchResult`.
- Three thin layers call it: the **command line** (`cli.py`), the **web application** (`web/`) and the **evaluation**
  (`evals/`, outside the package).
- The **frontend** (`frontend/`) is a React application. The web application serves its built files and the API from one
  address (D1).

Imports go in one direction: `web` to `workflow` to `pipeline` to `roles`, `retrieval` and `verification` to `llm`,
`search` and `pages` to `config`, `progress` and `exceptions`. The engine never imports the web layer.

## A run

The order of the steps is fixed in `pipeline.py` (D3). Models decide what to ask, what to select and how to word it.
Code decides what happens next.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant J as Job runner
    participant E as Engine
    participant M as Models
    participant W as Search and pages

    B->>A: POST /research
    A-->>B: 202, id and owner token
    B->>A: GET /research/{id}/events
    A->>J: queued run
    J->>E: run_research_workflow
    E->>M: Planner: questions and search queries
    E->>W: search all questions, read the best pages
    opt the plan asks for papers
        E->>W: search for papers and read them
    end
    loop each question
        E->>M: Researcher: numbers of the sentences that answer it
    end
    opt questions stay open
        E->>W: one or two more searches
        E->>M: Researcher again
    end
    opt the plan asks for code
        E->>M: Coder: example from the findings
    end
    E->>M: Writer: report from the findings
    E->>M: Fact-checker: verdict for each statement
    opt some do not hold
        E->>M: correct once, then check again
    end
    E-->>J: report and evidence
    J-->>B: every step as an event, then the end
```

| Limit | `quick` | `standard` | `deep` |
| --- | --- | --- | --- |
| Questions | 2 | 4 | 6 |
| Pages | 4 | 8 | 12 |
| Questions with a second search | 0 | 1 | 2 |
| Searches at most | 2 | 5 | 8 |
| Pages at most, with second searches | 4 | 10 | 16 |
| Searches for papers, if the plan asks for them | 2 | 4 | 6 |
| Papers at most, on top of the pages | 2 | 4 | 6 |

Papers are searched for only if the plan asks for them and the operator has a key for OpenAlex (D23). An article on
PubMed or PubMed Central is always read as its abstract, through the interface of NCBI, also when a web search found it.
A paper that PubMed or OpenAlex marks as retracted is not used. For each question the Researcher sees up to 8,000
characters and returns up to 8 findings. The Fact-checker looks at up to 80 statements, and up to 18 are corrected.

### What happens when something fails

| Problem | What the engine does |
| --- | --- |
| A model request fails for a moment | It repeats this request with growing pauses and respects `Retry-After` (D4). |
| A model has no quota left or does not answer | The next model of the list takes over for the rest of the run. |
| The Planner gives no usable plan | The topic itself is the only question. |
| A search fails or finds nothing | The next search provider is asked. |
| A search for papers fails | The run goes on with the web pages. |
| The Fact-checker gives no verdict | The writing model is asked; if that fails too, the statement is marked `(not checked)`. |
| No page can be read, no finding is made, or no statement passes the check | The run ends with `no_sources`, without a report (D15). |
| The server stops during a run | The next start resumes it from its journal, up to three times (D19). |

Cancellation and the time limit are checked before every request.

### Two models

On Groq, `openai/gpt-oss-120b` selects the evidence, writes and corrects, and `openai/gpt-oss-20b` plans and checks.
Each has its own free quota. With any other model or provider, one model does everything.

## From a page to a citation

```mermaid
flowchart LR
    page[Page] -->|visible text| sentences[Numbered sentences]
    sentences --> researcher[Researcher]
    researcher -->|"sentence numbers"| finding["Finding E4 with the copied quote"]
    finding --> writer[Writer]
    writer -->|"statement with [E4]"| checker[Fact-checker]
    checker -->|holds| link[Link to the quoted words]
    checker -->|does not hold| fix[Correct once or remove]
```

A model returns numbers: of sentences, of findings, of statements. Code looks them up, ignores unknown ones, copies the
words and builds the link (D10). Three things follow:

- Every quote in a report stands on the page that it names.
- Every link leads to a page that the search returned and the engine read. A link, an image or HTML that a model writes
  becomes plain text.
- What can still be wrong is the wording around a quote. That is what the Fact-checker looks at. It gets each statement
  with its own quotes and the sentence before and after each of them, in batches of eight, and nothing else of the
  report (D17).

If a figure in a finding is not in its quotes, the words of the page replace the finding. A corrected statement with
such a figure is removed, because the words of the page would stand in the report. In a citation, the address ends with
a text fragment (`#:~:text=`), which makes the browser scroll to the quote.

## Building on earlier runs

Two functions let a run start with findings of earlier ones. Both are code only; no model decides what is taken over.

**Continuing a finished run** (D24). The API copies the evidence of the finished run into the new one. The questions of
the new plan come after the old questions, findings keep their numbers, and only the new questions are searched and
read. The Writer then writes one report from old and new findings, and the Fact-checker checks every statement of it.

**The memory of a workspace** (D25). Each question is offered up to three findings of the 50 newest finished runs. A
finding has to be behind a confirmed statement and behind none that was removed or left unchecked, its page must have
been read within `MEMORY_DAYS`, and it has to contain at least half of the main words of the search. The Researcher is
not told about it.

`earlier.py` then puts old and new findings together:

- If this run read the page of an old finding again, the finding stays only if its words are still there.
- New findings come first. The Writer gets at most 22,000 characters of findings when old ones are among them; old ones
  that do not fit are left out.
- An old finding shows the Writer the day on which its page was read, and a finding of today counts more.
- A run with old findings and no new one ends with `no_sources`.

## Engine

| Module in `src/research_team/` | Responsibility |
| --- | --- |
| `workflow.py` | Entry point; turns what a run found into a `ResearchResult` |
| `pipeline.py` | Order of the steps, limits of each depth, model tiers and their fallbacks |
| `roles.py` | One function per agent: its prompt, its answer format and the checks on the answer |
| `retrieval.py` | Parallel searches, merged rankings, kinds of sources, copies of the same text, passages by BM25 (D18) |
| `pages.py` | Reads one public page with guards against internal addresses, and returns its visible text |
| `search.py` | Serper and Tavily behind one interface; clean addresses |
| `scholar.py` | Abstracts from PubMed and the search for papers in OpenAlex (D23) |
| `earlier.py` | Findings of earlier runs: what is kept, offered and left out (D24, D25) |
| `evidence.py` | Numbered sentences for a model, and findings from the numbers it returns |
| `draft.py` | The report as a list of statements with the findings they cite |
| `verification.py` | Check, correction and second check of the statements |
| `assembly.py`, `report.py` | Links, references, methodology and the evidence for the API; counts who stands behind a statement |
| `bibtex.py` | The cited pages as BibTeX |
| `llm.py` | Client for OpenAI-compatible chat APIs; reads the quota headers and waits before a limit is hit (D9) |
| `providers.py` | The known providers and their models; `CallGuard` with retries, backoff and cancellation |
| `team.py` | What a visitor can change about the team (D20) |
| `journal.py` | Answers, searches and pages of a run by the hash of the request (D19) |
| `calls.py` | One log line for each outgoing request, and how the last ones to each provider went |
| `progress.py` | The list of agents, the event types, cancellation and deadline |
| `claims.py` | A second look at a finished report, for `--check-claims` and the evaluation |
| `config.py`, `exceptions.py`, `logging_config.py`, `text.py` | Settings, error types, logging and text functions, among them the removal of links and invisible characters |

Searches and pages are fetched four at a time. Model requests go one after the other, because a free quota is measured
per minute and parallel requests would only meet the limit earlier.

## Web application

| Module in `src/research_team/web/` | Responsibility |
| --- | --- |
| `app.py`, `server.py` | Builds the application; the command `research-team-web` |
| `settings.py` | Settings of the server from the environment |
| `middleware.py` | Request ids, security headers, body size, requests per minute |
| `routes.py` | Start, follow, resume and download runs; health, `/meta` and quotas |
| `live.py` | The events of a run, read once for everybody who follows it (D26) |
| `team_routes.py`, `team_schemas.py` | Plan before a run, saved team settings |
| `workspace_routes.py`, `workspaces.py` | Workspaces, projects and lists of runs |
| `insight_routes.py`, `insights.py` | Sources and figures of a workspace (D21) |
| `state.py` | Who is asking, and what all routes share |
| `jobs.py` | Thread pool, heartbeats, recovery, cancellation and deletion of old runs (D5) |
| `repository.py`, `db.py`, `models.py`, `migrations/` | Queries, connection, tables and their versions (D6) |
| `schemas.py` | Requests and responses of the API |
| `ratelimit.py`, `health.py` | Address of the client and its limits; check of the model provider |

A run is stored before it starts, so a restart cannot lose it. A worker thread carries it out and writes each event into
the database. An event stream looks for new events once per second (D7). All streams of a run share what was read, so
the database is asked at most twice a second for each run, however many people follow it. Because the events come from
the database, a stream can go on after a lost connection or on another instance.

A running job sends a heartbeat every 15 seconds. If it stops for 90 seconds, another instance takes the run over. When
the server shuts down, it starts no new runs, closes open connections, and gives running ones `SHUTDOWN_DRAIN_SECONDS`
to finish.

A workspace is identified by the hash of its key (D11). Every query about a workspace is limited to it.

[API.md](API.md) describes the endpoints, and [SECURITY.md](../SECURITY.md) the protection against abuse and hostile
pages.

## Data

```mermaid
erDiagram
    workspaces ||--o{ projects : has
    workspaces ||--o{ research_jobs : keeps
    projects ||--o{ research_jobs : groups
    research_jobs ||--o{ job_events : records
    research_jobs ||--o| research_results : has
    research_jobs ||--o{ run_sources : read
    research_jobs ||--o{ job_journal : remembers
    workspaces {
        string key_hash
        json team
    }
    research_jobs {
        string id
        string status
        json stages
        json stats
        bool pinned
    }
    research_results {
        json payload
    }
    run_sources {
        string url
        string kind
        int statements
    }
```

- `plan_previews` counts the plans shown before a run, for their quota.
- A run that continues another one has two more columns: `continues` with the id, topic and day of the earlier run, and
  `kept` with a copy of its evidence until the new run has finished.
- `research_results.payload` has the form of `ResultOut` in the API.
- `job_journal` is compressed. It is deleted when the run succeeds, and after three days otherwise.
- Alembic migrations run when the server starts.

Finished runs are deleted after `JOB_RETENTION_DAYS`, or after `WORKSPACE_RETENTION_DAYS` in a workspace. Pinned runs
stay. A deleted run leaves a row without content until its day is over, so that deleting does not give quota back.

## Frontend

The frontend uses React, TypeScript, Vite, Tailwind CSS and React Router. It has no component library, no chart library
and no library for data (D22). `frontend/src` is divided into `pages`, `components`, `hooks` and `lib`; `lib` contains
the functions without React.

### Layouts and routes

`App.tsx` defines two layouts. The landing page is part of the first bundle, and every other page is loaded when it is
opened.

| Layout | Routes |
| --- | --- |
| `Layout`: header and footer | `/`, `/about`, and the page for unknown addresses |
| `AppShell`: navigation at the side, or behind a menu button on narrow screens | `/workspace`, `/research`, `/research/new`, `/research/:id`, `/projects`, `/projects/:id`, `/sources`, `/compare`, `/analytics`, `/team`, `/settings` |

An error while rendering stays inside its region of the page (`RegionBoundary`) or its layout (`RouteErrorPage`).

### Loading data

- `lib/api.ts` is the only place that calls the API. Errors arrive as `ApiError` with the code of the server.
- `MetaProvider` loads `/meta` once: agents, models, limits.
- `useResource` loads one resource, keeps the old data while it loads again, and tries again for up to 90 seconds while
  a sleeping server wakes up.
- `useRuns` loads pages of runs and refreshes every 5 seconds while one of them is active.
- Filters of a list are part of the address, so a list can be linked and the back button works.

### The workspace key

`lib/workspaceKey.ts` makes 32 random bytes when a key is first needed and keeps them in the local storage of the
browser under `mart:workspace-key:v1`. If storage is blocked, the key lives only as long as the page. Other tabs notice
a change through the `storage` event. The settings page saves the key as a recovery file and opens one.

### The page of a run

`JobView` shows a run at `/research/:id`. `useJob` loads the run, opens the event stream and falls back to polling every
3 seconds when the stream fails. `lib/jobState.ts` is a reducer that combines both; where they differ, the stored run
counts. While the run is active the page shows the agents and their activity. Afterwards it has the tabs Report,
Evidence, Sources, Methodology and Agents. Runs made with version 2 have their own set of tabs.

The same address works for everybody. Pinning, moving and deleting appear only if the run belongs to the workspace of
the browser.

### The evidence inspector

Every citation number in a report is a button. `lib/citations.ts` finds the statement that belongs to it: a statement
that cites the same quoted words, and among several the one whose text stands in front of the number.
`EvidenceInspector` then shows the outcome, the first wording if it was corrected, the objection of the Fact-checker,
and each quote with its page. It stands beside the report on wide screens and is a dialog at the bottom on narrow ones.

## Limits of the design

- **One instance.** The limits for requests per minute and for open streams are in memory, and so is the history of the
  providers. Everything else that counts is in the database.
- **Threads, not processes.** Runs share the memory of the web server. The default is one run at a time, which fits a
  host with 512 MB. In the [load test](../CONTRIBUTING.md#how-the-tests-work) on a laptop (Ryzen 5 8645HS, SQLite,
  2027-01-02), 100 followers of four runs took a quarter to a third of one processor core and 119 MB of memory. A small
  host has less processor time; this was not measured there.
- **Free quotas.** They bound how many runs are possible; [FREE_TIER_INFRASTRUCTURE.md](FREE_TIER_INFRASTRUCTURE.md) has
  the numbers.
- **Text pages only.** PDF files and pages that need JavaScript cannot be read. Of a paper on PubMed only the abstract
  is read.

## Extending it

- **Another model provider:** add it to `provider_spec` in `providers.py` and its address to `llm.py`. It needs an
  OpenAI-compatible chat API that can answer in JSON.
- **Another search provider:** implement `SearchProvider.search()` in `search.py`, build it in `build_search_provider`,
  and add its key and name to `config.py`.
- **Another search for papers:** the same interface, with `abstract` and `paper` set in each `SearchResult`; build it in
  `build_paper_search` in `scholar.py`.
- **Another agent:** add it to `AGENTS` in `progress.py`, its request to `roles.py` and its step to `ResearchRun.run` in
  `pipeline.py`. The page of a run takes the team from the API. The public pages describe it in
  `frontend/src/lib/team.ts`; a browser test compares both.
- **A separate worker:** the database holds all state of a job, so `JobManager._execute` can move into a process that
  takes queued runs. With several API instances, the limits in memory need a shared store.
