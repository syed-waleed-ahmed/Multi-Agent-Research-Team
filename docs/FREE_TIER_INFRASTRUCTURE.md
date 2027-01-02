# Free-tier infrastructure

What the free plans allow that this project can run on, and how many runs fit into them. Every part has a free option
that works without a credit card. Free plans have limits, and the application is built to stay inside them.

The limits were read on the linked pages on 2027-01-02. Providers change them without notice, so check them before you
rely on a number.

Contents: [Overview](#overview) · [Language models](#language-models) · [Web search](#web-search) · [Papers](#papers) ·
[Hosting](#hosting) · [Database](#database) · [How many runs fit](#how-many-runs-fit) · [Options that were not
chosen](#options-that-were-not-chosen) · [Software](#software)

## Overview

| Part | Choice | Free limit that matters |
| --- | --- | --- |
| Language models | Groq | 100 requests a day and 8,000 tokens a minute, for each model |
| Web search | Serper | 2,500 queries for a new account |
| Second web search | Tavily | 1,000 credits a month |
| Papers | OpenAlex and PubMed | 1,000 searches a day in OpenAlex; PubMed needs no key |
| Hosting | Render, or any host for Docker | Sleeps after 15 minutes; 750 hours a month |
| Database | SQLite, or Neon for Postgres | 1 GB and 100 compute hours a month for each project |
| Continuous integration | GitHub Actions | [Free](https://docs.github.com/en/billing/concepts/product-billing/github-actions) for public repositories with standard runners |

## Language models

### Groq

[Limits of the free plan](https://console.groq.com/docs/rate-limits) for the models that the project uses:

| Model | Requests a minute | Requests a day | Tokens a minute | Tokens a day |
| --- | --- | --- | --- | --- |
| `openai/gpt-oss-120b` | 10 | 100 | 8,000 | 200,000 |
| `openai/gpt-oss-20b` | 10 | 100 | 8,000 | 200,000 |
| `qwen/qwen3.8-27b` | 10 | 100 | 8,000 | 200,000 |

- The limits count for each model, and for the whole organisation, not for each key.
- `qwen/qwen3.8-27b` also had a limit of 1,000 output tokens a minute on 2026-12-23, read from an error message of the
  API. That is too little for a report. It is enough for the short verdicts of the [evaluation](EVALUATION.md).
- The [limits page](https://console.groq.com/settings/limits) of your account shows the exact values.
- Groq [retires models](https://console.groq.com/docs/deprecations) with a notice of some weeks. `/api/health/ready`
  reports when the configured model is no longer served.

A run spreads its requests over `gpt-oss-120b` and `gpt-oss-20b`. The engine reads the quota headers of each answer and
waits before a request that would not fit into the current minute.

### Other providers

| Provider | Free use | Note |
| --- | --- | --- |
| [Google Gemini](https://ai.google.dev/gemini-api/docs/pricing) | Free tier for several Flash models; the limits are only shown in the account | Google [may use](https://ai.google.dev/gemini-api/terms) what is sent on the free tier to improve its products, and people may read it. The default is `gemini-3.5-flash-lite`. |
| [OpenRouter](https://openrouter.ai/docs/api_reference/limits) | Models with `:free` in their name: 20 requests a minute, 50 a day, and 1,000 a day after buying credits for 10 dollars | The default is `meta-llama/llama-3.3-70b-instruct:free` |
| Ollama, LM Studio, vLLM | No limit | Runs on your own hardware |

Set them as the main provider with `LLM_PROVIDER` or as a fallback with `LLM_FALLBACK_PROVIDERS`, see
[DEPLOYMENT.md](DEPLOYMENT.md#model-provider).

## Web search

[Serper](https://serper.dev) gives a new account 2,500 queries without a card and names no renewal.
[Tavily](https://docs.tavily.com/documentation/api-credits) gives 1,000 credits each month without a card; a basic
search costs one credit.

A run makes at most this many searches:

| Depth | Searches at most | Runs from 2,500 queries, at least |
| --- | --- | --- |
| `quick` | 2 | 1,250 |
| `standard` | 5 | 500 |
| `deep` | 8 | 312 |

With both keys, Serper is asked first and Tavily if Serper fails or finds nothing. The readiness check does not call
either, because each call would use quota.

## Papers

Both parts are optional for a run: without them it works with web pages alone.

- **OpenAlex** gives a [free key](https://help.openalex.org/api/authentication/) without a payment method. It is worth
  [1 dollar of use a day](https://help.openalex.org/access/pricing/), and [1,000
  searches](https://help.openalex.org/api/searching/) cost 1 dollar. A run makes one search for each question of its
  plan, 6 at most, and only if the plan asks for papers. All records are in the public domain (CC0).
- **PubMed** is read through the E-utilities of NCBI, which
  [allow](https://eutilities.github.io/site/API_Key/usageandkey/) 3 requests a second without a key and 10 with a free
  one. The server keeps its requests further apart than that. The methodology of a report names the U.S. National
  Library of Medicine, as its [terms](https://www.nlm.nih.gov/databases/download/terms_and_conditions.html) ask.

## Hosting

[Render](https://render.com/docs/free) runs the Docker image on a free web service:

| Property | Free web service | What the application does about it |
| --- | --- | --- |
| Sleep | After 15 minutes without a request; waking takes about a minute | The website says that the server wakes up, and tries again |
| Hours | 750 a month for each workspace, enough for one service | |
| Disk | Empty after each deployment, restart or sleep | Postgres is recommended; the website warns without it |
| Memory and processor | [512 MB and 0.1 CPU](https://render.com/docs/compute-plans) | One run at a time; the server takes 74 MB after its start |
| Restarts | Possible at any time | A stopped run resumes from its journal |
| Deployments | [60 seconds](https://render.com/docs/deploys) with two instances, then a stop signal and 30 seconds to finish | Open connections get 5 seconds and running runs 20 |
| Traffic | A monthly amount; without a payment method Render suspends the service and sends no bill | |

Render can also suspend a free service that sends unusually much traffic to other hosts.

## Database

SQLite needs nothing, but it is only as durable as the disk of the server.

[Neon](https://neon.com/docs/introduction/plans) offers Postgres for $0 a month [without a
card](https://neon.com/pricing): 1 GB of storage, 100 compute hours a month and 5 GB of traffic for each project. A
database that is not used for five minutes sleeps and wakes with the next query. When the compute hours are used up, it
pauses until the next month. Reports are small, a stored one has at most `MAX_REPORT_CHARS` (60,000) characters, and old
runs are deleted.

The free Postgres of Render is not recommended: it expires 30 days after its creation.

## How many runs fit

The daily tokens of the language models are the tightest limit. A run makes these requests:

| Agent | Model on Groq | Requests |
| --- | --- | --- |
| Planner | `gpt-oss-20b` | 1, or none if the plan was made before the run |
| Researcher | `gpt-oss-120b` | 1 for each question and each follow-up |
| Coder | `gpt-oss-120b` | 1, only if the plan asks for code |
| Writer | `gpt-oss-120b` | 1 |
| Fact-checker | `gpt-oss-20b` | 1 for every 8 statements, and again for the corrected ones |
| Correction | `gpt-oss-120b` | 1 for every 6 statements that do not hold |

An answer that cannot be used is asked for once more. The analytics page of a workspace shows the requests and tokens
that runs really used, for each agent and model.

Two `standard` runs on development topics of the [evaluation](EVALUATION.md) used 36,000 and 48,000 tokens. The larger one
made 15 requests: 9 with 29,000 tokens to `gpt-oss-120b`, and 6 with 19,000 to `gpt-oss-20b`. At 200,000 tokens a day for
each model, 8 to 11 such runs fit into a day, and more with the depth `quick`.

The Render blueprint allows 10 runs a day in total (`GLOBAL_JOBS_PER_DAY`), so that a visitor usually reads that the day
is full instead of seeing a run wait or fail. Free plans are enough for a demonstration and for personal use. For more,
use a paid plan of the model provider, more memory for `MAX_CONCURRENT_JOBS`, or your own models. None of them needs a
change in the code.

## Options that were not chosen

| Option | Reason |
| --- | --- |
| Hugging Face Spaces with Docker | [Needs a paid plan](https://huggingface.co/docs/hub/spaces-overview) |
| Cerebras as a model provider | [Trial](https://inference-docs.cerebras.ai/support/rate-limits) with 5 dollars of credit for 30 days, and only with a payment method |
| Semantic Scholar for papers | A key [has to be requested](https://www.semanticscholar.org/product/api) and allows 1 request a second at first. Its [licence](https://www.semanticscholar.org/product/api/license) cannot be passed on, which does not suit a project that others host. |
| A static host for the website | Not needed, because the server delivers it; [possible](DEPLOYMENT.md#host-the-website-separately) |

## Software

Everything that the application contains is open source.

| Part | Packages |
| --- | --- |
| Engine and command line | httpx (BSD-3-Clause), Pydantic (MIT), python-dotenv (BSD-3-Clause), Rich (MIT) |
| Server | FastAPI (MIT), Uvicorn (BSD-3-Clause), SQLAlchemy (MIT), Alembic (MIT), pg8000 (BSD-3-Clause) |
| Website | React, React Router, react-markdown, remark-gfm and rehype-highlight (MIT), lucide-react (ISC), Libre Franklin and Literata (OFL-1.1) |

Development uses pytest, Ruff, mypy, Vite, Tailwind CSS, TypeScript, ESLint, Vitest, Playwright and axe-core.
`pyproject.toml` and `frontend/package.json` name the versions.
