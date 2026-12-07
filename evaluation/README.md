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

The CLI mode is named `historical`: it **replays recorded observations without
calling a provider**. It re-executes the independent SQL against a read-only
connection and checks the persisted expected figures. The current snapshot comes
from one complete human Cloudflare Workers AI run on **7 Dec 2026**, using
`@cf/openai/gpt-oss-120b`. Original answers, traces, question/date files, exit codes
and empty stderr files were checked offline. No extra authenticated requests were
made while verifying or replaying this run.

It prints PASS/FAIL per case and writes root `eval_summary.json` plus
`evaluation/results/historical_report.json`. Exit 0 means evaluation completed,
not that every case passed. Setup/oracle mismatches exit nonzero.

| Case | Reference date | Independent expected result | Verified human result | Delivery grade |
|---|---|---|---|---|
| T01: inventory | 2026-11-30 | 60,000, all dates/statuses | answered, 60,000; native final accepted | PASS |
| T02: last-month approved | 2026-11-30 | 1,775; October visits | answered, 1,775 and correct October window; native final accepted | PASS |
| T03: changed clock | 2026-09-15 | 1,818; August visits and September 15 reference | unanswerable; request timeout after invalid parameters and catalogue inspection; no result registered | FAIL |
| T04: native MYR and SGD | 2026-11-30 | 399; MYR 111,065.70; SGD 33,656.27 | correct aggregates registered, two date-role validation rejections, then repair request timed out | FAIL |
| T07: rejected quarter | 2026-11-30 | 1,260; July–September visits | correct count/scope registered; two named-final responses omitted native calls | FAIL |

**Observed delivery: 2/5 (40%), three failures, zero unavailable.** Each case was
attempted once in this run; internal model/tool rounds and validation repairs are
included. A timeout/generic unanswerable or correct intermediate result is never
a delivery pass. This is a single small run, not a reliability estimate across
repeated trials. T04's numeric intermediate result matches independent gold; it
does not establish successful delivery or universal custom-SQL correctness.

| Case | Model requests | Native calls reported | Native final calls / accepted | Recorded tokens |
|---|---:|---:|---|---:|
| T01 | 3 | 2 | 1 / 1 | 6,805 |
| T02 | 4 | 3 | 1 / 1 | 9,217 |
| T03 | 3 | 2 | 0 / 0 | at least 4,284 |
| T04 | 6 | 4 | 2 / 0 | at least 17,378 |
| T07 | 4 | 1 | 0 / 0 | 9,775 |

Recorded usage totals **47,459 tokens**. Timed-out request usage was not returned,
so that is a lower bound, not a complete billed total. No HTTP 429 appears in the
traces, and every recorded logical request used one HTTP attempt. Timeouts alone
do not establish whether network or provider latency was responsible. All five
CLI exits were 0 with empty stderr, demonstrating why process success alone is
not an analytical/delivery pass.

Public persistent artifacts:

- `historical_observations.json`: current verified aggregate snapshot.
- `results/historical_report.json`: default-mode scores.
- `results/cloudflare_rerun_review.json`: per-case safe diagnostics, scope,
  usage and original artifact hashes; no credentials/private reasoning/raw records.
- `results/cloudflare_rerun_replay/`: scores from replaying actual saved outputs.
- `previous/`: unchanged older mixed-run observations/reports, including their
  unavailable T07. Those are superseded by this complete run, not erased.

Original artifacts remain unchanged at the human's private location. A byte-exact
backup is also under ignored `evaluation/runs/cloudflare-2026-12-07-h282g2/`; neither
raw trace/answer collection is included in Git or the submission ZIP. To replay
that local backup without making API calls:

```bash
uv run python -m evaluation.run_eval --mode replay \
  --input-dir evaluation/runs/cloudflare-2026-12-07-h282g2 \
  --output-dir evaluation/results/cloudflare_rerun_replay \
  --summary evaluation/results/cloudflare_rerun_replay/eval_summary.json
```

ZIP/clean-checkout reviewers can reproduce the recorded scores with default mode,
without requiring the private original files. The public snapshot is derived
verified evidence, not a replacement raw model response. A separate earlier
ten-case temporary run is still lost; this new five-case run does not recover it
or claim its outcomes. `results/offline_tests.txt` and `results/offline_contract.txt`
remain separate evidence for local implementation checks, not live-model scores.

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
