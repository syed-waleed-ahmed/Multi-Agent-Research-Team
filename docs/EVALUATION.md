# Evaluation

The app checks that a report's links came from its web search. That says nothing about
whether the report is right, or whether three agents write a better one than a single
agent would. This evaluation measures three things:

1. **Coverage.** How many of the points a good report on the topic must make does it make?
2. **Citation support.** Does the cited page say what the report cites it for?
3. **Three agents or one.** Does the pipeline do better on both than one agent with the
   same model, the same searches and the same rules?

## Results

**The evaluation found no advantage of three agents over one.** On 12 topics the single agent
covered slightly more of the points and had more of its cited statements supported, with a
third of the tokens and less than half of the time. Both intervals below include zero, so the
test does not show that the single agent is better either.

**Citations are the weak spot of both systems.** The cited page supports only a quarter to a
third of the cited statements in full, and about a fifth to a quarter are not found on it. Read
the sources of a report before relying on it.

The reports were written on 2026-12-24 by `openai/gpt-oss-120b` and scored on 2026-12-24 and
2026-12-25 by `qwen/qwen3.8-27b`. The code was that of commit `7a3e330`, before release 2.2.0.
Every report and every verdict is in [`evals/results/gpt-oss-120b/`](../evals/results/gpt-oss-120b);
`python -m evals report --run gpt-oss-120b` prints these tables from them.

| | Three agents | One agent |
| --- | --- | --- |
| Points covered | 65% | 69% |
| Points contradicted | 4 | 3 |
| Points without a confirmed verdict | 2 | 2 |
| Statements with a citation, per report | 11.6 | 14.0 |
| Reports without any | 0 | 0 |
| Cited claims the page supports | 32 of 127 (25%) | 55 of 165 (33%) |
| Supported in part | 50 of 127 (39%) | 67 of 165 (41%) |
| Not found on the cited page | 33 of 127 (26%) | 32 of 165 (19%) |
| No confirmed verdict | 12 of 127 (9%) | 11 of 165 (7%) |
| Claims whose page could not be read | 12 | 3 |
| Links that were not in the search results | 0 | 1 |
| Tokens per report | 15,524 | 5,046 |
| Model requests per report | 5.0 | 2.7 |
| Searches per report | 2.0 | 1.7 |
| Seconds per report, without rate-limit pauses | 16 | 7 |

Three agents minus one agent, per topic, with 95% bootstrap intervals:

| | Difference | 95% interval | Topics |
| --- | --- | --- | --- |
| Points covered | -0.040 | -0.131 to +0.039 | 4 better, 4 worse, 4 equal |
| Claims supported | -0.084 | -0.170 to +0.003 | 3 better, 8 worse, 1 equal |

Per topic (points covered; cited claims supported of those with a readable page):

| Topic | Three agents | One agent |
| --- | --- | --- |
| eu-ai-act | 25%; 3 of 8 | 25%; 5 of 12 |
| free-threaded-python | 33%; 2 of 9 | 67%; 6 of 20 |
| http3 | 75%; 4 of 12 | 100%; 5 of 9 |
| hybrid-search-rrf | 80%; 3 of 9 | 80%; 8 of 18 |
| kubernetes-probes | 80%; 3 of 14 | 70%; 5 of 10 |
| lora | 100%; 0 of 11 | 83%; 5 of 18 |
| oauth-spa | 50%; 3 of 9 | 42%; 2 of 14 |
| pgvector-indexes | 58%; 0 of 9 | 67%; 3 of 12 |
| postgres-isolation | 75%; 2 of 4 | 75%; 5 of 14 |
| sickle-cell-gene-therapy | 50%; 1 of 12 | 75%; 1 of 12 |
| stripe-idempotency | 50%; 8 of 16 | 42%; 5 of 11 |
| trace-sampling | 100%; 3 of 14 | 100%; 5 of 15 |

Some of the contradicted points are serious. The three agents' report on sickle cell disease
says that Casgevy inserts a gene with a lentiviral vector, but Casgevy edits the patient's own
cells with CRISPR/Cas9. The single agent's report on Stripe says that a key used again for
another payment returns the earlier result, but Stripe answers different parameters with an
error.

## Topics and points

[`evals/topics.json`](../evals/topics.json) holds 12 topics with 70 points. Eleven topics
are technical or regulatory, and one is medical. Every point names the page it was taken
from, mostly official documentation, standards and regulators, and a phrase from that page.
`python -m evals check-topics` looks every phrase up again, because pages change. On
2026-12-23 all 70 were found.

The points were fixed before the reports they score were written.

Prompts and limits are tuned on other topics: [`evals/dev_topics.json`](../evals/dev_topics.json) holds 8 development
topics with 48 points, made in the same way (`--set dev`). The test topics are for the final measurement alone.

## The two systems

| | Three agents | One agent |
| --- | --- | --- |
| Code | the product's pipeline, unchanged | [`evals/single_agent.py`](../evals/single_agent.py) |
| Model, temperature, reasoning effort | same | same |
| Search tool and largest number of searches | same | same |
| Report format, rules on sources and code | same | same |
| One more request if a report cites no source | same | same |
| Largest output of the final report | same | same |
| Model conversations | research, then code, then synthesis | one |

The system that writes first alternates from topic to topic. There is no fallback model
in an evaluation run, so every report comes from the model it names.

## Scoring

The judge is `qwen/qwen3.8-27b`, a model from another family than the writer.

**Coverage.** The judge marks every point as covered, partial, contradicted or missing. A
partial point counts half. Each report is marked three times and the marks are averaged,
because in a trial the same report scored 50%, 42% and 58%. In the evaluation itself the three
rounds agreed on all 140 points, so the repetition changed nothing. It shows that the judge is
consistent, not that it is right.

**Citation support.** [`claims.py`](../src/research_team/claims.py) collects the statements
that carry a citation, reads the cited pages, and gives the judge the passages closest to
each statement. This is the same check as the CLI's `--check-claims`. It has five verdicts:

| Verdict | Meaning |
| --- | --- |
| Supported | The page says it. |
| Supported in part | The page says some of it, or something weaker. |
| Not found | The passages from the page do not say it. |
| Not confirmed | The judge gave no usable verdict, or its quote is not on the page. |
| Page not readable | The page refused the request, is not text, or shows only an excerpt. |

**Quotes are checked by code.** For every verdict in the report's favour the judge must
copy the words that decide it. If those words are not in the report, or not on the page,
the verdict does not count.

**Comparison.** Each topic gives one difference between the systems. The 95% interval
comes from a bootstrap over topics, with 10,000 resamples and a fixed seed.

## Limits

- **Twelve topics, one report each.** Only large differences can show. An interval that
  includes zero means that this test cannot tell the systems apart.
- **The points were not reviewed by experts in each field.** They were drafted from the
  linked sources, and others would have picked some points differently.
- **The judge is a model.** Its quotes are checked, but its reading is not, and no person
  has labelled the reports to measure how often it is wrong.
- **"Not found" is not "false".** The judge sees selected passages of a page, so it can
  miss a sentence elsewhere on it.
- **"No confirmed verdict" can hide support.** It counts against a report, also when the page
  does say it and only the judge's quote could not be found there.
- **Uncited statements are not checked.** The number of cited statements is therefore
  reported next to the share that is supported.
- **Six of the 201 sources were Google redirect addresses without a target.** They are in two
  reports. Two statements, both of the single agent, cite one: one page could not be read and one
  statement was not found. Search results no longer contain such addresses.
- **Results belong to one model, one search provider and one date.** The code has changed since,
  including the way it assigns citations, so a new run can come out differently.

## Running it

It needs a Groq and a Serper key in `.env`, and the installed package (`pip install -e .`).

```bash
python -m evals check-topics                    # do the sources still say it?
python -m evals generate --run my-run           # write the reports of both systems
python -m evals score --run my-run              # score them
python -m evals report --run my-run             # print the tables
```

`generate` and `score` write one file per report under `evals/results/my-run/` and skip
what is already there. When the free quota runs out they stop with exit code 3; the same
command goes on later. `generate` also stops while 30 of the day's requests are left, so
that a demo with the same key keeps working; `--reserve` changes that number. `--topics`
takes a comma-separated list of topic ids for a smaller run.

The saved files hold the reports, the verdicts, and the titles and addresses of the
sources. Text from other people's pages is not saved.
