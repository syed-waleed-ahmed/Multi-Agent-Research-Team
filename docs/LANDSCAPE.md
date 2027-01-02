# Landscape

How other systems do research with language models, what the studies behind this project say, and what follows for its
design. Every linked page was opened on 2027-01-02, and every statement about a system describes that day.

Contents: [The systems compared](#the-systems-compared) · [Research systems](#research-systems) · [Agent
frameworks](#agent-frameworks) · [Commercial systems](#commercial-systems) · [Who else checks quotes and
verdicts](#who-else-checks-quotes-and-verdicts) · [Studies](#studies) · [What follows for this
project](#what-follows-for-this-project)

## The systems compared

Three questions separate the systems: how a statement gets its source, what is checked after writing, and whether
results of an evaluation are published.

| System | How a statement gets its source | Check after writing | Published evaluation |
| --- | --- | --- | --- |
| This project | The Writer may only use quoted sentences; code copies the quotes and builds the links | A separate agent compares each statement with its quotes; it is corrected once, removed or marked | Only for version 2 ([EVALUATION.md](EVALUATION.md)) |
| [GPT Researcher](https://github.com/assafelovic/gpt-researcher) | The model writes links | A helper can check that a cited address was retrieved; one mode adds a model that reviews the whole draft | Yes |
| [STORM](https://github.com/stanford-oval/storm) | The model writes `[1]` while it writes a section from search results | None found | Yes, in its papers |
| [open_deep_research](https://github.com/langchain-ai/open_deep_research) | The model follows citation rules in the prompt | None | Yes |
| [DeerFlow 2](https://github.com/bytedance/deer-flow) | Left to the agent and its skills | Left to the agent | Not found |
| [Local Deep Research](https://github.com/LearningCircuit/local-deep-research) | The model cites numbered sources | In the experimental Auto Research mode, a verdict for each claim | Yes |
| [NVIDIA Deep Researcher Agent](https://github.com/NVIDIA-AI-Blueprints/deep-researcher-agent) | The model cites; code removes what it cannot match | Code compares each citation with the list of retrieved addresses | Yes |
| [Ai2 Scholar QA](https://github.com/allenai/ai2-scholarqa-lib) | Sections are written from quotes that were extracted first | None as a separate step | [Yes](https://arxiv.org/abs/2504.10861) |
| [PaperQA2](https://github.com/Future-House/paper-qa) | The answer cites scored summaries of passages from papers | None as a separate step | [Yes](https://arxiv.org/abs/2409.13740) |

"None found" means that neither the documentation nor the code that was read contains such a step.

## Research systems

### GPT Researcher

Apache-2.0, maintained; version 3.9.1 is from 2026-12-27.

A planner writes research questions, execution agents gather text for each one, and a publisher joins the findings. A
recursive mode searches in breadth and depth. Tavily is the default search service; MCP servers and local documents can
be added. Passages are filtered by a ranking model or by BM25.

The helper `citation_verifier.py` checks whether the addresses in a report were retrieved in the run. It does not look
at what the pages say, and no call to it was found in the report code. The multi-agent mode has a fact checker that
reviews the whole draft for up to three rounds; it gives no verdict per sentence. The project publishes logs for
SimpleQA, a small hallucination test and DeepResearch Bench.

*For this project:* its [comparison of context
filters](https://github.com/assafelovic/gpt-researcher/tree/HEAD/evals/context_filter) is one reason to try word
statistics before embeddings. On 28 tasks a BM25 filter with a relative threshold was better than embeddings in 14,
worse in 6 and equal in 8. The authors call this directional. Plain BM25 that keeps the ten best passages lost the same
comparison, so the threshold matters.

### STORM

MIT; the last release is 1.1.0 from 2025-01-23 and the last commit is from 2025-09-30.

STORM prepares an article by finding perspectives on a topic and simulating a conversation between a writer and an
expert whose answers come from a search. It builds an outline from that and writes the sections with numbered citations.
Co-STORM lets a person join the conversation. The README says that the system cannot produce publication-ready articles.

*For this project:* questions first and text later is the same order. The simulated conversation is left out, because
its number of model requests is not known in advance.

### open_deep_research

MIT. The repository is archived.

A supervisor in LangGraph hands subtopics to researchers, each with its own search loop. Their notes are compressed, and
one model writes the report. Citation rules stand in the prompt, and nothing checks the text afterwards. It supports
Tavily, MCP servers and the search tools of model providers, and was scored on DeepResearch Bench.

*For this project:* the author [describes](https://rlancemartin.github.io/2025/07/30/bitter_lesson/) that sections
written in parallel made reports disjoint, which is why the writing moved into one last step. The Writer here is a
single agent for the same reason.

### DeerFlow

MIT, maintained; version 2.2.0 is from 2026-11-04.

Version 2 is a general harness for agents on LangGraph, with sub-agents, sandboxes, memory and skills. Research is one
of its uses. The original deep research framework lives on the branch
[`main-1.x`](https://github.com/bytedance/deer-flow/tree/main-1.x).

*For this project:* a harness solves another problem. An agent that can run code and use tools cannot promise a fixed
cost or that a web page starts nothing.

### Local Deep Research

MIT, maintained; version 2.2.0 is from 2027-01-01.

A self-hosted research assistant that works with local models and many search engines, among them arXiv and PubMed. An
agent decides what to search next. It publishes its benchmark runs and reports about 95% on SimpleQA with 500 questions.
SimpleQA has short factual answers; it does not measure long reports.

The experimental Auto Research mode grades each claim against the passages it cites, as supported, partially supported,
contradicted or unverified.

*For this project:* the verdicts are close to those used here. Like it, this project searches for papers and reads
PubMed, as an addition to the web search.

### NVIDIA Deep Researcher Agent

Apache-2.0, maintained; version 2.2.1. It was published earlier under the name AI-Q.

An orchestrator plans, researchers work in parallel, and a writer produces the report. Citation verification is
deterministic and always on: an address that is not in the registry of retrieved sources is removed, together with its
citation.

*For this project:* the same rule holds here by construction, because a model never writes an address. A
[study](https://arxiv.org/abs/2608.24306) of this system shows what the rule does not cover; see [Studies](#studies).

### Ai2 Scholar QA and PaperQA2

Both are Apache-2.0 and work on scientific papers.

[Ai2 Scholar QA](https://github.com/allenai/ai2-scholarqa-lib) extracts exact quotes, groups them into an outline and
writes each section from its quotes. [PaperQA2](https://github.com/Future-House/paper-qa) is maintained; its agent
searches papers, summarises passages with a score for relevance and answers from the best ones.

*For this project:* Ai2 Scholar QA is the closest relative of the writing step: quotes first, text second. It does not
compare the finished sentences with their quotes in a step of its own.

### Other projects

- [MS-Agent](https://github.com/modelscope/ms-agent) (Apache-2.0) contains a deep research project with several agents.
- [jina-ai/node-DeepResearch](https://github.com/jina-ai/node-DeepResearch) (Apache-2.0) searches and reads in a loop
  until an evaluation of its answer passes.
- [dzhng/deep-research](https://github.com/dzhng/deep-research) (MIT) is a small implementation of the recursive search.
- [Tongyi DeepResearch](https://github.com/Alibaba-NLP/DeepResearch) and
  [MiroThinker](https://github.com/MiroMindAI/MiroThinker) (both Apache-2.0) are models trained for research. They show
  another way: the search strategy is learned instead of programmed. They need hardware that a free deployment does not
  have.

## Agent frameworks

A framework supplies parts for building agents. None of them decides how a statement is tied to a source.

| Framework | What it offers | Licence | State |
| --- | --- | --- | --- |
| [AutoGen](https://github.com/microsoft/autogen) | Conversations between agents | MIT (code), CC-BY-4.0 (documentation) | Archived |
| [Microsoft Agent Framework](https://github.com/microsoft/agent-framework) | Successor of AutoGen: graph workflows, checkpoints, human approval | MIT | Maintained |
| [CrewAI](https://github.com/crewAIInc/crewAI) | Crews of agents with roles, event-driven flows | MIT | Maintained |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Graphs with stored state, interruptions and memory | MIT | Maintained |
| [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) | Agents with tools, handoffs, guardrails, sessions and tracing | MIT | Maintained |
| [Pydantic AI](https://github.com/pydantic/pydantic-ai) | Typed agents, evaluations, graphs | MIT | Maintained |
| [LlamaIndex](https://github.com/run-llama/llama_index) | Indexes and retrieval over documents | MIT | Maintained |
| [Haystack](https://github.com/deepset-ai/haystack) | Pipelines of retrieval and generation components | Apache-2.0 | Maintained |
| [Dify](https://github.com/langgenius/dify) | Visual editor and server for workflows and agents | Apache-2.0 | Maintained |
| [CAMEL](https://github.com/camel-ai/camel) | Societies of agents, a workforce with a coordinator | Apache-2.0 | Maintained |

[AG2](https://github.com/ag2ai/ag2) (Apache-2.0, maintained) is a separate project that grew out of AutoGen and keeps
its `autogen` classes as AG2 Classic.

Three frameworks contain a part that touches research:

- The [research example](https://github.com/openai/openai-agents-python/tree/main/examples/research_bot) of the OpenAI
  Agents SDK has a planner, parallel searches and a writer. It has no check.
- The `CitationQueryEngine` of LlamaIndex cuts sources into numbered chunks and asks the model to cite the numbers.
- The [`AnswerBuilder`](https://docs.haystack.deepset.ai/docs/answerbuilder) of Haystack finds references such as `[1]`
  in an answer and lists the documents behind them.

*For this project:* the two ideas behind the numbered citations are common practice. A framework is not used, because no
agent here needs a tool loop, and every request is one HTTP call with a fixed answer structure
([D9](DESIGN_DECISIONS.md#d9-a-custom-model-client-and-no-agent-framework)). A project in which agents choose their own
steps would profit from one.

## Commercial systems

These descriptions come from the vendors. The systems themselves cannot be inspected.

**Anthropic** [describes](https://www.anthropic.com/research/multi-agent-research-system) a lead agent that starts
subagents in parallel, and a separate agent that places the citations after the research. On an internal evaluation the
team was 90.2% better than a single agent, and it used about 15 times the tokens of a chat. In an analysis of one
browsing benchmark, the number of tokens alone explained 80% of the differences. The [citations
feature](https://platform.claude.com/docs/en/build-with-claude/citations) of the API cuts the quoted text out of the
document itself, so that it always points to an existing passage.

**OpenAI** [trained](https://openai.com/index/introducing-deep-research/) a model for browsing with reinforcement
learning. It cites sentences or passages, and the announcement names invented facts and weak confidence calibration as
limits. In [ChatGPT](https://help.openai.com/en/articles/10500283-deep-research-in-chatgpt) a user can edit the plan
before the run, choose sites and export the report.

**Google** offers [Gemini Deep Research](https://ai.google.dev/gemini-api/docs/deep-research) as an agent in its API. It
plans, searches and writes on its own for up to 60 minutes, and a plan can be reviewed first. The documentation
recommends to check the citations.

**Perplexity** replaced its model Sonar Deep Research with [effort levels of an agent
API](https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/overview). Answers carry lists of addresses and search
results.

*For this project:* a plan that can be changed before the run and a choice of sites are expected by users, and both
exist here. Quotes cut out by code follow the same idea as the citations feature. The large token budgets do not fit
free quotas.

## Who else checks quotes and verdicts

This project combines three things: a quote that code copies from the page for each statement, a verdict by an agent
that did not write the statement, and a published evaluation. The combination is not unique. Two smaller open projects
from October 2026 have it too:

- [mlbala/deepdive-agent-arena-2026](https://github.com/mlbala/deepdive-agent-arena-2026) (MIT). Code looks up each
  quote in the source, and a verifier returns supported, contradicted or unsupported. Results for 6 questions on an
  offline collection of documents are in the repository.
- [saurabhkaushik120692/deepdive-research-agent](https://github.com/saurabhkaushik120692/deepdive-research-agent) (no
  licence file). The verifier comes from another model family, and code also checks names and numbers. Its evaluation
  has 24 questions, planted errors and labels made by hand.

Two ideas of the second project are worth taking over: errors planted on purpose, which measure the checker itself, and
verdicts labelled by a person. Both are on the [roadmap](ROADMAP.md).

## Studies

Each study is listed with what it measured and how far that reaches.

### Citations are often wrong

- [Cited but Not Verified](https://arxiv.org/abs/2605.06635) tested 14 models on 130 queries. The strongest models kept
  more than 94% of their links valid, but the cited page supported only 39 to 77% of the facts. `gpt-oss-120b`, the
  default model here, produced a report with valid citations for 40% of the queries.
- The same study let two commercial models work with 2 to 150 tool calls. The share of supported facts fell by 42
  percentage points on average: from 79 to 17% for one model and from 80 to 58% for the other. No open model was part of
  that test.
- [ALCE](https://arxiv.org/abs/2305.14627) found that on its dataset of long answers even the best models lacked
  complete support for their citations half of the time.
- [Claim smoothing](https://arxiv.org/abs/2610.35793) compared seven systems on four datasets. The agents wrote stronger
  claims than the evidence allowed.

### Evidence before text

- [Attribute First, then Generate](https://arxiv.org/abs/2403.17104) selects source passages first and writes from them.
  For long answers, people rated 94% of the sentences as supported instead of 88%, and needed 35 instead of 59 seconds
  to check one. When several documents were summarised, the support was lower than with the baseline.
- [Ground Every Sentence](https://arxiv.org/abs/2407.01796) lets a model write a reference before each claim. With
  examples alone, 72 to 78% of the reference text matched the source passage. When decoding was restricted to the words
  of the source, all of it did. This is the case for copying quotes with code.
- [Who is the Agent to Blame?](https://arxiv.org/abs/2608.24306) traced mistakes in research systems. In one of them,
  85% of the mistakes in the final report came from the orchestrator, and agents that summarised a single document made
  few. Two changes together made the citations more precise: no use of information without a citation, and source words
  instead of rewritten notes.

### Checking and correcting

- [VeriCite](https://arxiv.org/abs/2510.11394) removes statements that a verifier does not find supported. Without that
  step the citation score of a small model fell from 78 to 69 on one dataset.
- [CiteFix](https://arxiv.org/abs/2504.15629) corrects citations after writing and reports a relative improvement of up
  to 15%. For one model, about 80% of the facts that could not be verified had a wrong reference and not a wrong fact.
  This is why a correction here may pick other evidence before a statement is removed.
- [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657) sorted failures in more than 1,600 traces.
  Missing or incomplete verification made up 8%, and wrong verification 9%. The authors call verifiers helpful, but "not
  a silver bullet".

### One agent or several

- [Towards a Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296) compared 260 configurations. On a web
  research benchmark, independent agents were 35% worse than a single one, a central coordinator made no difference, and
  agents that discussed with each other were 9% better. Over all six benchmarks the mean effect was close to zero.

The study gives no reason to expect better reports from more agents, and the [evaluation of version 2](EVALUATION.md)
found none either. Here the agents are separate so that each one sees only what it needs, and so that the check is not
done by the writer. The study also speaks for discussion between agents on web research. That is left out for its cost,
not because it was shown to fail.

### Hostile pages

- [Indirect Prompt Injection in the Wild](https://arxiv.org/abs/2604.27202) found about 15,300 instructions to language
  models on 11,700 pages. About 70% stood in parts that a browser does not show. Models followed them in up to 8% of the
  cases, and in about 1% or less when the structure of the page was kept.
- [Design Patterns for Securing LLM Agents](https://arxiv.org/abs/2506.08837) asks that a model which has read untrusted
  text must not be able to trigger consequential actions. A fixed plan and agents without tools are two of its patterns.
- [FORGE](https://arxiv.org/abs/2607.04718) attacks research agents through the follow-up questions they derive from
  pages. Tying each follow-up to the original question halved the effect in a test with 10 queries.

## What follows for this project

| Idea | Decision here |
| --- | --- |
| Questions before searching, one writer at the end | Taken. |
| Evidence selected before writing | Taken; the Writer works from the findings. |
| Quotes and links made by code | Taken. |
| A check of each statement after writing | Taken, by a separate agent, with one correction. |
| Code that compares citations with retrieved addresses | Not needed; a model never writes an address. |
| BM25 with a relative threshold | Taken; embeddings are left out. |
| Changing the plan before a run, choosing sites | Taken. |
| Agents that search until they are satisfied | Left out. The cost would be open and a page could prolong a run. |
| Discussion between agents | Left out for its cost. |
| Tools and sandboxes for agents | Left out. An agent that reads web pages has no tool. |
| Embeddings and a vector database | Left out. A run reads at most 16 pages and 6 papers. |
| A search for papers | Taken as an addition to the web search, with OpenAlex and PubMed. |
| Errors planted to test the checker | Proposed on the [roadmap](ROADMAP.md). |

One weakness that FORGE describes exists here in a small form: the Researcher can name what is missing, and its words
become the query of one or two further searches. [SECURITY.md](../SECURITY.md) says what limits this.
