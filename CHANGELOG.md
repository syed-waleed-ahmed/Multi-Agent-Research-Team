# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic
Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Research can be kept, continued and shaped without an account. The website is new, and a run can also search for papers.

### Added

- **Workspaces.** A random key, made in the browser, opens the runs, projects and settings that belong to it, and the
  server stores only its hash. Runs in a workspace stay for 90 days, and pinned runs do not expire. Everything can be
  deleted at once. A workspace that nobody opens for 180 days is deleted with its runs.
- **A new website for the workspace**, with pages for runs, projects, sources, comparison, analytics, the team and
  settings. Next to a report, the evidence inspector shows the quotes and the verdict of the selected statement. The key
  can be saved as a recovery file. Runs from the list that the browser kept until now are moved into the workspace if
  their token is known.
- **Further questions for a finished run** (`continues` in `POST /api/v1/research`). A new run keeps the findings of the
  earlier one, researches only the new questions, and writes and checks one report from both. The earlier report does
  not change.
- **Papers.** With a free `OPENALEX_API_KEY`, a run also searches OpenAlex if its plan asks for papers (`papers`).
  Papers are read in addition to the web pages, and a failed search for papers does not affect the run.
- **PubMed.** Articles on PubMed and PubMed Central are read through the official interface of the NCBI. Before, they
  could not be read. An article that PubMed or OpenAlex marks as retracted is left out. `NCBI_API_KEY` is optional and
  only raises the rate limit.
- **Plan preview.** The plan can be seen and changed before a run (`POST /api/v1/plan`). `PLANS_PER_IP_PER_HOUR` and
  `PLANS_PER_DAY` limit it.
- **Team settings for a run:** notes for the Planner, the Researcher and the Writer, up to three own Researchers, a code
  example always or never, and sites to use or to leave out. The methodology of the report names them.
- **A memory for the runs of a workspace**, off by default (`memory` in the team settings). Each question is offered up
  to three confirmed findings of earlier runs in addition to the same web search. The report says on which day their
  pages were read. `MEMORY_DAYS` limits their age.
- Projects with an objective and default settings for their runs.
- A list of runs with search and filters. A run can be pinned, moved to a project and deleted.
- A run that failed or was cancelled can be resumed where it stopped, without repeating a model request, a search or a
  page (`POST /api/v1/research/{id}/resume`). Its duration, and that of each agent, adds up all parts.
- The sources of all runs in a workspace, with the reports that cite them, and figures about its runs, agents, models
  and checks. Costs are shown only if the operator enters prices (`MODEL_PRICES`).
- The cited pages as BibTeX (`GET /api/v1/research/{id}/download?format=bib`), with authors, journal, year and DOI where
  they are known.
- The evidence of a report names the website or the paper behind each statement (`origins`). It labels statements of the
  summary and the key findings that rest on a single one or only on forums and blogs (`labels`).
- The evidence also holds the sentences around each quote (`before`, `after`), the day on which a page was read
  (`accessed`), what is known about a paper (`paper`), and whether only its abstract was read (`abstract`). `asked_on`,
  `found_on` and `reused` mark what comes from an earlier run.
- `GET /api/v1/research/{id}/log`: all events of a run as JSON. The event types `findings` and `findings_reused` are
  new.
- `LOG_FORMAT=json` writes the log as JSON. Each request to a model, a search provider or a page has one line with its
  outcome and its time.
- `GET /api/health/ready` says how the last requests to the model, search and paper providers went (`services`).
- `MAX_EVENT_STREAMS` limits the open live views of all visitors together.
- `EPHEMERAL_DISK` tells the website whether results are lost with a restart. The Docker image sets it to `true`.
- A load test, `python -m tests.load`.
- New documents: a comparison with other research systems (`docs/LANDSCAPE.md`), a roadmap (`docs/ROADMAP.md`) and an
  index (`docs/README.md`).

### Changed

- A run that a restart of the server interrupts is resumed by itself, at most three times. Before, it failed with the
  error `interrupted`.
- Deleted and expired runs count against the quota of their day.
- The Render blueprint allows 10 runs a day instead of 20, because a run of the new engine uses more tokens.
- The Docker image installs the versions in `uv.lock`, which are the ones that CI tests. Before, it installed the newest
  ones on the day of the build.
- The live view of a run reads the database once for everybody who follows it.
- The default of `GEMINI_MODEL` is `gemini-3.5-flash-lite`.
- An installed package finds the `.env` file in the working directory.
- `GET /api/v1/research/{id}/status` accepts `X-Workspace-Key`.
- `--check-claims` and the evaluation read PubMed through the official interface too.
- `python -m evals generate` goes on in the middle of a report that the quota stopped. Before, it wrote that report again
  from the start. The file of a report names the models that took over for others (`model_changes`).
- All documents are rewritten, and the limits of the providers are those of 2 January 2027.

### Removed

- `requirements.txt`. `pyproject.toml` names the dependencies, and `uv.lock` holds their tested versions.

### Fixed

- The website no longer says that results are temporary whenever the server uses SQLite. `EPHEMERAL_DISK` decides.
- `CODE_OF_CONDUCT.md` holds the complete text of the Contributor Covenant 2.1.
- The evaluation grades the coverage of a report without the quotes in its links, which a reader does not see.
- A corrected statement is removed if it has a figure that its source does not show, or if it only repeats sentences of
  the page. Before, a quote of several sentences could stand in the report as a statement.

### Security

- The log no longer contains search words, the text of statements or whole run ids. A whole id is the link to a run.
- Many requests to `GET /api/health/ready` at the same time cause one request to the model provider and not one each.

## [3.0.0] - in preparation

The research engine is new. Before, the agents wrote from the excerpts of the search results. Now they read the pages,
and every statement is checked before the report is delivered.

### Added

- Five agents in a fixed order: a Planner, a Researcher, a Coder that works only when the plan asks for it, a Writer and
  a Fact-checker. The Writer sees findings with quotes and never a whole page.
- The Fact-checker compares every statement with the sentences it cites. A statement that does not hold is corrected
  once or removed, and one that could not be checked is marked in the report.
- Citations open the page at the quoted words, in browsers that support text fragments.
- A report ends with the questions that the pages did not answer. They come from the Researcher's notes.
- The evidence behind a report, as a tab in the web app and as `evidence` in the API. It holds each statement with its
  outcome, its quotes, what was changed and why, the planned questions, and what the pages did not answer.
- `GET /api/v1/meta` describes the agents (`agents`) and what each depth may use (`depth_limits`).
- The event types `stage_skipped`, `page_read` and `quota_wait`, the stage status `skipped` and the counter `pages`.
- The engine reads the quota headers of the provider and waits before a request that would not fit.
- Development topics for the evaluation (`evals/dev_topics.json`, `--set dev`). Prompts are tuned on them, so that the
  12 test topics stay unseen until the final measurement.
- `python -m evals report --against <run>` compares a run with earlier ones.

### Changed

- **The server opens web pages.** It reads pages that the search returned, through a reader that accepts only public
  addresses. Versions 1 and 2 never opened a page. [SECURITY.md](SECURITY.md) has the details.
- The stages of a run are `planning`, `research`, `coding`, `writing` and `checking`. Runs made with version 2 keep
  their stages and still open.
- The depth sets the number of questions and pages: 2 and 4 for `quick`, 4 and up to 10 for `standard`, 6 and up to 16
  for `deep`.
- On Groq a run uses two models. The configured one selects evidence and writes, and `openai/gpt-oss-20b` plans and
  checks.
- `--max-tokens` and `SYNTHESIS_MAX_TOKENS` limit only the report, by default to 5,000 tokens. `--timeout` limits a
  single model request.
- `run_research_workflow`, `ResearchOptions` and `ResearchResult` are in `research_team.workflow`. Importing them from
  `research_team` works as before.
- A failed run says whether the search found nothing, no page could be read, or the pages did not answer.
- Links to sources carry no tracking parameters such as `utm_source` and `srsltid`. Two addresses that differ only in
  them count as one page.

### Removed

- CrewAI and LiteLLM. The engine has its own client for OpenAI-compatible APIs. The installed app is much smaller and
  needs 74 MB of memory after its start instead of 346 MB.
- `--max-rpm`, `GROQ_MAX_TOKENS`, `MAX_RPM` and the factories `build_llm` and `build_search_tool`, which belonged to
  CrewAI. The variables are ignored.
- `constraints/security.txt`. The packages that it held back are no longer installed.

### Fixed

- A search that fails because of a lost connection or an error of the provider is sent once more.
- `--check-claims` reads a page as a visitor sees it. It leaves out hidden text, form menus and embedded frames, and it
  reads a sentence that is broken over several lines of the page source as one sentence.
- `--check-claims` gives up on a page that takes longer than 30 seconds.
- The message of a rejected request no longer adds that the problem is usually temporary.
- The activity list no longer counts waits for a rate limit as "retry 4 of 3".

### Security

- Links, images and HTML that a model writes, or that stand in the title of a page, can no longer be clicked in a
  report, also if they are written in unusual Markdown. Only the links that code builds from the sources work.
- A page cannot stop the server with text that is slow to take apart, with compressed data that unpacks to gigabytes, or
  by sending slowly.
- Invisible characters are removed from pages, from the input of visitors and from the answers of models.
- IPv6 addresses that carry a private address are refused.
- `--check-claims` no longer sends the request for one site over the connection of another site at the same address.
- All addresses of an IPv6 /64 network count as one visitor, so a new address brings no new quota.

## [2.3.0] - 2027-01-01

### Added

- `GET /api/v1/usage` reports the hourly limit too: `jobs_this_hour` and `jobs_per_ip_per_hour`.

### Changed

- A run that finds no web source ends with the error `no_sources` and says whether the search failed or found nothing.
  Such a run used to produce a report from the model's memory.
- Code builds the reference list of a report from the links in its text and the titles in the search results. Before,
  the model wrote this list, and in one report of the evaluation it invented the title of a paper.
- The citation check in the web app says that it does not check whether a page supports the statement next to its link,
  and it is no longer green when every link was retrieved.
- "Runs left" counts every limit that applies: the hour, the day and the whole instance. Before, it showed only the day.
- The model list of the web app no longer offers `qwen/qwen3.8-27b` by default: its 1,000 output tokens a minute on
  Groq's free tier are too few for a report. `ALLOWED_MODELS` can still name it.

### Fixed

- When a search provider finds nothing, the next one is asked. Before, the search ended there.
- The page of a run no longer crashes on a status, stage, depth or report style it does not know, and a rendering error
  stays inside its part of the page.
- Two open tabs no longer overwrite each other's list of recent research. With the list, the tokens that cancel a run
  were lost too.
- Removing a run from the list can be undone. The removal also discards the token that cancels the run.
- The page of a run and the quota keep trying while a sleeping server wakes up, instead of showing an error.
- With a keyboard or a screen reader, the focus ring of text fields is fully visible. The focus moves to the first field
  that needs a correction, and to the new page after a navigation.
- A report printed from the dark theme uses readable status colours.
- A visitor who leaves before a progress stream starts frees the place of that stream. Before, each such visit used up
  one of the visitor's places until the server restarted.

### Security

- The frontend's `minimatch` override floor is 11.0.25, so every 11.x copy resolves outside GHSA-p9q2-3w37-w9wr and
  GHSA-69rp-mmxg-f33g. Only development tools use it.

## [2.2.1] - 2026-12-25

The results of the evaluation are published, and malformed answers from a model or a search provider no longer end a
run.

### Added

- The results of the evaluation, in `docs/EVALUATION.md`, with every report and verdict in
  `evals/results/gpt-oss-120b/`. On 12 topics it found no advantage of three agents over a single one.

### Changed

- `python -m evals score` keeps the judge's answers when the quota stops it in the middle of a report, and goes on from
  there the next time.
- The tables of `python -m evals report` give model requests and searches per report with one decimal.

### Fixed

- A search provider that answers with something other than a list of results counts as failed, so the next provider is
  asked. Before, such an answer ended in an error, and the second provider was never tried.
- A finished report is no longer lost when the model, asked for the missing citations, writes a number such as "²". The
  claim check reads such an answer as no verdict instead of stopping.
- `--check-claims` leaves an interval such as [0, 1] in its sentence, and no longer takes it for a citation of source 1.

## [2.2.0] - 2026-12-25

Reports keep the links to their sources, and the statements in them can be checked against the cited pages. The
evaluation in `evals/` was still running at this release; its results came with 2.2.1.

### Added

- `--check-claims` in the CLI reads the pages a report cites and names the statements they do not support.
  `--check-model` picks the model that judges them. The web app does not do this: its server never opens addresses found
  in search results.
- An evaluation of the reports in `evals/`: 12 topics with 70 points taken from primary sources, scores for coverage and
  citation support, and a single agent with the same model and search budget as the baseline. `docs/EVALUATION.md`
  describes the method and its limits.

### Changed

- The agents cite a source by its number, such as `[3]`, and the app turns the number into the link. Before, the model
  had to copy every address itself.
- A search result keeps one number for the whole run, so that a citation such as `【3】` always means the same source.
- `ARCHITECTURE.md`, `DEPLOYMENT.md` and `FREE_TIER_INFRASTRUCTURE.md` are in `docs/`. `IMPLEMENTATION_PLAN.md` is now
  `docs/DESIGN_DECISIONS.md` and holds only the decisions and their reasons.

### Fixed

- Reports no longer lose citations. The default model often cites a search result as `【3†url】`, and the app deleted
  these marks, which left statements without a source. They now become links to that result; only marks that match no
  result are removed. A link that an agent puts inside such a mark, as in `【[3](url)】`, stays a link and loses the
  brackets.
- A report no longer comes back without any links when sources were found. If its text cites none of them, the app asks
  the model once more which source each statement came from and adds those links; the text itself does not change. If
  that does not help either, the methodology says that the report links to no source.
- The report view no longer shows a source number twice, as in `[2]²`, when the link's text is that number.
- A request to a hosted model ends after 90 seconds, or after `REQUEST_TIMEOUT` if it is set. Before, a request without
  an answer could hold up a run past its time limit.
- The claim check assigns a citation that follows a full stop, as in `A is faster. [1] B is smaller.`, to the sentence
  before it. Before, it counted for the next sentence.
- Links with parentheses, such as `https://en.wikipedia.org/wiki/Raft_(algorithm)`, are read to their end. Before, the
  citation check reported them as missing from the search results, and the claim check opened the wrong page.
- The claim check finds quotes in Cyrillic, Chinese, Japanese and other scripts, and reads pages whose host name has
  letters such as `ü`. A malformed answer from a cited page no longer stops the check.
- The CLI prints and saves the report before it checks the claims, so a check that fails or is interrupted cannot cost
  the report. A report that cannot be saved is still printed, and the exit code is `1`.
- `--quiet` prints the report exactly as it is. Before, tabs became spaces, and text such as `:100:` became an emoji.
- A topic or an error message with square brackets, such as `[/etc/hosts]`, no longer stops the CLI.
- HTML and type names in a topic, such as `<dialog>` or `List<User>`, reach the agents. Only text that looks like a
  delimiter of the prompt is removed, now also when it is nested or has attributes.
- The syntax check no longer counts a Python block in a list as broken because of the list's indentation.
- A search result that is one of Google's redirect links (`https://www.google.com/goto?url=…`) is replaced by the
  address of its page. Reports cited these long links, which carry a session number and do not name the source.
- Chinese and Japanese words in `【…】` stay in the report. Before, they were deleted like an empty citation mark.
- A run no longer waits a full minute when the model provider asks for a longer wait than `RATE_LIMIT_MAX_WAIT_SECONDS`,
  as after a used-up daily quota. It moves to the next fallback provider at once, or fails with a message that names the
  provider's wait. The app no longer says that a minute is enough.
- An interval in a report, such as `[0, 1]`, no longer sends the citations to the wrong sources. Before, it counted as a
  citation of source 0, so the report's own reference list was ignored. `on a scale of [1, 5]` does not become two
  source links either, and a citation right after an interval keeps its link.
- A run that the visitor cancels while an agent works ends with the event `run_cancelled` instead of `run_failed`, and
  the activity log no longer shows it as a failure. A run cancelled just before a server restart is recorded as
  cancelled, not as interrupted.
- A research job that could not start because the database was unreachable for a moment is picked up again within about
  30 seconds. Before, it stayed in the queue until the server restarted.
- `LLM_FALLBACK_PROVIDERS` keeps the case of a model name, as in `openai_compatible:Qwen/Qwen3-8B`. Before, it turned
  the name into lower case, and a provider that distinguishes the two did not find the model.
- A topic or a search query with square brackets, such as `[/etc/hosts]`, no longer ends a run with an error. Before,
  the log took the brackets for formatting.
- After a crash of the server, the activity log of a run that it interrupted ends with `run_failed`, like that of any
  other failed run. Before, only the status of the run said so.
- A progress stream with an impossible `Last-Event-ID` or `after` value starts normally. Before, a very long number
  ended the request with an error, and each one took a place of that visitor's open streams until the server restarted.
- A request body over the size limit that is sent without a `Content-Length` is answered with `413`
  (`payload_too_large`). Before, it got a `400` about a body that could not be parsed.
- Every answer of the web app carries the request ID and the security headers, as documented. Before, they were missing
  when a request was refused (`413`, `429`) and after an unexpected error (`500`), whose message then named no request
  ID to look up in the log.
- The web app no longer answers every page with an error when `FRONTEND_DIST` names a folder without a built frontend.
  It looks at the usual places next, and without a build it says so at `/`.
- `research-team-web` reads `HOST`, `PORT`, `FORWARDED_ALLOW_IPS`, `GRACEFUL_SHUTDOWN_SECONDS` and `ACCESS_LOG` from
  `.env` too, as `.env.example` says. An empty value counts as not set, instead of ending the start with an error or
  switching the access log off, and `ACCESS_LOG=on` works like `true`.
- `SEARCH_PROVIDERS` without a provider that has an API key is reported at the start. Before, every run failed, and the
  CLI ended with a traceback.
- A cancel request that arrives in the moment a run starts is no longer lost. Before, the run went on to its end while
  the page said that it was being cancelled.
- The OpenAPI document describes error answers with the envelope they really have. Before, it gave FastAPI's own schema
  for 422 and none for the others.
- The page title says "Research not found" only when the job is gone, not when the server could not be reached.
- The web server's access log leaves out the address of the client. `SECURITY.md` says that addresses are never logged,
  but before, every line began with one.

## [2.1.3] - 2026-12-22

### Changed

- The public demo accepts 20 runs a day in total, down from 60, so that it stays within Groq's free quota: when the
  day's runs are used up, a visitor is told so instead of seeing a run fail.
- The docs give Groq's current free quota: 100 requests per day and model (checked on 2026-12-22), down from 1,000, and
  what it means for the number of runs a day.

## [2.1.2] - 2026-12-22

### Changed

- The web frontend's dependencies move to their current releases, among them Vite 8.4.5, React Router 8.5.5, Playwright
  1.66.1, ESLint 10.17.0 and typescript-eslint 8.77.0.

### Fixed

- `CONTRIBUTING.md` and `DEPLOYMENT.md` give the frontend dev server the right proxy target: without `API_PROXY_TARGET`
  it uses the end-to-end test server on port 8765, not port 8000.
- `SECURITY.md` lists 2.x as supported, and says that a current install no longer contains `chromadb`, `pillow` or
  `soupsieve`. `IMPLEMENTATION_PLAN.md` records the public deployment as done.
- The CLI's help for `--model` names a model that Groq still serves, `openai/gpt-oss-20b`.
- The web frontend's `package.json` carries the project's version; it had stayed at 2.0.0.

### Security

- The CI dependency audit has no exceptions left. The four for `chromadb` are gone, since a current install no longer
  contains it.

## [2.1.1] - 2026-12-22

### Changed

- The architecture diagram in the README and the deployment diagram in `DEPLOYMENT.md` are drawn in Mermaid, so GitHub
  renders them, instead of as text art.
- The README's two screenshots of a real run come from a new run on the live deployment, in the redesigned interface,
  with the run's figures in their captions.

## [2.1.0] - 2026-12-21

### Changed

- The web interface has a new look built around the research desk: stone-grey pages, white sheets and one ochre accent,
  with Libre Franklin for the interface and Literata for reports, research notes and the methodology (replacing Inter).
  The three agents are drawn as a routing slip, numbered in hand-off order, whose line between two agents fills once the
  first has handed its work on. Links in a report carry the number of the retrieved source they point to, and on wide
  screens the report has its retrieved sources beside it. The logo and favicon show a case folder with the three agents
  in a row. Text and control colours meet WCAG AA in both themes; retry details in the activity log are separated by
  commas. The README screenshots of the landing page, a running job and a report, and the repository's social preview
  image, show the new look.
- The local development setup uses Python 3.12, the version CI and the Docker image run.
- `.gitignore` also covers private keys and certificates, machine-local tool settings, editor and OS files, logs, and
  the caches and build output of the project's toolchain.

## [2.0.2] - 2026-12-14

### Added

- Test coverage is reported to Codecov, and Dependabot opens monthly grouped updates (#14).

### Changed

- Frontend dependency updates: the minor and patch group, `jsdom` 31 and `@testing-library/jest-dom` 8 (#20).
- The README describes the Coding Agent's output as code examples that the engine syntax-checks and never runs, instead
  of "runnable examples".

### Fixed

- The health check example in `DEPLOYMENT.md` shows the current version, as the API reports it.
- `SECURITY.md` links the right page for rotating a Serper API key (#13).

### Security

- The frontend's `minimatch` override floor is 11.0.10, so every 11.x copy resolves outside GHSA-3924-r96c-gp9w (#10),
  and `cross-spawn` is 7.1.2 (#9).
- CI pins every action to a full commit SHA, with a version comment that Dependabot updates, and `actions/checkout` no
  longer leaves the job token in the local git config (`persist-credentials: false`).

## [2.0.1] - 2026-11-16

First verified public deployment: https://multi-agent-research-team-aasz.onrender.com (Render Free + Neon Free). Every
fix below was found by exercising that deployment.

### Added

- `LLM_FALLBACK_PROVIDERS` accepts `provider:model` entries (e.g. `groq:openai/gpt-oss-20b`), a free fallback because
  free-tier token limits are per model.

### Fixed

- Per-visitor quotas behind Render/Cloudflare: clients are identified by `CF-Connecting-IP` (`CLIENT_IP_HEADERS`)
  instead of a changing proxy hop.
- Zero-downtime deploys no longer interrupt research runs: workers heartbeat their jobs (migration `0002`), recovery
  only fails jobs with a stale heartbeat, a periodic sweep picks up unclaimed queued jobs, and shutdown drains running
  jobs (`SHUTDOWN_DRAIN_SECONDS`, after closing open connections within `GRACEFUL_SHUTDOWN_SECONDS`; both fit Render
  Free's fixed 30 s shutdown window).
- Rate limits are retried against a time budget (`RATE_LIMIT_MAX_WAIT_SECONDS`) using the provider's own retry hint
  (header or message) instead of three short retries that could not outlast a token-per-minute window.
- An interrupted job no longer shows a stage as still running.
- The citation check ignores local and private addresses (for example a `http://localhost:16686` dashboard link in setup
  instructions); they are never citations.

### Security

- Pin the frontend toolchain's `minimatch` to the patched 11.x line (GHSA-g3hv-75wg-m249, development-only); `npm audit`
  now reports no vulnerabilities in any dependency.
- Resolve a CodeQL finding in the end-to-end tests by matching a link by plain text instead of a hand-escaped regular
  expression.

## [2.0.0] - 2026-11-15

The CLI becomes a public, open-source web research platform. The CLI remains a supported interface.

### Added

- **Web application** (`research-team-web`): FastAPI backend and a React + TypeScript website (landing page, research
  workspace, live agent monitoring, results with sources and citation check, history, about/docs), served from one
  container.
- **REST API** under `/api/v1` with OpenAPI docs at `/api/docs`; liveness and readiness probes at `/api/health` and
  `/api/health/ready`.
- **Live progress** over Server-Sent Events, backed by real engine events (stage started/completed/failed, searches,
  model requests, retries, provider fallbacks). Resumable with `Last-Event-ID`.
- **Background jobs** persisted in SQLite or PostgreSQL (SQLAlchemy 2 + Alembic migrations), a bounded worker pool,
  restart recovery, cooperative cancellation with owner tokens, expiry cleanup.
- **Abuse protection** for shared free quotas: per-IP hourly/daily and global daily job limits, API request rate
  limiting, concurrent-stream caps, queue limits, request size limits, result caching and idempotency keys.
- **Security hardening**: CSP and security headers, request IDs, safe error envelopes, CORS allowlist, salted IP
  hashing, prompt-injection framing of user input and web content, no arbitrary outbound requests.
- **Provider abstraction**: Groq (default), Gemini, OpenRouter, any OpenAI-compatible endpoint, and Ollama, with
  per-stage fallback (`LLM_PROVIDER`, `LLM_FALLBACK_PROVIDERS`).
- **Search abstraction**: Serper with Tavily fallback, a per-run search budget, and a record of every retrieved source.
- **Report quality checks**: links are compared with the URLs actually retrieved (unmatched links are flagged), Python
  code blocks are syntax-checked (never executed), and a factual methodology section is generated from engine data.
  Downloads include the retrieved sources and methodology.
- Research options: depth (`quick`/`standard`/`deep`), report style (`technical_report`/`executive_brief`/`tutorial`),
  extra instructions, model selection. New CLI flags: `--depth`, `--style`, `--instructions`, `--provider`,
  `--workflow-timeout`.
- Deployment: multi-stage `Dockerfile`, Render Free blueprint (`render.yaml`), `DEPLOYMENT.md`,
  `FREE_TIER_INFRASTRUCTURE.md`, `IMPLEMENTATION_PLAN.md`, `docs/API.md`, security constraints for transitive
  dependencies.
- CI: frontend lint/type-check/unit tests/build, Playwright end-to-end tests, `pip-audit` and `npm audit`, Docker image
  build and smoke test.

### Changed

- **Default model is now `openai/gpt-oss-120b`.** Groq retired `llama-3.3-70b-versatile`, which made 1.x runs fail with
  `model_not_found`. If your `.env` still sets `GROQ_MODEL=llama-3.3-70b-versatile`, update it.
- The pipeline executes each stage separately instead of `crew.kickoff()`; `build_crew()` was removed (it was not part
  of the public API).
- Retries now apply to a single failed model request (exponential backoff with jitter, honouring `Retry-After`); a
  provider that stays unavailable triggers a fallback for the current stage only. Completed work is never repeated.
- `GROQ_MAX_TOKENS` default raised to 2048; the final report has its own budget (`SYNTHESIS_MAX_TOKENS`, default 3072).
  `REASONING_EFFORT=low` for reasoning models keeps runs inside free-tier token limits.
- `--output` now saves the full document (report + retrieved sources + methodology).
- `ResearchResult` gained fields (sources, citation check, notes, code, methodology, document, provider); the original
  fields are unchanged.
- Report sections: Executive Summary, Key Findings, Recommended Approach, Technical Implementation Notes, Risks/Open
  Questions, References (style-dependent).
- Packaging: the version is single-sourced from `research_team.__version__`; SPDX license metadata; web dependencies in
  the `[web]` extra.

### Removed

- `crewai-tools` and `groq` dependencies (replaced by the built-in search tool; LiteLLM talks to Groq directly).

### Fixed

- `LOG_LEVEL` from the environment or `.env` is now applied (precedence: `--log-level`, `--verbose`, `LOG_LEVEL`,
  `INFO`).
- Credentials in an `AppConfig` are passed explicitly to clients and are no longer overridden by (or written into)
  environment variables.
- Errors and logs go to stderr; stdout carries only the report.
- CrewAI's console panels no longer leak to stdout (and no longer crash non-UTF-8 Windows consoles); CLI output streams
  are UTF-8 safe.
- gpt-oss citation markers (`【n†url】`) are converted to Markdown links.

## [1.0.0] - 2026-07-05

First production-ready release.

### Added

- Structured, validated configuration (`AppConfig`) with per-invocation CLI overrides for the model, temperature, token
  budget, rate limit, retries, and timeout.
- Typed exception hierarchy (`ConfigError`, `DependencyError`, `WorkflowError`, `RateLimitExceededError`) mapped to
  conventional process exit codes.
- Exponential-backoff retries on transient and rate-limit provider errors.
- Structured workflow result (`ResearchResult`) exposing the report, model, duration, and token usage.
- Structured logging with `--verbose`, `--quiet`, and `--log-level` controls.
- Full test suite plus `ruff`, `mypy`, and `pytest` configuration and a CI workflow.
- Shipped type information via a `py.typed` marker (PEP 561).
- `ARCHITECTURE.md`, `CONTRIBUTING.md`, a `Makefile`, and an MIT `LICENSE`.
- Community-health documents: `SECURITY.md`, `CODE_OF_CONDUCT.md`, a pull-request template, and
  bug-report/feature-request issue templates.

### Changed

- Restructured the package into a `src/` layout under `research_team`, replacing the previous `src` import package.
- Heavy dependencies (CrewAI, LiteLLM) are now imported lazily for fast CLI startup and a hermetic, network-free test
  suite.
- CrewAI telemetry and interactive tracing are disabled by default.
- Pinned `crewai` and `crewai-tools` to the tested `>=1.15,<2.0` range.

### Fixed

- Groq requests failed with `property 'cache_breakpoint' is unsupported` because CrewAI's LiteLLM code path did not
  strip its internal cache-breakpoint marker. A guarded, idempotent compatibility shim now removes the marker before the
  request is sent.
- `.gitignore` no longer excludes the committed `.env.example` template.
- Configured mypy to skip third-party stubs (for example numpy's PEP 695 `type` statements) so CI type-checking passes
  across the Python 3.10-3.12 matrix.

[Unreleased]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.3.0...v3.0.0
[2.3.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.2.1...v2.3.0
[2.2.1]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.1.3...v2.2.0
[2.1.3]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.1.2...v2.1.3
[2.1.2]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.0.2...v2.1.0
[2.0.2]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/releases/tag/v1.0.0
