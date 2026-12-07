# IntelliClaim

An independent personal portfolio project: an LLM-powered BI agent that answers
insurance-claims questions using read-only DuckDB SQL. Answers include executed
SQL and reporting assumptions. The agent can also ask for clarification, decline
a request or explain that it cannot answer.

Follow the numbered steps below from the project root. **Steps 1–5 require no
model API key and make no hosted-model calls.** Steps 6–7 configure and use a model.

## 1. Open the project

Clone the repository, then enter its directory:

```bash
git clone https://github.com/yionna/intelliclaim.git
cd intelliclaim
```

Alternatively, extract `intelliclaim-submission.zip` and open a terminal inside
its `intelliclaim/` directory. If you already have the project, use that directory
instead of cloning again. All following commands assume this working directory.

Prerequisites: **Python 3.12** and **uv**. If uv is not installed, install it in
your Python tooling environment:

```bash
python3.12 -m pip install uv
```

## 2. Place the database in the project root

**The database is not included in Git or the submission ZIP.** Obtain the supplied
`claims.duckdb` separately and copy or drag it into the project root, next to
`README.md` and `run_agent.py`:

```text
intelliclaim/
├── claims.duckdb          ← place the supplied file here
├── README.md
├── DESIGN.md
├── run_agent.py
├── run_sql.py
├── submission.json
├── pyproject.toml
└── ...
```

Use the existing DuckDB file; there is no need to rebuild it from the CSV files.
Keep the database out of Git—it is already ignored.

Check that the file exists, then export its absolute path:

```bash
test -f claims.duckdb && echo "Database found"
export CLAIMS_DB="$PWD/claims.duckdb"
```

If you do not see `Database found`, check the file's location/name before
continuing. `CLAIMS_DB` must point to an existing file. You may instead set
it to another supplied database with the same schema; root placement is a setup
convenience, not a path hard-coded in the agent.

## 3. Install the locked dependencies

```bash
uv sync --locked
```

The only runtime dependency is DuckDB, locked to **2.0.1**. HTTP, JSON, testing
and packaging use Python's standard library. `uv run` uses the project environment,
so activating `.venv` manually is optional.

## 4. Check database access without an LLM

```bash
uv run python run_sql.py --sql 'SELECT count(*) AS drugs FROM drug'
```

For the original supplied database, expect:

```json
{"ok": true, "columns": ["drugs"], "rows": [[200]]}
```

This checks local SQL execution only. Both this command and the agent's SQL tool
use the same safety guard and read-only connection. Writes and direct/indirect
access to `diagnosis_note` content are prohibited.

## 5. Run the offline verification and recorded evaluation

### Offline tests

With `CLAIMS_DB` still exported from step 2:

```bash
CLAIMS_TEST_AS_OF=2026-11-30 uv run python -m unittest discover -s tests -v
uv run python tests/offline_contract.py --db "$CLAIMS_DB" --as-of 2026-11-30
```

Previously verified results: **152 tests passed** and **7 contract checks passed,
0 failed**. These tests use synthetic data, independent SQL and mocked providers.
The contract checks require permission to bind a local loopback HTTP port. They
make no authenticated API calls, even if provider variables are already exported.

### Recorded live evaluation (replayed offline)

```bash
uv run python -m evaluation.run_eval
```

Default mode makes **no API calls**. It recomputes five independent SQL oracles
and replays the verified human Cloudflare run from **7 Dec 2026**. Expected output:

```text
PASS T01 passed
PASS T02 passed
FAIL T03 wrong_status
FAIL T04 wrong_status
FAIL T07 wrong_status
```

The human rerun delivered **2 correct answers out of 5 (40%)**, with **3 failures
and no missing cases**. T01 and T02 returned the correct 60,000 and 1,775. T03 and
T04 timed out; T07 omitted the required native final tool. T04 registered the
correct monetary totals and T07 registered 1,260 before delivery failed; neither
counts as a pass. This command replays saved observations and makes no new live
requests. One five-case run does not establish general model reliability.

The earlier separate ten-case temporary run remains unavailable; this new run is
not a reconstruction of those results. The previous mixed-run snapshot is
preserved in `evaluation/previous/`.

The command writes:

- `eval_summary.json` — required summary, including `questions`, `passed` and mode.
- `evaluation/results/historical_report.json` — latest recorded outcomes and provenance.
- `evaluation/results/cloudflare_rerun_review.json` — verified trace diagnostics and artifact hashes.

See [evaluation/README.md](evaluation/README.md) for the questions, expected values,
scoring limits, saved-output replay and optional live evaluation. Evaluation
completion returns exit 0 even when individual cases fail; inspect the results.

## 6. Configure a model provider

The agent uses an OpenAI-compatible **Chat Completions endpoint with native tool
calling**. Model, endpoint and credentials come from environment variables;
`.env.example` lists the supported settings and contains placeholders only.
The application does **not** automatically load `.env` files.

Choose **one** provider option below. Replace the Cloudflare account placeholder
with your own account ID if using Cloudflare.

### Option A: Cloudflare Workers AI

```bash
export MODEL_BASE_URL="https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/v1"
export MODEL_NAME="@cf/openai/gpt-oss-120b"
export MODEL_SEND_STORE=false
```

### Option B: Groq

```bash
export MODEL_BASE_URL="https://api.groq.com/openai/v1"
export MODEL_NAME="openai/gpt-oss-120b"
export MODEL_SEND_STORE=false
```

Set the **matching provider's API key** privately. For a single interactive Bash
or Zsh session, run these lines, type/paste the key when input waits, then press
Enter. Key input is hidden:

```bash
read -r -s MODEL_API_KEY
export MODEL_API_KEY
```

Alternatively, load your already-existing private configuration from outside the
repository through your own shell or secret manager. Never save real keys in the
project or commit them. Provider/database exports must be repeated in a new
terminal unless your private setup supplies them.

`MODEL_SEND_STORE=false` omits the optional `store` field; otherwise the default
sends `store=false`. Omission supports endpoints that reject that field and does
not establish a provider's retention policy. Model requests send native function
tools, `max_completion_tokens` and `stream=false`; temperature is omitted unless
`MODEL_TEMPERATURE` is set. The base URL ends in `/v1`, **not** `/chat/completions`.

A local compatible tool-calling server can also be used by setting its model name
and loopback `/v1` base URL. HTTP/keyless access is allowed only on loopback. No
model server is installed or bundled by this repository.

## 7. Ask a business question

**This step contacts your configured provider and consumes its API quota.**
With the database and provider variables exported:

```bash
uv run python run_agent.py \
  --question "How many approved claims were there last month?" \
  --as-of 2026-11-30
```

The correct count for this question on the original database is **1,775**, using
October visit dates. Live delivery can still fail as described below. Always pass
`--as-of`: relative periods use this reporting reference date, never the system
clock. Evaluation dates/figures are fixtures, not constants in the agent.

The command prints one JSON object with:

| Field | Meaning |
|---|---|
| `status` | `answered`, `clarify`, `declined` or `unanswerable` |
| `answer` | Business-facing response or explanation |
| `tables` | Numerical results; empty if no figures are returned |
| `sql` | SQL that produced the reported figures |
| `assumptions` | Reporting assumptions and disclosures |

Missing configuration, provider failure or exhausted limits produces an
`unanswerable` response rather than a fabricated figure. An HTTP success alone
is not an analytical pass.

### Optional: keep a private trace

Before running a question, create a fresh directory and export `TRACE_FILE`:

```bash
mkdir -p traces
trace_dir=$(mktemp -d "$PWD/traces/run.XXXXXX")
export TRACE_FILE="$trace_dir/agent.trace.jsonl"
```

The next agent call appends trace events there. Use a new directory for each
attempt to avoid mixing runs. Traces may contain executed SQL, bounded aggregate
results, validated responses and safe diagnostic metadata. Keep them private;
`traces/` and JSONL files are ignored by Git. Credentials, raw prompts/private
model reasoning and sensitive diagnosis-note values are not logged. Disable
tracing with `unset TRACE_FILE` when finished.

## 8. Prepare a submission ZIP, if needed

To create a portable source archive:

```bash
uv run python tools/package_submission.py
```

Outputs:

- `dist/intelliclaim-submission.zip`
- `dist/manifest.json`
- `dist/SHA256SUMS.txt`

The explicit allowlist includes source, tests, setup/design and evaluation files,
including local uncommitted changes. It excludes external database/CSV/reference
materials, private configuration, `.git`, `.venv`, caches, live traces and internal
development logs. Packaging makes no API call and does not commit, push or submit
anything. ZIP recipients must complete step 2 using the separately supplied DB.

## Troubleshooting and limitations

| Symptom | Action / interpretation |
|---|---|
| Missing database | Put `claims.duckdb` in the root and repeat step 2. Do not create an empty file. |
| Missing model configuration | Complete step 6 in the same terminal; an `.env` file is not loaded automatically. |
| HTTP 400 | Check the safe parameter/code diagnostic and endpoint compatibility. Do not infer a cause from status alone. |
| HTTP 401/403 | Check the selected provider, matching key and access privately. Do not print keys or request bodies. |
| HTTP 429 | Pause and respect the provider cooldown; avoid repeatedly rerunning the same query. |
| Missing native final or repair limit | The provider failed to produce a usable validated completion. A correct intermediate query is not a delivered answer. |
| Evaluation prints FAIL | Default mode replays the recorded run, including its failures; it does not run a new live test. |

Cloudflare end-to-end success has been demonstrated, but native final-tool
adherence is intermittent. Groq was tested earlier; post-patch live regression
remains unverified. Custom SQL supports a deliberate safe subset and may be
rejected. Safe SQL is not proof of business correctness; custom aggregates still
need rule review. Conservative numerical/date validation can reject otherwise
reasonable wording. These limitations are disclosed rather than hidden by
increasing limits or returning the last SQL result automatically.

Default limits are 12 model steps, a 110-second overall deadline, at most three
invalid final attempts and one additional corrective named request after a missing
native final. SQL is limited to 10 seconds and 500 rows / 128 KB per result.
Retries consume the same deadline. These are in-process safeguards, not a complete
production CPU/RSS sandbox. Model providers apply their own data-retention policies.

## Further reading

- [Design and AI usage](DESIGN.md) · [two-page design PDF](DESIGN.pdf)
- [Business rules and assumptions](docs/business_rules.md)
- [Semantic layer design](docs/semantic_layer_design.md)
- [Evaluation details](evaluation/README.md)

The production agent dynamically selects catalogue, guarded SQL, reporting and
final-answer tools; it has no fixed question classifier or answer cache. See the
design note for implementation details.

## Licensing

Original contributions to this independent personal portfolio project are licensed
under the [PolyForm Noncommercial License 1.0.0](LICENSE).

Copyright © 2026 [yionna](https://github.com/yionna), for original contributions over which I hold copyright.

Commercial use outside the permissions granted by the licence requires separate
written permission. See [NOTICE](NOTICE) for the required attribution.

This notice does not claim ownership of third-party materials or externally
supplied code. Those components remain subject to their respective licences and
existing obligations; this project's licence does not replace them. See
[Third-party notices](THIRD_PARTY_NOTICES.md) for scope and attribution.
