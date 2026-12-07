# IntelliClaim

A tool-calling BI agent over a read-only DuckDB database, with deterministic
reporting helpers and evidence-bound answers. Submission evaluation is in
[evaluation/README.md](evaluation/README.md), and architecture/AI usage in
[DESIGN.md](DESIGN.md) ([two-page PDF](DESIGN.pdf)). Historical human live results
and fresh offline checks are reported separately; live reliability remains limited.
No model server or paid service is required for offline validation.

Prerequisites: Python 3.12 and uv. If uv is absent, install it in your own
Python tooling environment (`python3.12 -m pip install uv`); no model download is
needed. From the extracted project directory:

```bash
uv sync --locked
export CLAIMS_DB="$PWD/claims.duckdb"
uv run python run_sql.py --sql 'SELECT count(*) AS drugs FROM drug'
```

Obtain the supplied database separately; original assessment data is not included
in Git. CLAIMS_DB is required and must identify an existing local file. SQL output
preserves the assignment's `{ok, columns, rows}` or `{ok, error}` contract.
Optional TRACE_FILE receives JSONL tool-call/result events. Rejected SQL is
redacted, and execution errors omit SQL snippets and source values.

## Run the agent

Export your existing external model configuration in your own shell. Keep actual
credentials outside this workspace; `.env.example` documents variable names only.
The application does not implicitly load dotenv files. Once configured:

```bash
export CLAIMS_DB="$PWD/claims.duckdb"
uv run python run_agent.py --question "How many drugs are in the drug table?" --as-of 2026-11-30
```

The date is supplied per invocation; it is never taken from the system clock.
The two CLI interfaces and contract schemas are unchanged. Missing configuration,
API failure or exhausted limits produce an honest `unanswerable` JSON object,
not a fabricated analytical answer. No API credentials appear in traces/errors.

MODEL_BASE_URL must identify an HTTPS `/v1`-style Chat Completions base endpoint.
MODEL_NAME is mandatory; no model is hard-coded. The standard-library client
sends native function tools, `max_completion_tokens`, `stream=false` and, by
default, `store=false`. Choose a model/server supporting those Chat Completions fields;
models requiring a different API protocol are not supported by this adapter.
MODEL_TEMPERATURE is omitted unless explicitly configured. The configured
provider may still retain data under its policies; `store=false` is not a general
retention guarantee. Model calls receive the question, safe schema and bounded
analytical results, not API credentials or diagnosis-note values.

Groq's [Chat Completions reference](https://console.groq.com/docs/api-reference)
marks `store` unsupported, while documenting the token limit, function tools and
`tool_choice="auto"`. If your endpoint rejects this optional field, explicitly
set `MODEL_SEND_STORE=false` in your private configuration to omit it. The default
continues to send `store=false`; omission is explicit, with no automatic
parameter removal or change to tool schemas. Omitting a
parameter does not establish any provider's retention policy.

HTTP failures now expose allowlisted provider error codes/types, a recognized
top-level parameter name, and an application-authored description. Raw provider
messages, generated tool content, headers, request bodies and unknown metadata
are withheld. Cloudflare-style error arrays are scanned up to eight entries;
only explicitly allowlisted numeric codes and fixed content-type mismatch
descriptions are exposed. These diagnostics also appear in the agent's safe error/trace path.
For example, a rejection of `store` can identify that field; `tool_use_failed`
instead identifies a failed tool generation. Neither should be inferred solely
from HTTP 400. Diagnostic bodies are read within the bounded HTTP worker and
limited in size. No automatic attempt is made to change settings and try again.

A local open-weight model may be served through any already available compatible
tool-calling server; point MODEL_BASE_URL at its loopback `/v1` URL and set its
served MODEL_NAME. HTTP/keyless endpoints are allowed only on loopback. This
repository does not install or bundle a model server. Redirects are refused.

The model dynamically chooses among `get_catalogue`, `report_claims`,
`provider_inventory`, `diagnosis_ranking`, `run_sql` and `final_answer`. It can
inspect results and issue further queries. There are no question classifiers or
predefined question-to-SQL mappings. The prompt distills HUMANS.md and the approved
rules without including fixed EDA answers.

Finalization accepts only executed result identifiers; code attaches immutable
tables, actual SQL and mandatory semantic assumptions. Model-facing results contain
cells and typed metadata, while the ledger and local traces retain full provenance.
Money rounds after SQL aggregation. The preferred internal final-tool form is:

```json
{"status":"answered","answer":"The executed result follows.","result_ids":["r1"],"assumptions":[],"facts":[{"result_id":"r1","row":0,"column":"claim_count"}]}
```

Code renders facts with metric labels, units, groups and report scope. Existing
`{{r1:0:claim_count}}` references and simple typed count/money sentences remain
supported. `{{context:reference_date}}`, `{{context:today}}` and
`{{context:yesterday}}` use only the request date. Complete ISO and common English
dates, including ordinal days, are checked against their date role. Missing years,
invalid dates, wrong metrics/units/groups and unsupported numerical prose trigger
structured validation errors; use `facts` for richer wording. Request dates are
context, never a source for an analytical quantity. Methodological assumptions are
attached automatically and need not be repeated by the model.

Custom SQL aliases do not establish business meaning. An exact executed simple
table `count(*)` can be identified as a stored-row inventory; other custom results
use generic quoted column captions and retain the business-rule compliance
disclosure. These controls cover conservative factual forms, not arbitrary prose,
ranking claims, all languages or correct interpretation of every question.

Investigation requests use `tool_choice="auto"`, allowing further catalogue/SQL
calls even after a result exists. If the model completes without a tool call,
the next request explicitly selects the named `final_answer` function; public
assistant text is retained as an unvalidated draft. All final calls still pass
through the same ledger validation. An invalid final can return to investigation
within the existing repair cap. Finalization reminders list bounded cell pointers
from registered evidence and supported context-date syntax. Date-role, measure-kind
and reference errors receive specific repair hints. One additional corrective named
request is allowed per invocation if the first named request returns no native call.
Further noncompliance or another tool under named finalization yields honest
`unanswerable`; global step/deadline limits and the three-invalid-final cap stay unchanged.
Validated native tool-call history normalizes absent/null assistant content to
an empty string for compatible endpoints; existing strings, including whitespace,
and original tool-call IDs are preserved. Safe diagnostics distinguish absent,
null, string and other content types without recording text.
Private reasoning is not replayed, logged or used as evidence. The six tool
schemas are unchanged by this protocol recovery; an intermittent HTTP 400 still
requires live investigation rather than assuming this is a universal fix.

The SQL subset supports SELECT, CTEs, joins, grouping, windows, UNION and common
allowlisted analytical functions. It uses DuckDB's
[SQL syntax-tree serialization](https://duckdb.org/docs/preview/data/json/sql_to_and_from_json),
not keyword matching. Sources are rewritten to explicit safe-column projections;
the diagnosis note is unavailable to executed queries. Unknown constructs,
external functions, recursive queries, stored macros and sensitive dependencies
are rejected. Bare system-clock identifiers such as `CURRENT_DATE` and
`CURRENT_TIMESTAMP` are also rejected; custom SQL must use the supplied reference
date explicitly. Connections are read-only with external access/extension loading
disabled and configuration locked, following DuckDB's
[security controls](https://duckdb.org/docs/stable/operations_manual/securing_duckdb/overview).
This deliberately limited subset is not a claim to support arbitrary DuckDB SQL.

Deterministic Python usage (no model or API credentials needed):

```python
from semantic_layer import ClaimsAnalytics, get_catalogue

# Supply the reference date; helpers never read the system clock.
reports = ClaimsAnalytics(as_of)
monthly = reports.report(
    dimensions=("month",), measures=("claim_count", "net_amount"),
    period="last_n_months", months=12,
)
providers = reports.report(
    dimensions=("provider",), measures=("net_amount",), top=10,
)
diagnoses = reports.diagnosis_ranking()
inventory = reports.provider_inventory()
catalogue = get_catalogue()
all_claim_ids = reports.report(
    measures=("claim_count",), temporal_scope="inventory", status="all",
)
explicit_window = reports.report(
    measures=("claim_count",), start_date="2028-04-01", end_date="2028-04-30",
)  # Dates here are examples; both bounds are inclusive.
```

Reports return `columns`, `rows`, replayable executed `sql`, `assumptions`, and
internal `evidence` metadata. Ordinary reports remain approved and historical.
`temporal_scope="inventory"` removes the visit-date cutoff but does not change
status; request `status="all"` explicitly for all statuses. Explicit start/end dates
cannot be combined with inventory or relative periods and are not intersected
with a historical cutoff. All modes preserve latest-version selection across loads.
Ambiguous inventory questions should clarify scope; explicit requests need no
additional clarification. Physical stored version counts use SQL row counts,
not the latest-claim helper. Inventory identity counts permit undated visits;
historical reports still reject missing visit dates.
Money retains calculation precision here; the agent's final ledger rounds money
for presentation without changing SQL calculations and states possible displayed
group-rounding differences. Native totals require `native_currency="<code>"` and restrict claims
to that currency; whole-portfolio conversion into an arbitrary target currency
is not provided. Diagnoses count distinct claims and explicitly disclose overlap.
Quality conflicts raise DataQualityError rather than returning a partial total.
These helpers enforce reporting conventions. Agent custom SQL additionally must
produce aggregates; plain transaction-row dumps are rejected. This structural
check is data minimization, not formal anonymization. Custom aggregates can still
be analytically wrong despite satisfying SQL safety. Latest selection, joins,
conversion, unknown handling and fan-out remain model-guided for custom SQL;
returned assumptions disclose that distinction. Prefer semantic tools whenever
they support the requested measure. Mocked prompt-injection tests verify denied
capabilities, not universal live-model resistance to malicious database labels.

Monthly zero filling supports one monthly series or `("month", "country")` with
explicit `countries`. Other grouped reports return observed groups. Historical
load snapshots and historical child/dimension reconstruction are not provided.

Run the synthetic suite with the standard library (no test dependency):

```bash
uv run python -m unittest discover -s tests -v
```

To also compare the supplied database against independent handwritten SQL, set
CLAIMS_TEST_AS_OF to its specified reference date and run the same command:

```bash
CLAIMS_TEST_AS_OF=2026-11-30 uv run python -m unittest discover -s tests -v
```

Tests use scripted model responses, synthetic data and a local loopback HTTP
fixture, not a real hosted model. The loopback tests require permission to bind
an unprivileged local port. A mocked-HTTP contract-checker test drives the actual
CLI as a subprocess; it is not evidence of real LLM reasoning.
Without that date the seven supplied-data comparisons are explicitly skipped;
the synthetic suite still runs. SQL oracle definitions are in
[tests/oracles.sql](tests/oracles.sql); this is not a final agent pass-rate report.

The original contract checker can also run:

```bash
uv run python check_contract.py --db "$CLAIMS_DB"
```

Without model configuration it can still pass JSON/SQL plumbing checks while
the agent returns `unanswerable`. Do not mistake that for successful LLM execution.
With valid configuration it invokes the actual provider; this incurs your API
usage and sends only the question, safe metadata and analytical tool results.

For a reproducible offline check that explicitly overrides inherited model settings
with a keyless loopback mock and runs that same checker:

```bash
.venv/bin/python -B tests/offline_contract.py --db claims.duckdb --as-of 2026-11-30
CLAIMS_DB="$PWD/claims.duckdb" CLAIMS_TEST_AS_OF=2026-11-30 \
  .venv/bin/python -B -m unittest discover -s tests -p 'test_evidence.py' -v
```

The second command includes the permanent Round 005.3 regression matrix plus
scope, type/role attribution, recovery and cooldown tests. Dates are test inputs.

## Runtime limits and remaining scope

- Agent: twelve model turns by default, at most eight tool calls per response and
  forty-eight per request; default overall deadline 110 seconds, configurable up
  to 115. API waits/retries consume the same budget. MODEL_TIMEOUT_SECONDS limits
  each attempt; rate limits/transient server failures get at most two retries.
  At most two final-answer repairs follow the first invalid attempt, across the
  whole call; adding results does not reset the cap. Exhaustion is `unanswerable`.
  A no-tool completion gets named finalization and, if that named request has no
  native call, at most one corrective named request per invocation.
  Truncated/filtered no-tool responses stop without a recovery loop.
- Transport: valid `Retry-After` seconds/HTTP dates are respected. Documented Groq
  reset durations are used only for an exhausted quota; request headers describe
  daily requests, not RPM. A delay that cannot fit the remaining deadline stops
  the call. Missing 429 hints use bounded two/four-second backoff plus jitter.
  HTTP 400 is not retried. The intermittent `tool_use_failed` cause remains unresolved.
- SQL: ten seconds per execution, at most 500 result rows / 128 KB serialized
  result, 64 KB input SQL (16 KB for agent-generated custom SQL). Exceeding a cap
  yields an error, never a silently truncated analytical answer.
- DuckDB: 512 MB buffer memory, two threads, expression-depth limit, temporary
  spilling disabled. The buffer limit is not a strict whole-process RSS cap.
- A main-thread POSIX timer supplements deadline checks; SQL uses connection
  interruption and HTTP uses bounded waits. An abandoned HTTP I/O thread is a
  daemon and can linger until the underlying operation finishes. Non-POSIX or
  background-thread callers lack the POSIX watchdog. These are practical limits,
  not an OS-enforced CPU/RSS sandbox.
- Raw user/model messages and API bodies are not logged. Safe SQL, bounded results,
  validated final output, issue codes, failure stage, allowlisted finish reason and
  integer token usage may appear in TRACE_FILE. Model events also record the tool
  choice and content/reasoning presence flags without their text. Keep traces
  private and out of Git. Each call starts with
  a fresh conversation, tool router and result ledger.

## Submission evaluation and reproduction

```bash
export CLAIMS_DB="$PWD/claims.duckdb"
uv run python -m evaluation.run_eval
```

Default mode makes **no API calls**. It verifies five independent SQL oracles and
reproduces documented historical observations: 2 passes, 2 failures and 1 unavailable
result. These are mixed pre-005.11 records, **not a fresh score for the current model**.
The original later full-suite temporary artifacts were lost and cannot be recovered.
See `eval_summary.json` and `evaluation/results/historical_report.json` for provenance.
A correct intermediate query is not counted as a delivered answer.

For actual CLI evaluation, reviewers may explicitly select `--mode live`, using
an already configured provider and a fresh `--output-dir`; see the evaluation guide.
This is optional API usage, is not executed by setup/default evaluation/packaging,
and may consume quota. Saved-output replay requires no API. Offline tests verify
security, semantics and protocol plumbing, not hosted-model quality.

## Provider configuration

For the human-tested Cloudflare Workers AI model, use:

```bash
export MODEL_BASE_URL="https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/v1"
export MODEL_NAME="@cf/openai/gpt-oss-120b"
export MODEL_SEND_STORE=false
```

For Groq, use `https://api.groq.com/openai/v1` and `openai/gpt-oss-120b`, also with
`MODEL_SEND_STORE=false`. Export the matching `MODEL_API_KEY` privately in your
shell or approved secret manager. The application never reads a credential file.
Cloudflare live success has been demonstrated; native final-tool adherence is
intermittent. Groq was tested earlier; post-patch live regression is unverified.
Provider accounts/limits are external prerequisites; no paid upgrade is required.
The sole runtime dependency is DuckDB (locked to 2.0.1); Python's standard library
provides HTTP, JSON, testing and evaluation. Installation uses Python 3.12 and uv.
For a remote reviewer the original database is supplied separately by the assessor.

## Submission package

```bash
uv run python tools/package_submission.py
```

This builds `dist/intelliclaim-submission.zip`, a manifest and SHA-256 checksum from
an explicit allowlist of source, tests, setup/design and evaluation deliverables.
It includes all local uncommitted fixes, not just Git-tracked content. It excludes
original datasets/PDF/starter materials, credentials, `.git`, `.venv`, caches,
private live outputs and internal development logs. No Git commit, push or external
submission occurs. ZIP submission is allowed by the brief; a public repository is
preferred but optional. Run the setup commands after extracting the `intelliclaim/`
directory, and provide `CLAIMS_DB` plus private model settings to run live queries.
