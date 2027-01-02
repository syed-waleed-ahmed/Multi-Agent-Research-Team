# Design decisions

Why the project is built the way it is. Each entry names the decision, what else was possible, the reason and the price.
Code and documents refer to the numbers, so a number never changes its meaning. A date is the day on which a decision
was made or last changed; decisions without one are from November 2026.

[ARCHITECTURE.md](ARCHITECTURE.md) shows the result, and [LANDSCAPE.md](LANDSCAPE.md) how other systems decided.

| Area | Decisions |
| --- | --- |
| Research engine | [D3](#d3-a-fixed-order-of-steps), [D9](#d9-a-custom-model-client-and-no-agent-framework), [D10](#d10-models-return-numbers-code-copies), [D12](#d12-gpt-oss-120b-as-the-default-model), [D15](#d15-no-report-without-sources), [D16](#d16-findings-before-writing), [D17](#d17-a-separate-fact-checker), [D18](#d18-passages-by-word-statistics), [D20](#d20-visitors-shape-the-content-not-the-powers), [D24](#d24-a-finished-run-is-continued-by-a-new-one), [D25](#d25-a-memory-that-adds-to-the-search) |
| Search and pages | [D8](#d8-a-custom-search-client), [D13](#d13-the-server-reads-the-pages), [D23](#d23-papers-from-official-interfaces) |
| Reliability | [D4](#d4-retries-for-single-requests), [D5](#d5-runs-are-stored-before-they-start), [D7](#d7-server-sent-events-for-progress), [D19](#d19-a-journal-for-each-run), [D26](#d26-what-a-stranger-sends-costs-little) |
| Hosting and data | [D1](#d1-one-container), [D2](#d2-render-free-as-the-reference-host), [D6](#d6-sqlite-by-default-postgres-by-address), [D11](#d11-links-and-keys-instead-of-accounts) |
| Measuring | [D14](#d14-evaluation-outside-the-package), [D21](#d21-figures-only-from-stored-runs) |
| Interface | [D22](#d22-the-interface-of-the-workspace) |

## D1: One container

FastAPI serves the API and the built website from one process.

- **Alternatives:** separate hosts for website and API; several services.
- **Reason:** one address, no CORS, and one thing to deploy on a free plan.
- **Price:** the website sleeps when the server sleeps. Hosting it elsewhere stays possible, see
  [DEPLOYMENT.md](DEPLOYMENT.md#host-the-website-separately).

## D2: Render Free as the reference host

- **Alternatives:** Hugging Face Spaces, Fly.io, Railway, Koyeb, Cloud Run.
- **Reason:** it runs a Docker image without a card and suspends a service instead of sending a bill. Docker Spaces of
  Hugging Face need a paid plan.
- **Price:** 512 MB of memory, a server that sleeps after 15 minutes, and a disk that is empty after a restart. D5, D6
  and D9 follow from this.

## D3: A fixed order of steps

Plan, search, read, select evidence, write code if it is planned, write, check, correct once. Code holds this order and
the limits of each step. (2027-01-01)

- **Alternatives:** an agent that searches until it is satisfied; agents that discuss or vote.
- **Reason:** the largest cost is known before a run starts, every run ends, and nothing a web page says can make a run
  longer than that. More searching is also no guarantee of better citations: in a
  [study](https://arxiv.org/abs/2605.06635) with two models, the share of supported facts fell by 42 percentage points
  on average between 2 and 150 tool calls.
- **Price:** a topic that needs many rounds gets only one or two follow-up searches. The report names what stayed open.

## D4: Retries for single requests

`CallGuard` repeats only the request that failed, with growing and randomly varied pauses and the `Retry-After` of the
provider. After a final error it stops.

- **Alternatives:** repeat a whole step; use the retries of a provider's SDK.
- **Reason:** finished work is not paid for twice, and a provider without quota is not asked again.
- **Price:** the engine has to know the error answers of each provider.

## D5: Runs are stored before they start

A bounded pool of threads works on runs that are already in the database.

- **Alternatives:** Celery or RQ with Redis; the `BackgroundTasks` of FastAPI.
- **Reason:** no further service to host, and a restart finds every run again. `BackgroundTasks` keeps them in memory
  only.
- **Price:** runs share the memory of the web server. A separate worker process is the way out if that becomes too
  little.

## D6: SQLite by default, Postgres by address

`DATABASE_URL` switches between them. SQLAlchemy 2 and Alembic serve both.

- **Alternatives:** only Postgres; Redis.
- **Reason:** nothing to install for a first try, and a free Postgres for a server. The driver `pg8000` has a BSD
  licence; psycopg has the LGPL.
- **Price:** every query has to work on both, so CI also runs the tests for Postgres.

## D7: Server-Sent Events for progress

Events are stored in the database, and the stream reads them from there.

- **Alternatives:** WebSockets; messages in memory.
- **Reason:** information flows in one direction, proxies let it pass, and a browser continues with `Last-Event-ID`
  after a lost connection, even on another instance.
- **Price:** up to two small queries per second for each run that somebody follows, and a limit for the number of
  streams.

## D8: A custom search client

Serper first, Tavily second, with result lists merged in code.

- **Alternatives:** a search tool that a model calls with its own queries.
- **Reason:** the number of searches is fixed, every result is recorded, and the questions are searched at the same
  time.
- **Price:** each provider needs its own small adapter.

## D9: A custom model client and no agent framework

The engine talks to OpenAI-compatible chat APIs itself. (2027-01-01)

- **Alternatives:** CrewAI with LiteLLM, another framework, the SDKs of the providers.
- **Reason:** no agent needs a tool loop. Every answer is JSON with a fixed structure or the text of the report, which
  is one HTTP request. The loaded application takes 74 MB of memory; with CrewAI it took 346 MB, on a host with 512 MB.
- **Price:** quota headers, retries and JSON answers are code of this project and need its maintenance.

## D10: Models return numbers, code copies

A model answers with the numbers of sentences and findings. Code copies the quotes and builds links, references and the
methodology. (2027-01-01)

- **Alternatives:** let the model write quotes and links, and look them up afterwards.
- **Reason:** models copy inexactly. In a [study](https://arxiv.org/abs/2407.01796), 72 to 78% of the copied reference
  text matched the source without constraints. In the evaluation of version 2, one report had an invented title next to
  a real address.
- **Price:** a quote consists of whole sentences, so it can be longer than necessary.

## D11: Links and keys instead of accounts

A run is opened by its unguessable link, and a workspace by a random key that the browser makes. (2027-01-02)

- **Alternatives:** sign-in with GitHub or by email.
- **Reason:** nobody has to sign in to try it, the server needs no personal data, and sharing a report is sharing a
  link. The server stores only a hash of the key.
- **Price:** a lost key cannot be replaced, and a copied one gives full access. The recovery file is the answer to the
  first.

## D12: gpt-oss-120b as the default model

`openai/gpt-oss-120b` with `reasoning_effort=low` and a larger budget for the report than for other answers.

- **Alternatives:** a smaller model for everything.
- **Reason:** of the models on the free plan of Groq it is the largest, and low reasoning effort fits the 8,000 tokens
  per minute of its free quota.
- **Price:** the quota of 100 requests a day limits the number of runs.

## D13: The server reads the pages

The engine opens the pages that a search returned. (2027-01-01)

- **Alternatives:** write from search excerpts; let another service fetch the pages.
- **Reason:** who sees only excerpts cites pages without having read them. In version 2, which worked that way, the
  cited page fully supported only a quarter of the cited statements.
- **Price:** a server that opens pages needs protection against internal addresses, large files and hidden instructions.
  [SECURITY.md](../SECURITY.md) describes it. No address of a user or a model is ever opened.

## D14: Evaluation outside the package

`evals/` holds fixed topics, points from primary sources and a judge from another model family. (2026-12-23)

- **Alternatives:** trust tests and impressions; a hosted evaluation service.
- **Reason:** a changed prompt can pass every test and still make reports worse. Results are files in the repository
  that anybody can produce again.
- **Price:** an evaluation can use up the free quota of more than one day, so it does not run in CI.

## D15: No report without sources

A run without evidence ends with an error, and code builds the reference list. (2027-01-01)

- **Alternatives:** let the model write from memory and mark it; check the links of a list that the model wrote.
- **Reason:** a reader cannot tell a report from memory from a researched one.
- **Price:** some topics get no report at all.

## D16: Findings before writing

The Researcher selects sentences for each question, and the Writer sees only these. (2027-01-01)

- **Alternatives:** give the pages to the writer; add sources to a finished text.
- **Reason:** the evidence of every statement is known without another request, and the agent that writes gets findings
  instead of web pages. In a [study](https://arxiv.org/abs/2403.17104) of this order, citations of long answers became
  more precise and quicker to check.
- **Price:** what the Researcher misses cannot be in the report. In the same study, summaries of several documents had
  less support than with the baseline.

## D17: A separate Fact-checker

Another agent with its own prompt judges the statements, and each gets one correction at most. (2027-01-01)

- **Alternatives:** let the Writer check itself; repeat until everything passes.
- **Reason:** it sees statements with their evidence, in batches, and not the reasoning behind them. Each further round
  costs quota, and a statement that fails twice is better left out.
- **Price:** the verdict comes from a language model and can be wrong in both directions. The report says so.

## D18: Passages by word statistics

BM25 picks the passages of a page that fit a question. (2027-01-01)

- **Alternatives:** embeddings and a vector database; a model that ranks passages.
- **Reason:** a run has at most 16 pages and 6 papers and looks for sentences about one question. Word statistics do
  that without a quota, a model to download or an index to keep.
- **Price:** a passage that uses other words than the question can be missed.

## D19: A journal for each run

Answers, searches and pages are kept by the hash of their request. (2027-01-02)

- **Alternatives:** save the state after each agent; start again.
- **Reason:** a run that is started again asks the same things and finds them answered. It goes on in the middle of an
  agent, and the pipeline needs no second way to start.
- **Price:** storage for stopped runs. Entries are compressed and deleted when the run succeeds, or after three days.

## D20: Visitors shape the content, not the powers

Notes, additional Researchers, sites, the memory and the plan can be set. Tools, limits and the Fact-checker cannot.
(2027-01-02)

- **Alternatives:** free definitions of agents with tools, models and an order of their own.
- **Reason:** a run costs what its depth says, no setting can start anything, and "checked" means the same in every
  report.
- **Price:** people who want to build their own agents need another tool.

## D21: Figures only from stored runs

Analytics count rows of the database, and costs appear only with prices that the operator entered. (2027-01-02)

- **Alternatives:** a metrics service; a price list in the code.
- **Reason:** every figure can be traced to runs. A price list would be out of date without anybody noticing.
- **Price:** deleted runs are missing from the figures, and without prices there are no costs.

## D22: The interface of the workspace

Five choices for the website. (2027-01-02)

**A navigation shell instead of a single page.** Runs, projects, sources, comparison, analytics, team and settings have
addresses of their own in one frame. A single page with tabs would be less code, but its parts could not be linked and
the back button would leave it. The price is more pages to load, so each is loaded when it is opened.

**The native `<dialog>` instead of a component library.** The browser keeps the focus inside, closes it with Escape and
makes the rest of the page inert. A library would bring more components than are used. The price is that menus, tabs and
fields are written and tested here.

**Small custom charts.** One bar chart as SVG, bars in lists and tables are enough for the figures. They use the colours
of the page, work with a screen reader and add no dependency. The price is that another kind of chart is new code.

**A recovery file instead of a login.** The workspace key can be saved as a text file and opened in another browser.
That keeps the promise of D11: no address, no password, no mail. The price is that the visitor has to keep the file.

**Links that stay readable for everybody.** A run has the same address for its owner and for others; only its owner sees
the buttons that change it. A share button with separate links would need rights and their revocation. The price is that
a shared link cannot be withdrawn, except by deleting the run.

## D23: Papers from official interfaces

PubMed is read through the E-utilities of NCBI. A search in OpenAlex runs next to the web search if the plan asks for
papers and the operator has a key. (2027-01-02)

- **Alternatives:** open the pages of PubMed like any other; Semantic Scholar; papers instead of web pages; a search for
  papers in every run.
- **Reason:** PubMed answers a program that opens its pages with a check for bots, and its interface returns the same
  abstract. NCBI [allows](https://pmc.ncbi.nlm.nih.gov/tools/developers/) automated access to PubMed Central only
  through its interfaces. OpenAlex gives a free key to everybody, and its records are [in the public
  domain](https://help.openalex.org/access/pricing/). The [licence](https://www.semanticscholar.org/product/api/license)
  of Semantic Scholar cannot be passed on and asks for attribution, which does not suit a project that others host.
  Papers come on top of the web pages, so a run never depends on them.
- **Price:** findings from a paper rest on its abstract and not on the full text; the report and the evidence say so.
  The Planner decides whether papers help, and the effect of this question on its plans has not been measured. Without a
  key its prompt does not contain the question. OpenAlex looks for papers with all words of a query, so a long query can
  find nothing.

## D24: A finished run is continued by a new one

Further questions start a new run with a copy of the findings of the finished one. (2027-01-02)

- **Alternatives:** add a chapter to the old report; read the old pages again; refer to the old run instead of copying
  its findings.
- **Reason:** the old report stays as it was checked. The findings hold their quotes, so no page has to be read twice,
  and the copy works after the old run is deleted. The new report is written and checked as a whole, so its summary
  knows the new answers. The visitor gives the questions, because a run does only what its request says.
- **Price:** the Writer and the Fact-checker work on a longer text, so a continued run uses more tokens than a new one
  of the same depth. Findings that do not fit into the request of the Writer are left out. The evidence is stored twice
  until the new run has finished.

## D25: A memory that adds to the search

With the memory switched on, each question is offered up to three findings of earlier runs of the same workspace. It is
off by default. (2027-01-02)

- **Alternatives:** answer from the memory and search less; embeddings and a vector database; a model that selects the
  findings; a table of findings.
- **Reason:** an old finding can be out of date, so the run makes the same searches with a memory as without one, and a
  new finding counts more. Only findings behind a confirmed statement are offered. Word statistics (D18) select them
  without a request. They are read from the stored runs, so a deleted run is forgotten at once. The switch is part of
  the team settings, so each run states whether it had a memory.
- **Price:** a longer request for the Writer, and one query for up to 50 stored reports when a run starts.

## D26: What a stranger sends costs little

Pages, visitors and providers can send anything. Three rules keep this from stopping the server. (2027-01-02)

1. The work on a text grows with its length and no faster. Compressed pages are unpacked only as far as they are read.
2. The time for a page ends by cutting its connection, because the timeouts of an HTTP client start again with each
   byte.
3. The events of a run are read once for everybody who follows it.

- **Alternatives:** read pages in a separate process; a library that removes links from Markdown; a message broker for
  the events.
- **Reason:** one process with 512 MB serves all visitors, and Python runs one thread at a time. One page that is slow
  to take apart would stop everybody.
- **Price:** the limits for compressed data and the removal of links are code of this project. The tests compare the
  second with a Markdown parser on random texts.
