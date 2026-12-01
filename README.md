# IntelliClaim

Data access, guarded SQL and deterministic reporting helpers are implemented.
The LLM agent in `run_agent.py` remains the original placeholder. This is not yet
a completed agent submission or its required final evaluation.

Use Python 3.12 and the existing uv environment:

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

The SQL subset supports SELECT, CTEs, joins, grouping, windows, UNION and common
allowlisted analytical functions. It uses DuckDB's
[SQL syntax-tree serialization](https://duckdb.org/docs/preview/data/json/sql_to_and_from_json),
not keyword matching. Sources are rewritten to explicit safe-column projections;
the diagnosis note is unavailable to executed queries. Unknown constructs,
external functions, recursive queries, stored macros and sensitive dependencies
are rejected. Connections are read-only with external access/extension loading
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
```

Reports return `columns`, `rows`, replayable executed `sql`, and `assumptions`.
Money retains calculation precision here; the future final-answer layer should
round presentation totals without changing aggregation or hiding reconciliation
differences. Native totals require `native_currency="<code>"` and restrict claims
to that currency; whole-portfolio conversion into an arbitrary target currency
is not provided. Diagnoses count distinct claims and explicitly disclose overlap.
Quality conflicts raise DataQualityError rather than returning a partial total.
These helpers enforce reporting conventions; arbitrary raw SQL can still compute
semantically incorrect measures despite satisfying the security guard.

Monthly zero filling supports one monthly series or `("month", "country")` with
explicit `countries`. Other grouped reports return observed groups. Historical
load snapshots and historical child/dimension reconstruction are not provided.

Run the synthetic suite with the standard library (no test dependency):

```bash
uv run python -m unittest discover -s tests -v
```

To also compare the supplied database against independent handwritten SQL, set
CLAIMS_TEST_AS_OF to its specified reference date and run the same command.
Without that date the seven supplied-data comparisons are explicitly skipped;
the synthetic suite still runs. SQL oracle definitions are in
[tests/oracles.sql](tests/oracles.sql); this is not a final agent pass-rate report.

The original contract checker can also run:

```bash
uv run python check_contract.py --db "$CLAIMS_DB"
```

Its agent-trace warning is expected until the agent is implemented. Do not mistake
passing SQL/JSON contract checks for working natural-language answers. Query
timeouts/result-size caps remain future resource safeguards, not current claims.
