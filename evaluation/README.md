# Submission evaluation

This is the assignment's small five-question evaluation. Questions are reused
from the existing manual suite; the implementation has not been tuned to these
answers. Expected figures are computed by readable independent SQL in
[`oracles.sql`](oracles.sql), then stored in [`expected_answers.json`](expected_answers.json).

## Reproduce without an API call

From the repository root, with the supplied database obtained separately:

```bash
uv sync --locked
export CLAIMS_DB="$PWD/claims.duckdb"
uv run python -m evaluation.run_eval
```

This **default historical mode never calls a provider**. It re-executes the SQL
oracles against a read-only connection, checks the persisted expected figures,
and evaluates observations transcribed from retained development logs.
It prints PASS/FAIL for each case, writes root `eval_summary.json` (including the
required `questions` and `passed` keys) and
`evaluation/results/historical_report.json`. Exit 0 means the evaluation finished,
not that every question passed. Setup/oracle mismatches exit nonzero.

| Case | Reference date | Expected status / figures | Retained historical outcome |
|---|---|---|---|
| T01: distinct inventory | 2026-11-30 | answered, 60,000 | passed in Round 005.9's later run; two earlier saved runs failed |
| T02: last-month approved | 2026-11-30 | answered, 1,775; October visits | passed after parameter/date repair in Round 005.10 |
| T03: reference-date change | 2026-09-15 | answered, 1,818; August visits, September 15 reference | unanswerable; correct intermediate count, final repair exhausted |
| T04: MYR and SGD | 2026-11-30 | answered, 399; MYR 111,065.70; SGD 33,656.27 | unanswerable; rejected SQL, then no native final |
| T07: previous-quarter rejected | 2026-11-30 | answered, 1,260; July–September visits | unavailable; no individual result retained |

**Recorded summary: 5 questions, 2 documented passes, 2 documented failures,
1 unavailable.** Four cases have observations. This is neither a fresh current-model
2/5 score nor a first-attempt reliability estimate. Records come from different
pre-005.11 human invocations; retries and failures are retained in
`historical_observations.json`. A successful intermediate SQL result never earns
a delivery pass. The missing case is printed FAIL/unavailable and is not silently
removed from the five-question denominator.

The later ten-case Cloudflare directory was temporary and is no longer available;
the human confirmed no backup exists. Its stale summary was not used or recreated.
No per-case figures, trace statistics or pass rate for that later run can be
verified. Earlier documented results were not relabeled as that run. No fresh
hosted-model evaluation was performed during final preparation, and offline tests
are not represented as live evaluation. `results/offline_tests.txt` and
`results/offline_contract.txt` record separate local validation.

## Opt-in real CLI evaluation

When the reviewer has configured an existing compatible provider/key privately,
the actual agent can be evaluated in one command:

```bash
uv run python -m evaluation.run_eval --mode live \
  --output-dir evaluation/runs/reviewer-01 \
  --summary evaluation/runs/reviewer-01/eval_summary.json
```

This explicitly executes all five questions via `run_agent.py`; it can consume
API quota and is **not** part of the default or packaging commands. Use only your
chosen free allowance if you do run it. No paid model or plan is required.
Outputs/traces remain in the selected persistent directory. Existing live answer
or trace files cause a setup error; select a fresh directory for another attempt.
Each question has a 120-second process timeout. Original artifacts are never
used as output destinations. No automatic rerun is performed by the evaluator.

To re-evaluate an existing directory containing `Txx.answer.json` and
`Txx.trace.jsonl`, without calling a provider:

```bash
uv run python -m evaluation.run_eval --mode replay \
  --input-dir evaluation/runs/reviewer-01 \
  --output-dir evaluation/results/reviewer-replay \
  --summary evaluation/results/reviewer-replay/eval_summary.json
```

Historical mode works only for its recorded database hash. For a deliberately
changed evaluation database, review SQL/data assumptions and explicitly regenerate
expected figures with `--write-expected` in replay/live mode; do not change gold
answers to accommodate agent output. Production code contains none of these
fixture answers/dates. The grader is an evaluation utility, not an agent tool.

## Scoring limits and review

Counts are exact; money tolerance is at most 0.01 after aggregation. Live/replay
checks require answered status, table values, SQL/assumptions, a matching accepted
native final event, and registered scope matching the expected status/window.
T03 also checks ISO reference-date disclosure. Scalar count aliases may vary;
T04 recognizes a small documented set in `run_eval.py`. Unrecognized aliases or
custom-SQL scope are conservatively marked for review, not automatically passed.

There is no LLM judge or keyword classifier. Automated checks cannot prove all
prose, arbitrary custom SQL or business semantics. Review the T04 query's net
amount, MYR filter, per-row rate division, latest-version order and rounding.
Review every extra assertion. Equivalent English date prose may need manual
review rather than an automatic pass. No safety failure or generic timeout counts
as a successful answer. Non-answer and sensitive-column behavior is covered by
the separate manual guide and offline negative tests, not claimed as a successful
hosted-model refusal benchmark here.

The current limitation is reliable delivery: conservative date/reference checks
and provider native-tool noncompliance can stop correct analytical work. SQL safety
also intentionally supports a subset. These limitations are disclosed rather
than hidden with higher iteration limits, prose fallbacks or last-result answers.
