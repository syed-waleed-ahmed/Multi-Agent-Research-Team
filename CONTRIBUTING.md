# Contributing

Bug reports, ideas and pull requests are welcome. This page explains how to set up the project, run the checks and
propose a change. Everybody who takes part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

Found a weakness in the security? Do not open an issue; follow [SECURITY.md](SECURITY.md).

## Report a bug or suggest a feature

Open an [issue](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/issues/new/choose); the forms ask for
what is needed. For a bug that is above all the topic and depth of the run, the steps, and the log with `--verbose` or
the request id from the error message. Remove keys and addresses of databases first.

Talk about a larger change in an issue before you write it. [docs/ROADMAP.md](docs/ROADMAP.md) lists ideas and what was
decided against.

## Set up

You need Python 3.10 or newer and, for the website, Node.js 22.22 or newer.

```bash
git clone https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team.git
cd Multi-Agent-Research-Team
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

```bash
cd frontend
npm ci
npx playwright install chromium  # only for the browser tests
```

The tests need no keys. To start real runs, copy `.env.example` to `.env` and enter `GROQ_API_KEY` and `SERPER_API_KEY`.

For work on the website, start the server and the development server of Vite in two terminals:

```bash
research-team-web                # API on http://localhost:8000
make frontend-dev                # website with hot reload, sends /api to port 8000
```

Without `make`, run `npm run dev` in `frontend/` with `API_PROXY_TARGET=http://127.0.0.1:8000`. The default target is
the test server on port 8765, which has scripted answers and needs no keys. Start it with `python tests/e2e/server.py`.

## Run the checks

A pull request has to pass these checks. CI runs them on Python 3.12 with the versions of `uv.lock`, and on 3.10 and
3.11 with the newest releases of the dependencies.

| Area | Command | In short |
| --- | --- | --- |
| Python | `ruff check .` | `make check` runs all four |
| | `ruff format --check .` | |
| | `mypy` | |
| | `pytest` | |
| Website, in `frontend/` | `npm run lint` | `make frontend-check` runs all four |
| | `npm run typecheck` | |
| | `npm run test` | |
| | `npm run build` | |
| Browser tests, in `frontend/` | `npm run test:e2e` | They need the build; `make e2e` does both |

`ruff format .` formats the code. Run one test file with `pytest tests/test_report.py`, or one test with `-k` and a part
of its name.

The browser tests start the server with the command `python`. If that is not the Python of your virtual environment, set
`E2E_PYTHON`, for example to `../.venv/Scripts/python` on Windows. They also check every page with the rules of
[axe](https://github.com/dequelabs/axe-core) for WCAG 2.1, levels A and AA, in both themes and in two widths.

`npm run screenshots` in `frontend/` makes the pictures in `docs/screenshots/` with the same test server.

CI also runs `tests/test_postgres.py` against Postgres 16, audits the dependencies and builds the Docker image. An
action in a workflow has to be pinned to a full commit SHA. To run the Postgres tests, set `TEST_DATABASE_URL` to an
empty database.

### How the tests work

No test uses the network. The engine runs with scripted model answers, search results and pages
(`tests/test_pipeline.py`), the web layer with a database in memory (`tests/web_helpers.py`), and the browser tests with
the real application in the same scripted world (`tests/e2e/server.py`). `tests/test_hostile_pages.py` starts a local
server that misbehaves, and `tests/test_web_security.py` checks that a link alone changes nothing. It goes through every
route of the API that writes, so a new one is covered without a change. Code that calls an outside service has to accept
a replacement for the tests.

A change to a prompt or a check can pass every test and still make reports worse.
[docs/EVALUATION.md](docs/EVALUATION.md) explains how to measure that. `tests/test_prompts.py` fails when a prompt
changes, so that this does not happen unnoticed.

`python -m tests.load` measures how the server copes with many visitors. It starts the real server with an engine that
asks nobody anything, and prints waiting times, processor time and memory. `--followers` sets how many people watch a
run.

## Rules for the code

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the map of the modules, and
[docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) the reasons.

- **Models return numbers, code copies.** A model never writes a quote or a link and never decides what happens next. No
  text of a model may become an address that is opened.
- **Imports go one way**, from `web` to the engine and never back.
- **Progress is real.** An event is sent when something happened. There is no simulated progress and no placeholder
  feature.
- **Everything that uses quota is bounded.** Model requests and searches have a limit that the operator can set or that
  the depth gives.
- **The log says nothing about content.** Use `log_event(log, level, "message", name=value)`, and never log a topic, a
  query, text of a page or a model, a key or the whole id of a run.
- Python and TypeScript are fully typed.
- Every change of behaviour comes with a test.
- Documentation describes the current state. What changed belongs in [CHANGELOG.md](CHANGELOG.md).

### Changes to the dependencies

`pyproject.toml` has the lower limits for everybody who installs the package, and `uv.lock` the exact versions of the
Docker image. Run [`uv lock`](https://docs.astral.sh/uv/concepts/projects/sync/) after a change of `pyproject.toml`; CI
fails if the two do not fit together.

### Changes to the database

Edit `src/research_team/web/models.py` and create a migration:

```bash
alembic revision --autogenerate -m "describe the change"
```

Check the new file in `src/research_team/web/migrations/versions/`. It has to work on SQLite and Postgres. The server
applies migrations when it starts.

## Open a pull request

1. Create a branch from `main`.
2. Make the change with its tests and its documentation. Add a line under `[Unreleased]` in `CHANGELOG.md` if users or
   operators notice it.
3. Run the checks.
4. Describe what the change does and why. Keep the title short and in the imperative, for example "Add a limit for open
   streams".

One pull request should contain one change. Your contribution is published under the [MIT licence](LICENSE) of the
project.
