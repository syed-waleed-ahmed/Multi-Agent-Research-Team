# Multi-Agent Research Team

Give it a topic, and a team of AI agents searches the web, reads the pages and writes a report. Every statement links to
the sentence it rests on, and a separate agent checks it against that sentence before you see the report. It is for
people who want to verify what they read, and for developers who want to see or change how such a report is made.

[![CI](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/actions/workflows/ci.yml/badge.svg)](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/syed-waleed-ahmed/Multi-Agent-Research-Team?sort=semver)](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/releases/latest)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[Live demo](https://multi-agent-research-team-aasz.onrender.com) · [Quick start](#quick-start) ·
[Documentation](docs/README.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

![A finished report: the result of the fact check, the summary with numbered citations and the cited sources beside
it](docs/screenshots/report.png)

It runs as a website with an HTTP API and as a command line program. All services it needs have a free plan without a
credit card. The [live demo](https://multi-agent-research-team-aasz.onrender.com) runs on such plans: the first visit
after a pause takes about a minute, and the number of runs per day is limited.

## What makes it different

- **Quotes are copied, not written.** An agent selects sentences of a page by their number, and code copies the words. A
  quote in a report therefore stands on the page that it names.
- **The writer works from evidence.** It gets a list of findings with quotes and has to cite one for every statement.
- **Another agent checks each statement.** What its source does not say is corrected once or removed. What could not be
  checked is marked in the text.
- **You can look behind every sentence.** Click a citation to see the quote, the verdict, and what was changed and why.
- **The cost is limited before a run.** Code fixes the order of the steps and the largest number of searches and pages.
  Nothing on a web page can change them.

Other projects have parts of this, and a few small ones all of it. [docs/LANDSCAPE.md](docs/LANDSCAPE.md) compares them.

## Quick start

You need a free [Groq key](https://console.groq.com/keys) for the language models and a free [Serper
key](https://serper.dev) for web search.

```bash
git clone https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team.git
cd Multi-Agent-Research-Team
cp .env.example .env
```

Enter both keys in `.env`. Then choose one of the two ways.

**With Docker:**

```bash
docker build -t multi-agent-research-team .
docker run --rm -p 8000:8000 --env-file .env -e EPHEMERAL_DISK=false \
  -v research-data:/app/data multi-agent-research-team
```

**With Python 3.10 or newer and Node.js 22.22 or newer:**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[web]"
cd frontend
npm ci
npm run build
cd ..
research-team-web
```

Open <http://localhost:8000>. For the command line alone, `pip install -e .` is enough, without Node.js.

## How a run works

```mermaid
flowchart LR
    topic([Topic]) --> P[Planner<br/>questions]
    P --> S[Search and read<br/>code only]
    S --> R[Researcher<br/>findings with quotes]
    R -.->|open question| S
    R --> C[Coder<br/>only if planned]
    C --> W[Writer<br/>report]
    R --> W
    W --> F[Fact-checker<br/>confirm, correct, remove]
    F --> report([Report with evidence])
```

1. The **Planner** splits the topic into questions with a search for each. You can change them before the run.
2. Code searches, opens the best pages and numbers their sentences. It opens only addresses that a search returned.
   Articles on PubMed are read through its official interface.
3. The **Researcher** selects the sentences that answer each question and notes what is missing. Deeper runs search for
   that once more.
4. The **Coder** writes a short example if the plan asks for one. Python code is checked for its syntax and never run.
5. The **Writer** writes the report from the findings.
6. The **Fact-checker** compares each statement with its quotes. A statement that fails is corrected once from the pages
   that were read and checked again, or removed.

| Depth | Questions | Pages at most | Searches at most |
| --- | --- | --- | --- |
| `quick` | 2 | 4 | 2 |
| `standard` | 4 | 10 | 5 |
| `deep` | 6 | 16 | 8 |

## Features

- **Workspace without an account.** Your browser makes a random key that keeps your runs, projects and settings
  together. A recovery file opens the workspace elsewhere.
- **Projects** with an objective and default settings for their runs.
- **Plan and team.** Edit the questions, leave notes for the agents, add up to three Researchers with their own focus,
  and choose which sites to use or to avoid.
- **Further questions.** A finished run can be continued. The new report keeps what was found and adds the answers.
- **Memory of a workspace.** New runs can use confirmed findings of earlier ones, marked with their day, and search the
  web as usual. It is off by default.
- **Papers.** With a free key for OpenAlex a run also searches for papers if its plan asks for them.
- **Live progress.** Each search, page, request and wait is shown when it happens.
- **Evidence inspector, source library, comparison and analytics.** See what a statement rests on, which pages your runs
  read, how two reports differ, and how many requests and tokens each agent used. Statements that rest on a single
  source, or only on forums and blogs, are labelled.
- **Reports** as technical report, executive brief or tutorial, with download as Markdown or JSON, the cited pages as
  BibTeX, and a print view.
- **Runs that survive.** After a restart of the server a run goes on where it stopped. A run that ended because a quota
  was used up can be resumed later.
- **Several model providers.** Groq is the default; Gemini, OpenRouter, Ollama and any server with the chat API of
  OpenAI work too, also as a fallback.

| The plan before a run | A run at work |
| --- | --- |
| ![Two questions of a plan with their searches, ready to be changed](docs/screenshots/new-research.png) | ![The page of a run with its agents, one of them working](docs/screenshots/workspace-running.png) |
| **The workspace** | **Analytics** |
| ![Figures of the last 30 days, a run in progress, recent runs and a project](docs/screenshots/overview.png) | ![Runs by day and the results of the fact check](docs/screenshots/analytics.png) |

The pictures show sample text from the scripted test server.

## Command line

```bash
multi-agent-research-team --topic "SQLite WAL mode: limits and when to use it" --depth quick
multi-agent-research-team --topic "Vector databases for RAG" --style executive_brief -o report.md
```

The report goes to the standard output, progress and errors to the error output. `-o` saves the report with its sources
and the methodology. `--check-claims` opens the cited pages once more and judges the finished report against them;
`--check-model` names the model for that. `--help` lists all options.

The exit code is `0` after success, `1` if the run failed, `2` for a wrong configuration, `3` for a missing package and
`130` after an interruption.

## HTTP API

```bash
curl -s -X POST localhost:8000/api/v1/research \
  -H 'Content-Type: application/json' \
  -d '{"topic": "How to choose a vector database for RAG", "depth": "quick"}'
```

The answer contains the `id` of the run. Follow it at `/api/v1/research/{id}/events` and get the report at
`/api/v1/research/{id}/result`. [docs/API.md](docs/API.md) is the reference; a running server has an interactive version
at `/api/docs`.

## Configuration

Settings are environment variables or lines in `.env`. These are the ones to know first:

| Variable | Default | Meaning |
| --- | --- | --- |
| `GROQ_API_KEY` | | Language models |
| `SERPER_API_KEY` | | Web search |
| `TAVILY_API_KEY` | | Second web search, or the only one |
| `OPENALEX_API_KEY` | | Search for papers |
| `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDERS` | `groq` | Other model providers, and who takes over when a quota is used up |
| `DATABASE_URL` | SQLite file in `data/` | Postgres for a server without a durable disk |
| `JOBS_PER_IP_PER_DAY`, `GLOBAL_JOBS_PER_DAY` | `10`, `100` | Runs for one visitor and for all |

[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) lists all settings and explains how to put the application on a server.

## Limits

- **The check can be wrong.** It is done by a language model. It compares a statement with its source and does not know
  whether the source is right. Open the links before you rely on an important statement.
- **The quality of version 3 has not been measured yet.** The [evaluation](docs/EVALUATION.md) describes the method and
  has results for version 2 only.
- **Only text pages are read.** PDF files, pages behind a login and pages that need JavaScript are not. Of an article on
  PubMed only the abstract is read.
- **Free plans are small.** Groq allows 100 requests a day for each model, and a run needs several. Runs wait when a
  limit for the minute is reached. [docs/FREE_TIER_INFRASTRUCTURE.md](docs/FREE_TIER_INFRASTRUCTURE.md) has the numbers.
- **One server instance.** The application is made for a small group of users, not for heavy traffic.

## Project

- [docs/](docs/README.md) contains the documentation, from the [architecture](docs/ARCHITECTURE.md) to the
  [roadmap](docs/ROADMAP.md).
- [CONTRIBUTING.md](CONTRIBUTING.md) explains the setup for development, the tests and pull requests. Questions are
  welcome as an [issue](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/issues).
- [SECURITY.md](SECURITY.md) explains how to report a vulnerability and how the application protects itself.
- [CITATION.cff](CITATION.cff) has the data to cite the project.

Published under the [MIT licence](LICENSE).
