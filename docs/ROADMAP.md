# Roadmap

What works, what waits for a key or an account, what is being built, and what was decided against. Nothing under
"Proposed" is a promise. [CHANGELOG.md](../CHANGELOG.md) lists what each release contains.

## Ready

| Feature | Why it is there |
| --- | --- |
| Five agents in a fixed order, with limits for each depth | The largest cost of a run is known before it starts. |
| Quotes copied by code and links to the quoted sentence | A reader can check a statement with one click. |
| A check of every statement, with one correction | What the cited page does not say should not stay in a report. |
| Evidence inspector | The quote, the verdict and the correction belong next to the statement. |
| Workspaces without an account | Runs can be kept without giving anybody personal data. |
| Projects with default settings | Runs on one subject belong together and share their instructions. |
| Plan preview and team settings | The questions decide what a report contains, so they can be changed before the run. |
| Source library, comparison of two runs, analytics | What was read, what changed and what it used can be traced to stored runs. |
| Resuming a stopped run | A used-up quota should not cost the work that is done. |
| Further questions for a finished run (API) | A new run can build on the evidence that an earlier one already has. |
| Workspace memory (API) | Confirmed findings of earlier runs can be used again, with the day on which their page was read. |
| Articles on PubMed, read through its official interface | They could not be opened as web pages. |
| Labels for statements that rest on one source or only on forums and blogs (API) | A quote can be exact and its source still weak. |
| Cited pages as BibTeX | Sources can go into a paper or a reference manager. |
| Logs as JSON, and how the last requests to each provider went | An operator can follow one run through the log and sees when a provider fails. |
| Tests with hostile pages, and a load test | The defence against web pages and the limits for visitors are tested and not assumed. |
| Command line, HTTP API and downloads | Reports can be used without the website. |
| `--check-claims` and the evaluation in `evals/` | The quality of reports can be measured instead of guessed. |

## Ready, but needs a key or an account

| Feature | What is needed | Why it is worth it |
| --- | --- | --- |
| A second search provider | `TAVILY_API_KEY` next to `SERPER_API_KEY` | One used-up search quota no longer ends every run. |
| Other model providers as a fallback | A key for Gemini or OpenRouter, or a server of your own, in `LLM_FALLBACK_PROVIDERS` | A run can finish when the first provider has no quota left. |
| Results that survive a restart on a free host | A Postgres database in `DATABASE_URL`, for example from Neon | The disk of a free Render service is empty after each restart. |
| Search for papers in OpenAlex | `OPENALEX_API_KEY` | Papers are often the best source, and web search finds them only by chance. This has been tested with recorded answers only and not yet with a live key. |
| Costs in the analytics | Prices in `MODEL_PRICES` | The project does not guess prices, because they change. |

[DEPLOYMENT.md](DEPLOYMENT.md) explains how to set them.

## In progress

| Work | Why |
| --- | --- |
| The website for further questions, the memory, papers and the labels | The engine and the API have these functions, and the website does not offer them yet. |

## Proposed

| Idea | Why |
| --- | --- |
| Evaluation of version 3 on the 12 test topics | The published results belong to version 2, so the quality of version 3 is not known in figures. |
| A test of the Fact-checker with planted errors | It would show how many wrong statements the check finds and how many right ones it rejects. |
| Verdicts labelled by people | A model judges in the evaluation, and nobody has measured how often it is wrong. |
| A measurement of what the question about papers changes | With a key for OpenAlex the Planner is asked whether papers help. Nobody has measured how that affects its plans. |
| Reading PDF files | Some sources exist only as PDF, for example labels of approved medicines. It needs a parser that is safe with unknown files. |
| Shared workspaces for a team | One key for everybody gives full access to everybody. Roles would need accounts. |
| A separate worker process | Runs would no longer share memory and restarts with the web server. |

Suggestions are welcome as a [feature
request](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/issues/new/choose). The project has to stay
usable on free tiers.

## Decided against

[DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) gives the alternatives and the price of each decision.

| Idea | Reason |
| --- | --- |
| Agents that debate or vote | It multiplies the requests of a run, and a free quota allows few. One [study](https://arxiv.org/abs/2512.08296) measured a gain of 9% for discussion on web research, so the reason is the cost and not a proven failure. |
| A loop in which an agent decides what happens next | The cost is open, and text on a web page could prolong a run ([D3](DESIGN_DECISIONS.md#d3-a-fixed-order-of-steps)). |
| Tools for agents | An agent that reads web pages must not be able to start anything ([D20](DESIGN_DECISIONS.md#d20-visitors-shape-the-content-not-the-powers)). |
| Several writers at once | Sections written in parallel do not fit together and repeat each other. |
| An agent framework | No agent needs a tool loop, and a framework costs memory on a small server ([D9](DESIGN_DECISIONS.md#d9-a-custom-model-client-and-no-agent-framework)). |
| Embeddings and a vector database | A run reads at most 16 pages and 6 papers; word statistics find the passages without a quota or an index ([D18](DESIGN_DECISIONS.md#d18-passages-by-word-statistics)). |
| Redis or Celery | One more service to host for a queue that fits into the database ([D5](DESIGN_DECISIONS.md#d5-runs-are-stored-before-they-start)). |
| User accounts | They would bring personal data and a sign-in before the first try ([D11](DESIGN_DECISIONS.md#d11-links-and-keys-instead-of-accounts)). |
| One number for the quality of a report | It would hide which statement is weak. The outcomes are counted instead. |
| A price list in the code | It would be out of date without anybody noticing ([D21](DESIGN_DECISIONS.md#d21-figures-only-from-stored-runs)). |
| Running generated code | Code examples are parsed, not executed. A sandbox is a risk of its own. |
