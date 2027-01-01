# Deployment

The application ships as **one Docker image** that serves both the website and
its API. The reference deployment is **Render Free** (web service) with an
optional **Neon Free** Postgres database. See
[FREE_TIER_INFRASTRUCTURE.md](FREE_TIER_INFRASTRUCTURE.md) for the verified
limits of each provider.

```mermaid
flowchart LR
  browser[Browser] -->|HTTPS| render
  subgraph render["Render Free web service (Docker)"]
    site["React website (static files)"]
    api["FastAPI /api/... (+ SSE progress stream)"]
    runner["Job runner (thread pool)"]
  end
  runner --> groq["Groq (LLM)"]
  runner --> search["Serper / Tavily (search)"]
  runner --> pages["Pages that the search returned"]
  runner --> db[("DATABASE_URL: Neon Postgres (persistent)<br/>or SQLite on the container disk (ephemeral)")]
```

## What you need (all free, no credit card)

| Account | Used for | Get it at |
| --- | --- | --- |
| GitHub | Source + CI | <https://github.com> |
| Render | Hosting | <https://render.com> (sign in with GitHub) |
| Groq | LLM API key | <https://console.groq.com/keys> |
| Serper | Search API key | <https://serper.dev> |
| Neon *(optional, recommended)* | Persistent Postgres | <https://neon.tech> |
| Tavily *(optional)* | Fallback search | <https://tavily.com> |

## Deploy to Render

The repository contains a Render Blueprint, [`render.yaml`](../render.yaml), which
defines one Free Docker web service with conservative limits.

1. Push this repository to GitHub (the `main` branch).
2. In Render: **New → Blueprint**, select the repository, confirm `render.yaml`.
3. When prompted, enter the secret values:
   * `GROQ_API_KEY`, `SERPER_API_KEY` (required)
   * `DATABASE_URL` (optional, see [the next section](#add-persistent-storage-with-neon);
     leave empty to use ephemeral SQLite)
   * `TAVILY_API_KEY` (optional)
4. Apply. Render builds the image (the frontend is compiled and the Python
   package installed) and starts the service. Health check path: `/api/health`.
5. Your site is live at `https://<service-name>.onrender.com`.

`IP_HASH_SALT` is generated automatically. Change limits later under
**Environment** in the Render dashboard; [`.env.example`](../.env.example) lists
every option.

## Add persistent storage with Neon

Recommended: without it, results live in SQLite on Render's ephemeral disk and
disappear whenever the instance restarts or spins down (the website warns users
about this and encourages downloads).

1. Create a free Neon project; copy the **connection string** (it looks like
   `postgresql://user:password@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`).
2. Set it as `DATABASE_URL` on the Render service and redeploy.
3. Tables are created automatically at startup (Alembic migrations).
   `GET /api/health/ready` then reports `database: postgresql (persistent)`.

## Verify the deployment

Run these against your URL (replace `$APP`):

```bash
APP=https://your-service.onrender.com
curl -s $APP/api/health                 # {"status":"ok","version":"2.3.0"}
curl -s $APP/api/health/ready | jq      # database, configuration, job_runner, llm, search
curl -s $APP/api/v1/meta | jq .models   # models offered to visitors
```

Then in a browser:

1. Open the site; the landing page loads (first visit after idle may take ~1 minute).
2. Start a research run with depth **quick**; watch the agents work.
3. Open the report, follow a citation to the page, look at the Evidence tab; download Markdown.
4. Check the browser console for errors.
5. Try a second identical request: it is served instantly from the result cache.

`/api/health/ready` returning `"degraded"` means a non-critical check failed —
most often that the configured `GROQ_MODEL` is not served by Groq any more.

### Client IP behind Render's proxy

Per-visitor quotas need the real client IP. Render runs behind Cloudflare, and
on the live deployment the last `X-Forwarded-For` hop was an internal Render
proxy address that **changed between requests** (so quotas keyed on it did not
work), while the left-most entry is whatever the client sent. The blueprint
therefore sets `CLIENT_IP_HEADERS=CF-Connecting-IP` — a header Cloudflare
overwrites on every request — with `TRUSTED_PROXY_HOPS=1` only as a fallback.
`True-Client-IP` is deliberately not trusted: Cloudflare only sets it when a
zone enables it, and otherwise a client could supply its own.

**Verify after deploying:** start one run, then `GET $APP/api/v1/usage` a few
times; `jobs_today` must stay at 1. Sending a forged `CF-Connecting-IP` header
must not change the count (Cloudflare replaces it). On other hosts, configure
only headers your own edge proxy guarantees to overwrite.

## Run the container locally or on another host

```bash
docker build -t multi-agent-research-team .
docker run --rm -p 8000:8000 --env-file .env multi-agent-research-team
# open http://localhost:8000
```

Mount a volume for durable SQLite: `-v "$PWD/data:/app/data"`.

## Run without Docker

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[web]"
cp .env.example .env                                 # add your keys
(cd frontend && npm ci && npm run build)             # build the website
research-team-web                                    # http://localhost:8000
```

For frontend development with hot reload, run `research-team-web` and, in a
second terminal, `make frontend-dev` (Vite proxies `/api` to port 8000). Without
`make`, set `API_PROXY_TARGET=http://127.0.0.1:8000` and run `npm run dev` in
`frontend/`; the default proxy target is the end-to-end test server on port 8765.

## Split hosting

Optional. To serve the static site from a CDN (e.g. Cloudflare Pages) while the API stays
on Render:

1. Build the frontend with `VITE_API_BASE_URL=https://your-service.onrender.com`.
2. Set `CORS_ORIGINS=https://your-site.pages.dev` on the API (explicit origins only;
   `*` is rejected).
3. If the static host sends its own Content-Security-Policy, add the API origin
   to `connect-src` (the app's default policy only allows same-origin requests).

This removes the cold-start delay for the landing page, but the first research
request still waits for the API to wake up.

## Operating notes

* **Zero-downtime deploys.** Render keeps the old instance for 60 s after
  switching traffic, then sends SIGTERM and kills it 30 s later (this delay
  cannot be changed on the Free plan). The old instance starts no new jobs,
  closes open connections after `GRACEFUL_SHUTDOWN_SECONDS` (5; event streams
  reconnect to the new instance), lets running jobs finish for up to
  `SHUTDOWN_DRAIN_SECONDS` (20), and keeps heartbeating them so the new
  instance does not treat them as orphaned. A running job therefore gets about
  80 s to complete after a deploy starts.
  Queued jobs are picked up by the new instance. Only a job that outlives the
  drain window is stopped; the new instance continues it where it was, at most three times
  (requires the shared Postgres database; with ephemeral SQLite each instance has its own data).
* **Rate limits.** Groq's free tier allows 8,000 tokens per minute per model. A
  run uses two models with separate budgets: the configured one selects evidence and
  writes, and `openai/gpt-oss-20b` plans and checks. The engine reads the quota headers
  and waits before a request that would not fit. If a limit is hit anyway, a request
  waits for up to `RATE_LIMIT_MAX_WAIT_SECONDS` and then goes to the next entry of
  `LLM_FALLBACK_PROVIDERS`. If the provider asks for a longer wait, as after a used-up
  daily quota, the next model takes over at once; without one the run fails and the
  message names the wait.
* **Retention.** Finished jobs are deleted after `JOB_RETENTION_DAYS` (default 7), and after
  `WORKSPACE_RETENTION_DAYS` (default 90) if they belong to a workspace. Pinned runs stay. A
  workspace that nobody opens for `WORKSPACE_IDLE_DAYS` (default 180) is deleted with all it holds.
* **Logs.** The application log goes to stderr and the access log to stdout; Render
  shows both. Client IPs are never logged or stored, only salted hashes.
* **Model retirement.** If Groq retires the configured model, readiness turns
  `degraded` and runs fail with `provider_unavailable`; set `GROQ_MODEL` to a
  current model (see `GET /api/v1/meta` and the Groq console).
* **Search.** With one search key, a used-up search quota ends every run with
  `no_sources`. A free `TAVILY_API_KEY` next to `SERPER_API_KEY` gives the runs a
  second provider, which is asked when the first one fails or finds nothing.
* **Costs.** None by default. Render suspends (rather than bills) Free services
  that exceed their allowance when no payment method is on file.

## Deployment status of this repository

**Live:** <https://multi-agent-research-team-aasz.onrender.com> — Render Free
(Frankfurt) with a Neon Free Postgres database (Frankfurt), deployed from
`render.yaml`. Verified on 2026-11-16:

* `/api/health` and `/api/health/ready` (database `postgresql (persistent)`,
  Groq reachable with `openai/gpt-oss-120b` available, search configured).
* Security headers on every response (CSP, HSTS, `X-Frame-Options`, request ids).
* A real research run through the website: three agents completed, a free-tier
  rate limit was waited out automatically, and the report rendered with its
  citation check, sources, notes, code and methodology; Markdown and JSON
  downloads; no browser console errors; light and dark themes.
* Per-visitor quotas stay stable across requests, and forged client-IP headers
  do not change a visitor's identity (Cloudflare rejects a forged
  `CF-Connecting-IP` outright).

Mobile layouts are verified by the Playwright end-to-end suite (360 px, no
horizontal scrolling) rather than on the live site.
