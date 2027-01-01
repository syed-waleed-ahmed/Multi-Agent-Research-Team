# Multi-Agent Research Team

Give it a topic, and a team of AI agents plans the research, reads web pages and
writes a report in which every statement links to the sentence it rests on. A
separate agent checks each statement against that sentence before you see the
report. It runs as a web app (FastAPI and React) and as a CLI, on
[Groq](https://console.groq.com/) and [Serper](https://serper.dev/). Every
required service has a free tier that needs no credit card.

[![CI](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/actions/workflows/ci.yml/badge.svg)](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/syed-waleed-ahmed/Multi-Agent-Research-Team/graph/badge.svg)](https://codecov.io/gh/syed-waleed-ahmed/Multi-Agent-Research-Team)
[![Release](https://img.shields.io/github/v/release/syed-waleed-ahmed/Multi-Agent-Research-Team?sort=semver)](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/releases/latest)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Style: ruff](https://img.shields.io/badge/style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![Typed: mypy](https://img.shields.io/badge/typed-mypy-2A6DB2.svg)](https://mypy-lang.org/)

[Live demo](https://multi-agent-research-team-aasz.onrender.com) ·
[API reference](docs/API.md) ·
[Architecture](docs/ARCHITECTURE.md) ·
[Changelog](CHANGELOG.md) ·
[Contributing](CONTRIBUTING.md)

![The top of a finished report: the result of the fact check, the summary with numbered
citations, and the cited sources beside it](docs/screenshots/report.png)

## Contents

- [Features](#features)
- [Live demo](#live-demo)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Using the CLI](#using-the-cli)
- [Using the API](#using-the-api)
- [Deployment](#deployment)
- [Free-tier limits](#free-tier-limits)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)

## Features

- **Evidence first.** The Writer never sees a web page. It gets a list of findings,
  each with sentences that code copied from the page, and cites one of them for every
  statement.
- **Every statement is checked.** The Fact-checker compares each one with the
  sentences it cites. What does not hold is corrected once or removed, and what could
  not be checked is marked in the text.
- **Links to the sentence.** A citation opens the page and makes the browser scroll to
  the quoted words.
- **Nothing hidden.** The Evidence tab lists each statement with its quotes, what was
  corrected and why, and the questions that the pages did not answer.
- **Live progress.** Every search, page, model request, wait and fallback comes from the
  engine over Server-Sent Events. Nothing is simulated.
- **Fixed limits.** A run has a fixed order of steps and a fixed number of searches and
  pages, so it always ends and nothing on a web page can add a step.
- **Built for free tiers.** The engine reads the provider's quota headers and waits
  before a limit is hit. It retries only the failed request, falls back to another model,
  caches results, and limits runs per visitor and per day.
- **Three report types.** Technical report, executive brief or tutorial, as Markdown,
  JSON, or print and PDF.
- **Ready to operate.** A run goes on where it was after a restart or a failure, with SQLite or
  Postgres, migrations, readiness checks and security headers.
- **An evaluation you can run.** Reports are scored for the points they cover and for
  whether the cited page supports them: [results](docs/EVALUATION.md#results).

## Live demo

<https://multi-agent-research-team-aasz.onrender.com> runs on the free tiers of
Render and Neon. The first visit after 15 idle minutes takes about a minute to
wake the server, and each visitor gets 10 research runs per day. The interactive
API documentation is at
[`/api/docs`](https://multi-agent-research-team-aasz.onrender.com/api/docs).

## Screenshots

The images on this page come from the scripted test engine of the end-to-end tests, so
the report in them is sample text.

| Landing page | A run at work |
| --- | --- |
| ![Landing page](docs/screenshots/landing.png) | ![Agents at work](docs/screenshots/workspace-running.png) |

## How it works

```mermaid
flowchart LR
    topic([Topic + options]) --> P[Planner<br/>questions · searches]
    P --> S[Search and read<br/>code only]
    S --> R[Researcher<br/>findings with quotes]
    R -. open question .-> S
    R --> C[Coder<br/>only if planned]
    C --> W[Writer<br/>report from findings]
    W --> F[Fact-checker<br/>confirm · correct · remove]
    F --> report([Report + evidence])
```

1. **Plan.** The Planner splits the topic into questions, each with a web search, and
   decides whether a code example would help.
2. **Search and read.** Code runs the searches, merges their results, opens the pages and
   numbers their sentences. It opens only addresses that a search returned.
3. **Findings.** For each question the Researcher picks sentences by their number, and
   code copies the words. A model never types a quote or a link. What the pages do not
   answer is noted, and deeper runs search for it once more.
4. **Code, if planned.** The Coder writes a short example from the findings. Python code is
   checked for syntax and never run.
5. **Write.** The Writer sees the findings and nothing else. A statement that cites none
   gets one chance to find a source and is taken out otherwise. Code adds the questions that
   the pages left open.
6. **Check.** The Fact-checker compares every statement with the sentences it cites and the
   text around them. A statement that fails is corrected once with other passages from the
   pages that were read, and checked again. If it fails again, it is removed.

| Depth | Questions | Pages read, at most |
| --- | --- | --- |
| `quick` | 2 | 4 |
| `standard` | 4 and 1 follow-up | 10 |
| `deep` | 6 and 2 follow-ups | 16 |

The check shows that a page says what the report says. It does not show that the page is
right, and it is done by a language model that can be wrong. Open the links before you rely
on an important statement.

## Architecture

```mermaid
flowchart LR
  browser[Browser] --> site[React website] --> api["FastAPI (/api/v1, SSE)"] --> runner["Job runner (threads)"] --> engine[Research engine]
  cli[CLI] --> engine
  api --- middleware[Security middleware]
  runner --- db[(SQLite / Postgres)]
  engine --> llm["Groq / fallbacks"]
  engine --> search[Serper / Tavily]
  engine --> pages[Public web pages]
```

The research engine is a reusable library with one entry point,
`run_research_workflow(topic, config, options)`. The CLI and the web app are
thin interfaces over it. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the
component and sequence diagrams, and
[docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) the reasons for the design.

## Technology stack

| Layer | Technology |
| --- | --- |
| Agents | Own pipeline and client for OpenAI-compatible APIs (httpx, Pydantic); no agent framework |
| LLM | Groq `openai/gpt-oss-120b` (default); Gemini, OpenRouter, Ollama, OpenAI-compatible as fallbacks |
| Web search | Serper (Google results), Tavily fallback |
| Backend | Python 3.10+, FastAPI, Uvicorn, SQLAlchemy 2, Alembic, SQLite / PostgreSQL (pg8000) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, react-router, react-markdown, lucide icons |
| Quality | pytest, Ruff, mypy, Vitest, ESLint, Playwright, pip-audit, npm audit |
| Delivery | Docker, Render Free blueprint, GitHub Actions |

## Quick start

Requirements: Python 3.10+ (3.11+ recommended), Node 22.22+, a free
[Groq API key](https://console.groq.com/keys) and a free
[Serper API key](https://serper.dev).

```bash
git clone https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team.git
cd Multi-Agent-Research-Team

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[web]"

cp .env.example .env                 # then add GROQ_API_KEY and SERPER_API_KEY

cd frontend && npm ci && npm run build && cd ..
research-team-web                    # open http://localhost:8000
```

CLI only? `pip install -e .` is enough (no Node needed).

## Configuration

All settings come from environment variables (or `.env`). The essentials:

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `GROQ_API_KEY` | yes* | | Groq API key (*unless another `LLM_PROVIDER` is used) |
| `SERPER_API_KEY` | yes* | | Serper key (*or `TAVILY_API_KEY`) |
| `GROQ_MODEL` | no | `openai/gpt-oss-120b` | Groq model id |
| `SYNTHESIS_MAX_TOKENS` | no | `5000` | Longest report, in tokens |
| `GROQ_MAX_RETRIES` | no | `3` | Retries for a single failed model request |
| `REASONING_EFFORT` | no | `low` | Reasoning budget for reasoning models |
| `LLM_PROVIDER` / `LLM_FALLBACK_PROVIDERS` | no | `groq` / – | Primary provider and ordered fallbacks |
| `TAVILY_API_KEY` | no | | Fallback web search |
| `DATABASE_URL` | no | SQLite file | Postgres URL for persistence (e.g. Neon) |
| `LOG_LEVEL` | no | `INFO` | Logging level |

Abuse-protection limits (`JOBS_PER_IP_PER_DAY`, `GLOBAL_JOBS_PER_DAY`,
`MAX_CONCURRENT_JOBS`, …), CORS, proxy and timeout settings are documented in
[`.env.example`](.env.example).

## Using the CLI

```bash
multi-agent-research-team --topic "SQLite WAL mode: limits and when to use it" --depth quick
multi-agent-research-team --topic "Vector databases for RAG" --style executive_brief -o reports/rag.md
multi-agent-research-team --topic "..." --model openai/gpt-oss-20b --temperature 0.4
python -m research_team --topic "..."        # same thing
```

The report goes to **stdout**; progress, logs and errors go to **stderr**, so
`... --quiet > report.md` captures only the report. `-o` saves the full
document (report, the pages that were read, methodology).

| Flag | Description |
| --- | --- |
| `--topic` | Required. Research topic or question. |
| `--depth` | `quick`, `standard` or `deep`: [questions and pages](#how-it-works). |
| `--style` | `technical_report`, `executive_brief`, `tutorial`. |
| `--instructions` | Extra guidance, e.g. audience or focus. |
| `-o, --output` | Save the full Markdown document to a file. |
| `--check-claims` | After the run, check the finished report once more with a second model. |
| `--check-model` | Model for `--check-claims` (default: the run's own model). |
| `--provider`, `--model` | LLM provider and model. |
| `--temperature`, `--max-tokens`, `--max-retries` | Model tuning. |
| `--timeout`, `--workflow-timeout` | Time limits for one model request and for the whole run (seconds). |
| `-v`, `-q`, `--log-level` | Verbosity. |
| `--version` | Print the version. |

The report is always checked while it is made. `--check-claims` adds an independent second
look: it opens the cited pages again and lets a model of your choice (`--check-model`) judge
each cited statement. The result is printed to stderr and added to the `-o` document. If the
second look fails, the report is still delivered.

Exit codes: `0` success · `1` workflow failure (rate limit, cancellation,
timeout), or the report could not be saved · `2` configuration error ·
`3` missing dependency · `130` interrupted.

## Using the API

The web app exposes a versioned REST API with interactive docs at
**`/api/docs`**. Full reference: [docs/API.md](docs/API.md).

```bash
# submit
curl -s -X POST localhost:8000/api/v1/research -H 'Content-Type: application/json' \
     -d '{"topic": "How to choose a vector database for RAG", "depth": "quick"}'
# follow live progress
curl -N localhost:8000/api/v1/research/<id>/events
# fetch the result / download
curl -s localhost:8000/api/v1/research/<id>/result
curl -OJ "localhost:8000/api/v1/research/<id>/download?format=md"
```

## Deployment

One Docker image serves the website and the API. The repository includes a
[Render](https://render.com) Free blueprint ([`render.yaml`](render.yaml)) and
supports an optional free [Neon](https://neon.tech) Postgres database for
persistence. Step-by-step instructions, the verification checklist and
alternatives are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

```bash
docker build -t multi-agent-research-team .
docker run --rm -p 8000:8000 --env-file .env multi-agent-research-team
```

## Free-tier limits

Free is not unlimited. Verified on 2026-11-15 (details and sources in
[docs/FREE_TIER_INFRASTRUCTURE.md](docs/FREE_TIER_INFRASTRUCTURE.md)):

- **Groq** (read again on 2026-12-22): 10 requests/minute, 100 requests/day and
  8,000 tokens/minute per model. In November it was 1,000 requests/day. A run
  uses ~7 requests and ~10–16K tokens, so rate-limit pauses during a run are
  normal and handled automatically.
- **Serper**: 2,500 free searches at signup (each run uses 2–6).
- **Render Free**: sleeps after 15 minutes idle (first request takes ~1 minute),
  750 instance hours/month, ephemeral disk — use Neon to keep results.
- The shipped limits are 10 runs per visitor per day, 20 per day in total and one
  run at a time. Groq's daily quota is now the tighter limit: about 14 runs per
  model, or about 28 with the fallback model in `render.yaml`. This is a
  portfolio-scale service, not a high-traffic one.

## Testing

```bash
pytest                            # backend: unit + integration (no network, no keys)
cd frontend && npm run test       # frontend unit/component tests
cd frontend && npm run test:e2e   # Playwright end-to-end journey
```

The backend suite runs the whole pipeline with scripted model answers, search results and
pages, and the web API against an in-memory database. It covers retries, fallbacks, waits for
quota, cancellation, restart recovery, hostile page content and security headers. The
end-to-end tests run the real app and the real pipeline in the same scripted world. CI also
runs Ruff, mypy, ESLint, TypeScript checks, dependency audits and a smoke test of the Docker
image.

These tests do not measure how good the reports are. That is what the
[evaluation](docs/EVALUATION.md) is for; it needs API keys and is not part of CI.

## Project structure

```text
├── src/research_team/
│   ├── cli.py                     # CLI
│   ├── workflow.py                # the one entry point: run_research_workflow()
│   ├── pipeline.py                # order of the steps, limits, fallback to other models
│   ├── roles.py                   # what each agent is asked and what it may answer
│   ├── retrieval.py, pages.py     # search, ranking, reading pages, picking passages
│   ├── evidence.py, draft.py      # findings with quotes; the report as statements
│   ├── verification.py            # check, correct, remove
│   ├── assembly.py, report.py     # links, references, methodology
│   ├── llm.py, providers.py       # client for the chat APIs, quota, retries
│   ├── search.py                  # Serper and Tavily
│   ├── claims.py                  # second look at a finished report (CLI, evaluation)
│   ├── progress.py                # the team, progress events, cancellation
│   ├── config.py, exceptions.py, logging_config.py, text.py
│   └── web/                       # FastAPI app, routes, jobs, database, migrations
├── frontend/                      # React and TypeScript website
├── tests/                         # backend tests; tests/e2e/server.py for the browser tests
├── evals/                         # report quality: topics, scoring, results
├── docs/                          # architecture, deployment, API, evaluation, screenshots
└── Dockerfile, render.yaml        # deployment
```

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) covers the setup, the quality gates and the
pull request workflow. Questions, bug reports and feature requests go to the
[issues](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/issues).
Everyone who takes part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Credentials belong in a git-ignored `.env` file or your host's secret store and
must never be committed. The threat model, controls and dependency advisories
are documented in the [security policy](SECURITY.md), which also explains how
to report a vulnerability.

## License

[MIT](LICENSE)
