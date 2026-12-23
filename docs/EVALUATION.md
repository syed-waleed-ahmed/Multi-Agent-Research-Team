# Evaluation

The app checks that a report's links came from its web search. That says nothing about
whether the report is right, or whether three agents write a better one than a single
agent would. This evaluation measures three things:

1. **Coverage.** How many of the points a good report on the topic must make does it make?
2. **Citation support.** Does the cited page say what the report cites it for?
3. **Three agents or one.** Does the pipeline do better on both than one agent with the
   same model, the same searches and the same rules?

## Results

The comparison over all 12 topics is still running: Groq's free quota allows about 100
model requests a day, and the public demo shares it. The tables will be added here when
every report has been written and scored. Until then this page makes no claim about which
system is better.

## Topics and points

[`evals/topics.json`](../evals/topics.json) holds 12 topics with 70 points. Eleven topics
are technical or regulatory, and one is medical. Every point names the page it was taken
from, mostly official documentation, standards and regulators, and a phrase from that page.
`python -m evals check-topics` looks every phrase up again, because pages change. On
2026-12-23 all 70 were found.

The points were fixed before the reports they score were written.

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
because one pass is noisy: in a trial the same report scored 50%, 42% and 58%.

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
- **Uncited statements are not checked.** The number of cited statements is therefore
  reported next to the share that is supported.
- **Results belong to one model, one search provider and one date.**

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
