# Deployment

How to put the application on a server, set it up and keep it running. It is one Docker image that serves the website
and the API on one port. All examples work on free plans; [FREE_TIER_INFRASTRUCTURE.md](FREE_TIER_INFRASTRUCTURE.md) has
their limits.

Contents: [Accounts](#accounts) · [Deploy to Render](#deploy-to-render) · [Keep the data](#keep-the-data) · [Check the
deployment](#check-the-deployment) · [Run the container elsewhere](#run-the-container-elsewhere) · [Run without
Docker](#run-without-docker) · [Host the website separately](#host-the-website-separately) · [Settings](#settings) ·
[Operation](#operation)

## Accounts

| Account | For | Needed |
| --- | --- | --- |
| [Groq](https://console.groq.com/keys) | Language models | Yes, or [another provider](#model-provider) |
| [Serper](https://serper.dev) | Web search | Yes, or Tavily instead |
| [Tavily](https://tavily.com) | Second web search, used when the first fails or finds nothing | Recommended |
| [OpenAlex](https://help.openalex.org/api/authentication/) | Search for papers, if the plan asks for them | Only for that |
| [Render](https://render.com) | Hosting | Only for the steps below |
| [Neon](https://neon.tech) | Postgres that survives restarts | Recommended on hosts without a durable disk |

## Deploy to Render

[`render.yaml`](../render.yaml) describes one free web service with careful limits.

1. Fork the repository.
2. In Render, choose **New**, then **Blueprint**, and select your fork.
3. Enter the secrets when Render asks for them: `GROQ_API_KEY` and `SERPER_API_KEY`, and if you have them
   `TAVILY_API_KEY`, `OPENALEX_API_KEY` and `DATABASE_URL`. Leave the others empty.
4. Apply. Render builds the image and starts the service. `IP_HASH_SALT` is generated.

The application is then at `https://<service>.onrender.com`. Render deploys again after every push to the branch.

## Keep the data

The disk of a free Render service is empty after every restart, and with it the SQLite database. A Postgres database
keeps runs and workspaces:

1. Create a free project at Neon and copy its connection string. It looks like
   `postgresql://user:password@ep-example.eu-central-1.aws.neon.tech/neondb?sslmode=require`.
2. Set it as `DATABASE_URL` and restart.

Tables are created at the start. Runs in the old SQLite file are not copied.

## Check the deployment

```bash
APP=https://your-service.onrender.com
curl -s $APP/api/health          # {"status":"ok", ...}
curl -s $APP/api/health/ready    # one entry for each check
```

`status` in the second answer is `ready` when everything works, `degraded` when the model provider or the search is not
usable or the last three requests to one of them failed, and `unavailable` when the database, the configuration or the
job runner fails. The `detail` of each check names the reason, and `services` shows how the last requests of real runs
went.

Then start a run with the depth *Quick*, open a citation of the report, and start the same run again: the second one is
answered from the cache.

### The address of visitors

Limits for each visitor need the real address of the client, and a proxy hides it. Check this after a deployment: start
one run and request `$APP/api/v1/usage` a few times. `jobs_today` has to stay at 1. If it changes, the server sees the
addresses of proxies.

- `CLIENT_IP_HEADERS` names headers that **your proxy always overwrites**. On Render this is `CF-Connecting-IP`, which
  the blueprint sets. A header that the proxy only passes on, such as `True-Client-IP` there, lets visitors choose their
  own address.
- `TRUSTED_PROXY_HOPS` is the fallback: the number of your own proxies at the end of `X-Forwarded-For`. It does not work
  on Render alone, because the last entry there is an internal address that changes between requests.

## Run the container elsewhere

```bash
git clone https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team.git
cd Multi-Agent-Research-Team
cp .env.example .env             # then enter GROQ_API_KEY and SERPER_API_KEY
docker build -t multi-agent-research-team .
docker run --rm -p 8000:8000 --env-file .env -e EPHEMERAL_DISK=false \
  -v research-data:/app/data multi-agent-research-team
```

The volume keeps the SQLite database between starts, and `EPHEMERAL_DISK=false` says so to the website, which otherwise
warns that results go with a restart. The build needs BuildKit, the default builder of Docker since version 23. It
installs the versions of `uv.lock`, which are the ones that CI tests. The container runs as an unprivileged user (uid
10001), so a folder that you mount instead has to be writable for that user. Put a proxy with HTTPS in front of the
container before you open it to others.

## Run without Docker

You need Python 3.10 or newer and Node.js 22.22 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[web]"
cp .env.example .env             # then enter GROQ_API_KEY and SERPER_API_KEY
cd frontend
npm ci
npm run build
cd ..
research-team-web                # http://localhost:8000
```

The server looks for `.env` in the folder in which you start it and above, and then in the folder of the repository. It
creates the SQLite file in `data/` of the folder in which you start it. [CONTRIBUTING.md](../CONTRIBUTING.md) describes
the setup for development.

## Host the website separately

The website can come from a static host while the API stays on a server. It then opens at once, also while the server
sleeps.

1. Build it with the address of the API: `VITE_API_BASE_URL=https://your-service.onrender.com npm run build`.
2. Set `CORS_ORIGINS=https://your-site.example` on the server. Each origin has to be listed; `*` is refused.
3. If the static host sends a Content-Security-Policy, add the address of the API to `connect-src`.

## Settings

The server and the command line read environment variables and the file `.env`, which they look for in the working
directory and above it, and then in the folder of the repository. A variable of the environment wins over the file.
[`.env.example`](../.env.example) is a template. A wrong value stops the server at the start with a message, or is shown
by `/api/health/ready` if it concerns the engine.

### Engine

| Variable | Default | Meaning |
| --- | --- | --- |
| `GROQ_API_KEY` | | Key for Groq, the default provider |
| `SERPER_API_KEY`, `TAVILY_API_KEY` | | Keys for web search; at least one |
| `SEARCH_PROVIDERS` | `serper,tavily` | Order in which the search providers are asked |
| `OPENALEX_API_KEY` | | Free key for the search for papers. Without it the search is off. |
| `NCBI_API_KEY` | | PubMed is read with or without it. A [key](https://eutilities.github.io/site/API_Key/usageandkey/) raises the limit from 3 to 10 requests a second. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model that selects evidence and writes |
| `GROQ_TEMPERATURE` | `0.2` | Temperature of the Writer; all other requests use 0 |
| `REASONING_EFFORT` | `low` | `low`, `medium` or `high` for models that reason |
| `SYNTHESIS_MAX_TOKENS` | `5000` | Longest report in tokens |
| `GROQ_MAX_RETRIES` | `3` | Repeats of one failed model request, for every provider |
| `RATE_LIMIT_MAX_WAIT_SECONDS` | `60` | Longest wait of one request for a limit of the provider |
| `REQUEST_TIMEOUT` | 90 for hosted models | Limit for one model request in seconds |
| `WORKFLOW_TIMEOUT` | none | Limit for a run on the command line in seconds |
| `LOG_LEVEL` | `INFO` | Level of the log |

### Model provider

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_PROVIDER` | `groq` | `groq`, `gemini`, `openrouter`, `openai_compatible` or `ollama` |
| `LLM_FALLBACK_PROVIDERS` | | Who takes over when a model has no quota left: `provider` or `provider:model`, separated by commas |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Google Gemini |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | `meta-llama/llama-3.3-70b-instruct:free` | OpenRouter |
| `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`, `OPENAI_COMPATIBLE_MODEL` | | Any server with the chat API of OpenAI, such as LM Studio or vLLM |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://localhost:11434`, `llama3.1` | Ollama on your own computer |

Groq counts its limits for each model. `LLM_FALLBACK_PROVIDERS=groq:openai/gpt-oss-20b` is therefore a fallback without
another account.

### Server

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/research.db` | SQLite or Postgres |
| `HOST`, `PORT` | `0.0.0.0`, `8000` | Where the server listens |
| `IP_HASH_SALT` | random at each start | Secret for the hashes of client addresses. Set it, or limits for visitors start again with every restart. |
| `CLIENT_IP_HEADERS`, `TRUSTED_PROXY_HOPS` | none, `0` | See [The address of visitors](#the-address-of-visitors) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies that may say that a request came over HTTPS |
| `CORS_ORIGINS` | none | Other origins that may call the API |
| `ENABLE_API_DOCS` | `true` | Interactive documentation at `/api/docs` |
| `FRONTEND_DIST` | `frontend/dist` | Folder of the built website |
| `LOG_FORMAT` | `text` | `json` writes one JSON object for each line, for a log service |
| `ACCESS_LOG` | `true` | One log line for each request to the API |
| `GRACEFUL_SHUTDOWN_SECONDS` | `5` | How long open connections may last after a stop signal |
| `SHUTDOWN_DRAIN_SECONDS` | `25` | How long active runs may go on after that |

### Limits

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAX_CONCURRENT_JOBS` | `1` | Runs at the same time, up to 8 |
| `MAX_QUEUED_JOBS` | `5` | Runs that may wait |
| `JOB_TIMEOUT_SECONDS` | `600` | Longest run |
| `JOBS_PER_IP_PER_HOUR`, `JOBS_PER_IP_PER_DAY` | `5`, `10` | Runs of one visitor |
| `GLOBAL_JOBS_PER_DAY` | `100` | Runs of all visitors; the Render blueprint sets 10 |
| `PLANS_PER_IP_PER_HOUR`, `PLANS_PER_DAY` | `10`, `30` | Plans shown before a run, for one visitor and for all |
| `API_REQUESTS_PER_IP_PER_MINUTE` | `300` | Requests to the API |
| `MAX_EVENT_STREAMS_PER_IP`, `MAX_EVENT_STREAMS` | `4`, `200` | Open progress streams of one visitor and of all. Without a stream the website asks for the status instead. |
| `MAX_TOPIC_CHARS`, `MAX_INSTRUCTIONS_CHARS` | `300`, `1000` | Length of the input |
| `MAX_REQUEST_BYTES` | `16384` | Size of a request |
| `MAX_REPORT_CHARS` | `60000` | Size of a stored report |
| `RESULT_CACHE_TTL_HOURS` | `24` | How long an identical request gets the same report; `0` switches it off |

### Storage and workspaces

| Variable | Default | Meaning |
| --- | --- | --- |
| `EPHEMERAL_DISK` | `false`; `true` in the Docker image | Whether the website warns that results in SQLite go with a restart |
| `JOB_RETENTION_DAYS` | `7` | When runs without a workspace are deleted |
| `WORKSPACE_RETENTION_DAYS` | `90` | When runs in a workspace are deleted, unless they are pinned |
| `WORKSPACE_IDLE_DAYS` | `180` | When a workspace that nobody opens is deleted |
| `MAX_PINNED_RUNS`, `MAX_PROJECTS` | `20`, `50` | For each workspace |
| `MEMORY_DAYS` | `30` | Age of the findings that a run with a memory is offered |
| `WORKSPACES_PER_IP` | `20` | New workspaces of one visitor per day |
| `ALLOWED_MODELS` | the free Groq models | Models that visitors can choose |
| `MODEL_PRICES` | none | Prices for the analytics in US dollars per million tokens, as `model=input/output` |

## Operation

**Updates.** Migrations of the database run when the new version starts. On Render, old and new instance run side by
side for a short time. The old one starts nothing new and gets 30 seconds after the stop signal; the blueprint uses 5 of
them for open connections and 20 for active runs. What is not finished then is resumed by the new instance. That needs a
database that both can reach.

**Limits of the model provider.** The engine reads the quota headers and waits before a request that would not fit. If a
limit is hit anyway, the request waits up to `RATE_LIMIT_MAX_WAIT_SECONDS`. If the provider names a longer wait, as
after a used-up day, the next model of `LLM_FALLBACK_PROVIDERS` takes over at once. Without one the run stops, and its
owner can resume it later.

**Search quota.** With one search key, every run ends with `no_sources` once the quota is used up. A second key prevents
that.

**A model that is no longer served.** Readiness becomes `degraded`, and runs fail with `provider_unavailable`. Set
`GROQ_MODEL` to a model that the provider still offers.

**Backup.** All state is in the database. For SQLite it is the file in `DATABASE_URL`, for Postgres use the tools of its
host.

**Costs.** The default configuration uses free plans only and has nothing that can send a bill.

### Logs

Everything goes to the error output. `LOG_FORMAT=json` gives each line the fields `time`, `level`, `logger` and
`message`, and `run_id`, `request_id` and `exception` where they apply. Four messages have more fields:

| `message` | Further fields |
| --- | --- |
| `HTTP request` | `method`, `route`, `status`, `seconds` |
| `model request` | `to` (provider and model), `purpose`, `outcome`, `seconds`, `prompt_tokens`, `completion_tokens` |
| `search request` | `to` (provider), `outcome`, `seconds` |
| `page request` | `to` (host), `outcome`, `seconds` |

- `outcome` is `ok` or the name of the error. Each retry of a model request is a line of its own.
- `request_id` is the number that a visitor sees in an error message. `run_id` has the first 8 characters of the id of a
  run, which are enough to find its lines and too few to open it.
- Requests for the website and health checks are logged only if they fail or with `LOG_LEVEL=DEBUG`.
- Addresses of visitors, topics, search queries, keys and the text of pages and reports are not logged. Only the
  traceback of an unexpected error can contain what the code was working on.

## The public demo

<https://multi-agent-research-team-aasz.onrender.com> runs from `render.yaml` on a free Render service in Frankfurt with a
free Neon database in the same region.
