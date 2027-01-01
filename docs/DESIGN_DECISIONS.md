# Design decisions

Why the platform is built the way it is: each decision, the alternatives that were
considered and the reason for the choice. Decisions without a date were made for version
2.0 (November 2026). [ARCHITECTURE.md](ARCHITECTURE.md) describes the result, and
[CHANGELOG.md](../CHANGELOG.md) lists what changed in each version.

| # | Decision | Alternatives considered | Reason |
| --- | --- | --- | --- |
| D1 | **One container** serving FastAPI + the built React SPA | Separate frontend host + API host; microservices | Simplest deployable unit on a free tier; same-origin (no CORS); one URL. Split hosting remains possible. |
| D2 | **Render Free** as the reference host | Hugging Face Spaces, Fly.io, Railway, Koyeb, Cloud Run | HF Docker Spaces now need PRO (official docs). Render Free is Docker-capable, needs no card for Free instances, and suspends instead of billing. Constraints (512 MB, spin-down, ephemeral disk) drove D4–D6. |
| D3 | **Staged pipeline** (each task executed separately) instead of `crew.kickoff()` | Keep kickoff + outer retry | Enables per-call retries, per-stage provider fallback, real progress events, cancellation between steps. |
| D4 | **Per-call retries** in a `CallGuard` (backoff + jitter + `Retry-After`), agents set to `max_retry_limit=0`, guard "trips" after a terminal error | LiteLLM `num_retries`; CrewAI retries | Only the failed request is retried; nothing else re-runs; CrewAI's internal re-invocations cannot hammer an exhausted provider. |
| D5 | **Jobs persisted before execution**, bounded thread pool, restart recovery | Celery/RQ + Redis; FastAPI `BackgroundTasks` | No extra service to host; survives restarts with a persistent DB; `BackgroundTasks` is in-memory only. A separate worker is the documented upgrade path. |
| D6 | **SQLite by default, Postgres via `DATABASE_URL`** (Neon Free recommended), SQLAlchemy 2 + Alembic | Postgres-only; Redis | Zero-setup locally; durable free option in production; migrations from day one. `pg8000` (BSD) instead of LGPL psycopg. |
| D7 | **SSE** for live progress (events stored in the DB, streamed by polling) | WebSockets; in-memory pub/sub | One-way stream suffices; works through proxies; resumable with `Last-Event-ID`; correct across restarts. |
| D8 | **Own search tool** (Serper → Tavily fallback) replacing `crewai_tools.SerperDevTool` | Keep crewai-tools | Records every real source, enforces a search budget, frames results as untrusted data, no arbitrary URL fetching (SSRF), drops a heavy dependency. |
| D9 | **Provider abstraction over LiteLLM** (`is_litellm=True` for all) | CrewAI native SDK providers | One code path for Groq/Gemini/OpenRouter/OpenAI-compatible/Ollama without extra SDKs; explicit credentials. |
| D10 | **Citation check + factual methodology** generated from engine data | Trust model output | The system must not claim verification it did not do. |
| D11 | **Capability URLs + owner token** for jobs; no user accounts | OAuth / email login | No paid auth service; anonymous use with quotas; sharing a result is sharing a link. |
| D12 | **Default model `openai/gpt-oss-120b`**, `reasoning_effort=low`, larger output budget for synthesis | Smaller model | Strongest model Groq serves; budgets tuned to the measured 8K TPM free limit. |
| D13 | **Claim check in the CLI and the evaluation only** (2026-12-23) | Run it in the web app after every report | It opens pages found in search results, which the server promises never to do, and its model requests would come out of the demo's 100 per day. |
| D14 | **Evaluation outside the package** (`evals/`), with a single agent as the baseline (2026-12-23) | Score only the pipeline; use a hosted evaluation service | Three agents cost more tokens than one, so they have to show that they are worth it. The first run did not show it ([results](EVALUATION.md#results), 2026-12-25). Results are files in the repository that anyone can produce again. |
| D15 | **No report without sources**, and the reference list is code's work (2027-01-01) | Let the agents continue from memory and mark it; keep the model's own list and check its links | A reader cannot tell a report from memory from a researched one, and a correct address says nothing about an invented title next to it. |
