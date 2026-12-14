# CLAUDE.md

Guidance for AI coding agents working in this repository. Read the doc for the area you touch:
[README](README.md), [CONTRIBUTING](CONTRIBUTING.md), [ARCHITECTURE](ARCHITECTURE.md),
[design decisions](IMPLEMENTATION_PLAN.md), [deployment](DEPLOYMENT.md), [security](SECURITY.md),
[API reference](docs/API.md).

## What this is

An open-source research platform: a topic goes in, three CrewAI agents (Research, Coding, Manager) run as a staged
pipeline, and a cited Markdown report comes out. The engine is the Python package `research_team` (CrewAI + LiteLLM,
default provider Groq, search through Serper with a Tavily fallback). It ships as a CLI, as a FastAPI web app with a
React frontend in `frontend/`, and as one Docker image on Render Free (live demo URL in the README).

## Environment

Python 3.11 virtualenv in `.venv/`, made with uv:

    uv venv --seed --python 3.11 .venv
    uv pip install --python .venv/Scripts/python.exe -e ".[dev]"

(the dev extra includes the web extra.) Run tools through the venv, not a global Python.

Frontend: Node 22.22 or newer (`engines` in `frontend/package.json`; CI uses Node 22), npm with
`frontend/package-lock.json`, so `npm ci` in `frontend/`. Playwright needs `npx playwright install chromium` once.

## Commands

Backend, from the repository root (the Makefile calls bare `pytest` and `ruff`, so use these on Windows):

```bash
.venv/Scripts/python -m pytest                          # whole suite, no network or API keys
.venv/Scripts/python -m pytest tests/test_report.py -k citation   # a subset
.venv/Scripts/python -m ruff check .                    # lint
.venv/Scripts/python -m ruff format --check .           # CI checks format; run `ruff format .` to apply
.venv/Scripts/python -m mypy                            # checks src/ only (configured in pyproject)
.venv/Scripts/research-team-web                         # API plus built site on :8000
.venv/Scripts/multi-agent-research-team --topic "..."   # CLI; also `python -m research_team`
```

Frontend, in `frontend/`:

```bash
npm run lint && npm run typecheck && npm run test && npm run build
npm run dev           # Vite; proxies /api to API_PROXY_TARGET (default 127.0.0.1:8765, the E2E server)
npm run test:e2e      # Playwright (chromium) against tests/e2e/server.py; build first
```

For `npm run dev` against the real API, run `research-team-web` and set `API_PROXY_TARGET=http://127.0.0.1:8000`.
For E2E on Windows set `E2E_PYTHON=../.venv/Scripts/python` so Playwright starts its test server with the venv.

CI (`.github/workflows/ci.yml`) enforces: ruff check and format check, mypy and pytest with coverage on Python 3.10,
3.11 and 3.12; `tests/test_postgres.py` against Postgres 16; frontend lint, typecheck, Vitest and build; Playwright
E2E; pip-audit and `npm audit --omit=dev --audit-level=high`; a Docker build with a health smoke test.

## Architecture in brief

- One engine entry point, `run_research_workflow(topic, config, options)` in `src/research_team/crew.py`. The CLI
  (`cli.py`) and the web app are thin layers over it. `crew.py` runs the stages one task at a time instead of
  `crew.kickoff()`, which is what allows per-call retries, per-stage provider fallback, progress events and
  cancellation (decision D3 in `IMPLEMENTATION_PLAN.md`).
- Dependency direction: `web` -> `crew` -> `agents`/`tasks`/`providers`/`search`/`report` ->
  `config`/`progress`/`exceptions`. The engine never imports `web`; lower layers never import higher ones.
- `providers.py` holds the provider registry and `CallGuard` (retries with backoff, jitter and `Retry-After`).
  `search.py` is the project's own search tool and source collector. `report.py` checks report links against the
  URLs actually retrieved, syntax-checks Python blocks (never runs them) and writes the methodology.
  `compat.py` holds guarded upstream workarounds.
- `src/research_team/web/`: `app.py` (app factory, static hosting), `middleware.py` (security headers, size limits),
  `routes.py` (`/api/v1`, SSE events), `jobs.py` (bounded thread pool, restart recovery), `repository.py`,
  `models.py`, `db.py`, `settings.py` (web env vars and abuse limits), migrations in `web/migrations/versions/`.
- Config: `AppConfig.from_env` in `config.py` for the engine, `web/settings.py` for the server, both from environment
  variables or `.env` (real environment wins). Variable names are listed in `.env.example`.
- The web server serves the built frontend from `frontend/dist`: `web/settings.py` looks at `FRONTEND_DIST`, then
  `frontend/dist` next to the source checkout, then `./frontend/dist`, and only counts a folder that has an
  `index.html`. Without a build, `/` returns a JSON note ("Frontend not built") and the API still works. Unknown
  non-`api/` paths fall back to `index.html` (single-page app).
- Tests: `tests/web_helpers.py` and `tests/conftest.py` (scripted `litellm.completion`, in-memory SQLite, injected
  fake runner); `tests/e2e/server.py` is the deterministic fake engine behind the Playwright tests and never ships.

## Conventions

- Python code stays compatible with 3.10 (ruff `target-version` and mypy `python_version` are `py310`, and CI
  covers 3.10 to 3.12), even though the local venv is 3.11. Fully type-annotate functions.
- Import CrewAI and LiteLLM lazily inside functions, so the CLI starts fast and the core stays unit-testable.
- Progress shown to users must come from real engine events: no simulated progress, fake data or placeholder
  features. Anything that spends a free quota (model calls, searches) stays bounded and configurable.
- Isolate new external calls behind a factory or injectable dependency so tests can stub them. Add or update tests
  with every behaviour change.
- Schema changes need an Alembic migration (`.venv/Scripts/python -m alembic revision --autogenerate -m "..."`,
  configured by `alembic.ini`). Review the generated file; migrations run automatically at web app startup.
- The version lives only in `research_team.__version__` (`src/research_team/__init__.py`); `pyproject.toml` reads it.
- Record notable changes in `CHANGELOG.md` under `[Unreleased]` (Keep a Changelog). Commit subjects are short and
  imperative; recent history also uses `docs:`, `ci:` and `chore(deps):` prefixes.
- Workflows pin every action to a full commit SHA with a `# vX.Y.Z` comment, which Dependabot updates, and check
  out with `persist-credentials: false`. Keep both when adding a step.

## Gotchas

- **mypy skips `crewai`, `litellm` and `numpy`** (`follow_imports = "skip"` in `pyproject.toml`): their stubs use the
  PEP 695 `type` statement, which breaks the 3.10 target. Do not remove the overrides to "get more checking".
- **Secure installs use constraints**: the Docker image and the CI audit run
  `pip install -c constraints/security.txt ".[web]"`. The floors need Python 3.11 or newer and are marked so; do not
  loosen them. The pip-audit step ignores four chromadb advisories on purpose (reasons in `ci.yml`, `SECURITY.md`).
- **`tests/test_postgres.py` is skipped** unless `TEST_DATABASE_URL` points at a disposable PostgreSQL. Run it before
  touching migrations or repository queries.
- **`--strict-markers` is on** and no custom markers are registered, so a new `@pytest.mark.<name>` fails collection
  until it is added under `[tool.pytest.ini_options]`.
- **`clean_env` in `tests/conftest.py`** deletes the env vars in its `ENV_VARS` and stubs `load_dotenv`; add a new
  engine setting there, or a developer's `.env` can leak into tests.
- **Behind a proxy**, per-visitor quotas depend on `CLIENT_IP_HEADERS` and `TRUSTED_PROXY_HOPS` naming a header the
  edge overwrites (Render sits behind Cloudflare, so `CF-Connecting-IP`); a wrong choice keys quotas on a changing
  proxy hop. IPs are stored only as salted hashes (`IP_HASH_SALT`). See `DEPLOYMENT.md`, "Client IP behind Render".
- **Secrets** (`GROQ_API_KEY`, `SERPER_API_KEY`, provider keys) come from `.env` or the host, never the repo. `.env`
  is gitignored; do not read or print it.

## Knowledge graph

`graphify-out/` holds a locally generated graphify knowledge graph of this repository; it is gitignored.

- For architecture questions, read `graphify-out/GRAPH_REPORT.md` (most connected nodes and communities) before
  opening many files. Leave the folder out of searches and edits.
- After changing code, refresh it with `graphify update .` (AST only, no LLM calls).
