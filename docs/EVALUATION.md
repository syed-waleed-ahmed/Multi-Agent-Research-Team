# Evaluation

How the quality of reports is measured, what was found for version 2, and how to run a measurement. Tests cannot answer
whether a report is right, so the evaluation in [`evals/`](../evals) compares reports with points from primary sources.

**The published results belong to version 2.** Version 3 has another engine, and it has not been measured yet. Nothing
on this page says how good its reports are.

Contents: [What is measured](#what-is-measured) · [Topics and points](#topics-and-points) · [Scoring](#scoring) ·
[Results of version 2](#results-of-version-2) · [Limits of the method](#limits-of-the-method) · [Run an
evaluation](#run-an-evaluation)

## What is measured

1. **Coverage:** how many of the points that a good report on the topic has to make does it make?
2. **Citation support:** does the cited page say what the report cites it for?

Tokens, requests, searches and time are recorded beside them.

## Topics and points

| File | Topics | Points | Use |
| --- | --- | --- | --- |
| [`evals/topics.json`](../evals/topics.json) | 12 | 70 | Test topics, for the measurement alone |
| [`evals/dev_topics.json`](../evals/dev_topics.json) | 8 | 48 | Development topics, for work on prompts and limits |

Each point names the page that it was taken from, mostly official documentation, standards and public authorities, and a
phrase from that page. `check-topics` looks up each phrase again, because pages change. Points are fixed before the
reports that they score are written. Nobody may adjust them afterwards, and prompts may not be tuned on the test topics.

## Scoring

A second model is the judge. It comes from another family than the model that writes: `qwen/qwen3.8-27b` judges
`openai/gpt-oss-120b`.

**Coverage.** The judge marks every point as covered, partial, contradicted or missing. A partial point counts half.
The judge gets the report without the quotes in its links, because a reader does not see them.
Each report is marked three times, and the score is the mean.

**Citation support.** [`claims.py`](../src/research_team/claims.py) collects up to 24 statements with a citation, reads
the cited pages again and gives the judge the passages that are closest to each statement. The option `--check-claims`
of the command line does the same. It is a separate check with code of its own, not the Fact-checker of a run.

| Verdict | Meaning |
| --- | --- |
| Supported | The page says it. |
| Supported in part | The page says some of it, or something weaker. |
| Not found | The passages do not say it. |
| Not confirmed | The judge gave no usable verdict, or its quote is not on the page. |
| Page not readable | The page refused the request, is not text, or shows only an excerpt. |

**Quotes.** For each verdict in favour of a report the judge has to copy the words that decide it. Code looks them up.
If they are not in the report or not on the page, the verdict does not count.

**Comparison.** Two systems are compared topic by topic. The 95% interval comes from a bootstrap over the topics with
10,000 resamples and a fixed seed.

## Results of version 2

Version 2 had three agents that wrote from search excerpts. The question was whether they write better reports than a
[single agent](https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team/blob/v2.2.1/evals/single_agent.py) with
the same model, the same searches and the same rules.

- **Three agents had no advantage.** The single agent covered slightly more points and had more supported statements,
  with a third of the tokens and less than half of the time. Both intervals include zero, so the test does not show that
  the single agent is better either.
- **Citations were the weak spot of both.** The cited page fully supported a quarter to a third of the cited statements.
  Nineteen to 26% were not found on it.

These results led to the engine of version 3: it reads the pages instead of excerpts, selects evidence before it writes,
and checks each statement ([D13](DESIGN_DECISIONS.md#d13-the-server-reads-the-pages),
[D16](DESIGN_DECISIONS.md#d16-findings-before-writing), [D17](DESIGN_DECISIONS.md#d17-a-separate-fact-checker)).

The reports were written on 2026-12-24 with the code of commit `7a3e330` and scored on 2026-12-24 and 2026-12-25. All
reports and verdicts are in [`evals/results/gpt-oss-120b/`](../evals/results/gpt-oss-120b).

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

Some contradicted points were serious. One report said that the therapy Casgevy inserts a gene with a lentiviral vector;
it edits the cells of the patient with CRISPR/Cas9. Another said that Stripe returns the earlier result when a key is
used again for another payment; Stripe answers different parameters with an error.

Three details belong to these numbers:

- The judge gave the same verdict in all three rounds for all 140 points. That shows that it is consistent, not that it
  is right.
- Six of the 201 sources were redirect addresses of Google without a target. Two statements of the single agent cited
  one of them.
- The system that wrote first alternated from topic to topic, and no fallback model was allowed.

## Limits of the method

- **Twelve topics with one report each.** Only large differences can show. An interval that includes zero means that the
  test cannot tell the systems apart.
- **The points were not reviewed by experts.** Other people would have picked some of them differently.
- **The judge is a model.** Code checks its quotes but not its reading, and no person has measured how often it is
  wrong.
- **"Not found" is not "false".** The judge sees selected passages and can miss a sentence elsewhere on the page.
- **"No confirmed verdict" can hide support.** It counts against the report.
- **Statements without a citation are not checked.** Their number is not in the tables.
- **Results belong to one model, one search provider and one date.**

## Run an evaluation

It needs a Groq and a Serper key in `.env` and the installed package (`pip install -e .`). It uses the daily quota of
both models, so a complete run can take more than one day on a free plan.

```bash
python -m evals check-topics            # do the sources still say it?
python -m evals generate --run my-run   # write the reports
python -m evals score --run my-run      # score them
python -m evals report --run my-run     # print the tables
```

- Add `--set dev` to the first three commands for the development topics.
- `generate` writes the reports of the current engine. `--topics` limits it to some topic ids, `--depth` and `--model`
  change the run.
- `generate` and `score` save one file for each report under `evals/results/my-run/` and skip what is there. When the
  quota is used up they stop with the exit code 3; the same command goes on later. A report that was stopped in the
  middle goes on where it was: what it had asked and got is kept in `unfinished/` until it is done.
- `generate` also stops while 30 requests of the day are left, so that a server with the same key keeps working.
  `--reserve` changes this number. The provider does not say how many tokens of the day are left, and these can end
  first: one report at standard depth needs about 30,000 tokens of `gpt-oss-120b`, and Groq's free plan has 200,000 a
  day. Write a few topics at a time (`--topics`) if a server uses the same key.
- `model_changes` in the file of a report names the model that took over for another one. Such a report measures a
  different team: delete it and write it again.
- `report --against gpt-oss-120b` adds the systems of an earlier run on the topics that both have.

Leave `OPENALEX_API_KEY` empty for a measurement, or set it for all runs that you compare: with it the Planner is also
asked whether papers help, and a run can read them. Articles on PubMed are always read through its official interface.

The files hold reports, verdicts, and the titles and addresses of the sources. Text of other people's pages is not
saved.
