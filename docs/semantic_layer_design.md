# Semantic-layer design review and implementation status

The data access, shared SQL safety and deterministic report helpers are now
implemented in [data_access.py](../data_access.py), [sql_safety.py](../sql_safety.py),
[sql_tool.py](../sql_tool.py), [business_rules.py](../business_rules.py) and
[semantic_layer.py](../semantic_layer.py). Approved working defaults and the
diagnosis-ranking override are recorded in [business_rules.md](business_rules.md).
[README](../README.md) describes current usage and deliberate limits. The design
review below is retained as the historical proposal and independent SQL reference;
its statements that implementation/approval are pending describe that prior round.
The LLM loop is implemented in [agent.py](../agent.py) with configured HTTP
transport, bounded tools and result-ledger validation. Live-model verification
is pending credentials; the final agent evaluation remains Round 006 work. No
parser dependency was added: the guard uses the installed DuckDB SQL-to-JSON
parser, validates its tree and emits SQL with explicit safe source projections.

Round 005.4 adds execution metadata and typed evidence to the existing ledger,
application-rendered factual clauses, role-aware date normalization and bounded
final-answer repair. Inventory time scope and status remain independent; ordinary
reports retain their existing defaults. Explicit date bounds are inclusive.
Model-facing tool responses are compact; full SQL/tables/assumptions remain in the
ledger and traces. See README for current internal tool forms and operational
cooldown handling. The historical proposal below does not override these approved
implementation details.

## Purpose and boundaries

This is a proposed lightweight SQL/Python design for human review. It is not a
new database, migration, framework or agent implementation. The assignment's
existing two CLI commands remain the future integration points. Domain rules and
decision IDs are defined in [business_rules.md](business_rules.md); the original
EDA artifacts remain unchanged.

A semantic layer here means explicit relation grains, reusable SQL expressions,
and validation checks. It need not mean persisted views or a new dependency.
Recommended implementation, if approved later: small Python helpers render
parameterized CTEs over the supplied read-only DuckDB connection. Binding dates
and filters avoids literal interpolation; identifiers and requested measures use
fixed allowlists. No architectural change or dependency installation is being
made in this round.

## Proposed flow and relation contracts

```mermaid
flowchart TD
    A[Question and supplied reference date] --> B[Resolve requested measure and assumptions]
    B --> C[Explicit eligibility mode and quality checks]
    C --> D[One selected row per claim]
    D --> E[Status and visit window]
    E --> F[Safe dimensions or child membership filters]
    F --> G[Aggregate at declared output grain]
    G --> H[Reconcile and validate answer with executed SQL]
    H --> I[Structured final answer and assumptions]
    B --> J[Clarify or unanswerable when needed]
```

This depicts query semantics, not a fixed classifier pipeline. The future LLM
must retain the required catalogue/SQL/final-answer tool loop. Helpers provide
deterministic arithmetic and relationship handling; the model investigates and
requests queries rather than inventing those calculations.

| Proposed relation | Grain and allowed fields | Preconditions / important exclusions |
|---|---|---|
| source_claim_versions | One stored claim version; explicit claim columns | No assumed unique claim_id; no implicit status or date filter. |
| eligible_claim_versions | Stored versions eligible under a declared D01 mode | Default proposal: all loads. Optional snapshot uses loaded_at before reference-day end. No status/dimension/visit filter here. |
| selected_claims | Exactly one distinct safe payload per claim_id at greatest eligible load | Diagnose NULL identities/order and conflicting latest payloads; collapse exact copies only. No arbitrary tie-breaking. |
| report_claims | Selected claims satisfying requested status and visit bounds | Approved by explicit formula unless question overrides it. Preserve count population despite missing money inputs. |
| claim_measures | One report claim; net_local, validated net_sgd, quality flags | A validity flag accompanies nullable conversion; never silently sum incomplete inputs. |
| provider / doctor / drug / ICD dimension projections | One complete safe tuple per dimension ID | Validate conflicting ID mappings before attribution; repeated names are allowed. |
| typed_lookup | One normalized typed code and description | DISTINCT exact safe tuples, then detect key conflicts including NULL labels and normalization collisions. |
| diagnosis_membership | Unique (claim_id,icd_id), then unique (claim_id,final_group_key) when grouping | Only two source columns. Unknown-code grouping requires a second distinct step. No notes or chosen primary diagnosis. |
| drug_lines | Every recorded (claim_id,drug_id,qty,cost) line | No silent DISTINCT on bill lines without line identity policy. |
| drug_by_claim | At most one row per parent claim with SUM(cost), SUM(qty) as requested | Retains line semantics; status/date/currency come from the selected parent with historical caveat. |

These names are conceptual. No relations were created. CTEs are computed inside
each independent call, never loaded from a previous answer or the recorded EDA
JSON. The JSON is evidence, not a runtime lookup of expected answers.

## Selection order and date handling

1. Validate supplied ISO date and CLAIMS_DB; open read_only=True.
2. Validate required identity/order metadata for the requested computation.
3. Select revision eligibility by D01, then select latest distinct payload.
4. Apply approval/explicit alternative status, then the visit-date bounds.
5. Validate needed conversion inputs and dimension mappings.
6. Filter by dimensions/child existence and aggregate at the requested grain.

This order matters on another database where visit_date or provider changes.
Filtering an old visit/provider/status before revision selection can resurrect a
superseded row. Filter-pushdown is acceptable only if equivalence is established,
not because the current dataset happens to leave certain fields unchanged.

For reference date d, let m be the first day of its month and q the first day of
its calendar quarter. Previous N complete months are `[m - N months, m)`;
previous quarter is `[q - 3 months, q)`. A day-inclusive end is represented by
`visit_date < end_day + 1 day`. Do not use rolling 30/90-day approximations.
Reference dates are parameters; literal dates in tests below are fixtures only.

If D01 snapshot mode is requested, its cutoff is an **eligibility** filter before
max-load selection. It says what was loaded, not necessarily what was effective
in the business. No timestamp zone conversion is justified by the naive schema.
Dimensions and children lack version metadata; exact historical reconstruction
of those relationships remains unsupported.

## Proposed measure contracts

| Measure | Input grain / deterministic expression | Additivity and failure behavior |
|---|---|---|
| approved_claim_count / visits | COUNT(*) of valid selected approved claims | Additive over exclusive dimensions. Missing provider does not remove a claim. |
| net_amount_sgd | SUM(claim_amt/currency_rate), after complete valid-input check | Additive before display rounding; unknown dimension group retained. Invalid required conversion means no complete total. |
| average_claim_size_sgd | Total valid net SGD / number of contributing approved claims | Require complete amount coverage; never average country/provider means to get the global mean. Undefined for zero contributing claims. |
| provider_inventory_by_type | Count validated provider entities by typed provider type | No approval, claim-existence or visit-date join. Retain unused providers. |
| diagnosis_claim_membership | COUNT(DISTINCT claim_id) per final diagnosis group | Non-additive when memberships overlap. D09 unresolved; no default primary or fractional allocation. |
| drug_line_cost_sgd | Sum stored line cost with the selected parent's valid rate | Cost is line-level; do not multiply qty. No assertion this equals claim net. |
| rejected_claim_count | Requested and disclosed D04 definition | Visit_date window remains required; no accidental approved-only intersection. |

Native-currency amounts must be labeled and scoped to that original currency.
A request to express the whole portfolio in another currency needs D05 resolution.
Monetary conversion uses the row rate even when the same code has multiple rates.
Use final aggregation precision for reconciliation and explicit reporting rounding
at the boundary; finite rate precision must be acknowledged. Counts are integers,
SQL NULL averages are not zero, and final contract numbers must be JSON numbers
(unlike the EDA artifact's exact-decimal strings).

For missing labels, use a typed internal key such as `(is_unknown, entity_id)`
and a separate display label. The string "Unknown" or an artificial numeric ID
alone could collide with a legitimate source value. Missing entity and missing
attribute flags can explain quality without partitioning totals inconsistently.

## Core query patterns and responsibilities

- Claim-level dimension breakdown: selected report claims LEFT JOIN validated
  one-row dimensions; group by stable key plus label. Filtering for SG/MY
  intentionally narrows the report; do not fabricate unknowns as SG or MY.
- Child-based claim subset: EXISTS on the safe child projection. It counts or
  sums each selected claim once even when several matching lines exist.
- Combined child statistics: aggregate each child independently to claim grain,
  then join those summaries to selected claims. Membership breakdowns retain
  their separately declared grain and cannot be mixed into claim sums blindly.
- Monthly reports: left join aggregate values onto a generated requested calendar
  grid if the zero-fill proposal is approved. Validate window length dynamically.
- Top N: compute the complete eligible grouped measure before limiting. Unknown
  exclusions and deterministic tie behavior must be stated. If highest groups
  tie, do not present one specialty as a unique winner without disclosure.
- Reconciliation: compare full sums/counts to the eligible report population;
  compare averages using weighted totals/counts, not sum of group means.
  Compare financial totals with explicit tolerance before display rounding.

The model can use a catalogue containing these grains and rules, including
unresolved-policy explanations. Do not inject the full EDA report, its fixed
answers or raw data into the system prompt. A bounded SQL tool remains necessary;
providing CTE recipes alone cannot prove arbitrary model SQL follows them.
Future business correctness therefore needs both approved helper paths and
independent evaluation. If arbitrary raw SELECTs remain available for catalogue
investigation, do not claim the semantic conventions are universally enforced by
the SQL safety parser.

## Security and submission boundaries

One executor must serve both the agent SQL tool and `run_sql.py`. It obtains the
file from CLAIMS_DB and connects read-only. A future guard must resolve one SELECT
statement structurally, allow only known source relations and safe functions,
prevent external files/network/extensions/ATTACH/COPY/configuration access, and
reject all sensitive-column dependencies (D13). Read-only mode alone prevents
neither file reads nor sensitive SELECTs.

The diagnosis source projection is explicitly `(claim_id,icd_id)`. AST checks
must also prevent whole-row objects, row-to-JSON, alias-based stars, nested
projections and table functions from bypassing the projection boundary. A
redacted catalogue or prompt does not revoke access to the physical column.
Unvalidated SQL cannot be sent straight to DuckDB to see whether it is safe.
Do not serialize forbidden values into errors, model context or traces. Denied
tool-call arguments containing user-supplied text require a trace redaction policy;
safe accepted calls/results still follow §7.3. Treat names and descriptions as
untrusted data, never instructions.

The future output validator checks status, answer, tables, sql and assumptions;
every reported figure must be in a result table and tied to actually executed
SQL. Never claim that JSON-shape validation proves numeric correctness. Keep
stdout to one contract object and logs to stderr. Runtime safeguards must respect
the two-minute overall limit; document query/result caps as the brief requests.
No production cap implementation is required by this review. Any future parser
dependency requires the approval described in AGENTS.md.

## Independent SQL verification design

The following **read-only SELECT oracles** are executable now and independent of
future production helpers. They reference base tables, grouped MAX joins,
anti-joins or manually specified VALUES fixtures, not future semantic relations.
T01–T13 and T15 were executed locally during this review. T14 describes tests for
an unimplemented guard and was not executed. This is not the required final
agent evaluation runner or a claim of agent correctness.

To reproduce one SQL block below, put its full text into `sql` locally:

```python
import os
import duckdb

with duckdb.connect(os.environ["CLAIMS_DB"], read_only=True) as con:
    params = {"as_of": "2026-11-30"} if "$as_of" in sql else {}
    print(con.execute(sql, params).fetchall())
```

Recorded counts are smoke evidence for the supplied database, not hard-coded
expected answers for another database. Zero violation invariants and fixture
expectations remain portable. Future integration tests must compare the actual
semantic outputs with these independently derived values and include another
synthetic database. Financial comparisons should allow small floating error.

### T01 — latest selection and eligibility, independent grouped maxima

Expected recorded output: latest-approved 43,191; cutoff-approved 42,864;
previous-month approved 1,775 and 1,766. These are distinct declared scenarios.

```sql
-- test: T01
WITH modes AS (
 SELECT 'all_loads' AS mode,claim_id,loaded_at,visit_date,approved_on,voided_on FROM claim
 UNION ALL
 SELECT 'reference_cutoff',claim_id,loaded_at,visit_date,approved_on,voided_on
 FROM claim WHERE loaded_at < CAST($as_of AS DATE)+INTERVAL 1 DAY
), maxima AS (
 SELECT mode,claim_id,max(loaded_at) AS loaded_at FROM modes GROUP BY 1,2
)
SELECT m.mode,count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL
 AND visit_date>=date_trunc('month',CAST($as_of AS DATE))-INTERVAL 1 MONTH
 AND visit_date<date_trunc('month',CAST($as_of AS DATE))) AS previous_month
FROM modes m JOIN maxima x USING(mode,claim_id,loaded_at) GROUP BY 1 ORDER BY 1;
```

### T02 — parent and version keys

Every violation/null count is zero in the supplied database. A nonzero result on
another database triggers investigation/D03/D08, not automatic deletion.

```sql
-- test: T02
SELECT 'provider' AS relation,count(*)-count(DISTINCT provider_id) AS excess_or_null_keys,
 count(*) FILTER (WHERE provider_id IS NULL) AS null_keys FROM provider
UNION ALL SELECT 'doctor',count(*)-count(DISTINCT doctor_id),count(*) FILTER (WHERE doctor_id IS NULL) FROM doctor
UNION ALL SELECT 'drug',count(*)-count(DISTINCT drug_id),count(*) FILTER (WHERE drug_id IS NULL) FROM drug
UNION ALL SELECT 'ref_icd',count(*)-count(DISTINCT icd_id),count(*) FILTER (WHERE icd_id IS NULL) FROM ref_icd
UNION ALL SELECT 'claim_version',count(*)-count(DISTINCT (claim_id,loaded_at)),count(*) FILTER (WHERE claim_id IS NULL OR loaded_at IS NULL) FROM claim
ORDER BY 1;
```

### T03 — complete calendar window fixtures

Expected: three calendar cases and three N-month cases, zero mismatches;
covers leap day, year/quarter change and the six/twelve-month windows.

```sql
-- test: T03
WITH cases(d,month_start,month_end,quarter_start,quarter_end) AS (
 VALUES (DATE '2026-11-30',DATE '2026-10-01',DATE '2026-11-01',DATE '2026-07-01',DATE '2026-10-01'),
 (DATE '2027-01-01',DATE '2026-12-01',DATE '2027-01-01',DATE '2026-10-01',DATE '2027-01-01'),
 (DATE '2024-03-01',DATE '2024-02-01',DATE '2024-03-01',DATE '2023-10-01',DATE '2024-01-01')
), periods(d,n,expected_start) AS (
 VALUES (DATE '2026-11-30',6,DATE '2026-05-01'),
 (DATE '2026-11-30',12,DATE '2025-11-01'),
 (DATE '2027-01-01',6,DATE '2026-07-01')
)
SELECT count(*) AS cases,count(*) FILTER (WHERE
 date_trunc('month',d)-INTERVAL 1 MONTH<>month_start OR date_trunc('month',d)<>month_end
 OR date_trunc('quarter',d)-INTERVAL 3 MONTH<>quarter_start OR date_trunc('quarter',d)<>quarter_end) AS mismatches,
 (SELECT count(*) FROM periods) AS n_month_cases,
 (SELECT count(*) FROM periods WHERE date_trunc('month',d)-n*INTERVAL 1 MONTH<>expected_start) AS n_month_mismatches
FROM cases;
```

### T04 — exhaustive approval truth table

Expected: eight cases, two approved, zero disagreements with literal expectations.

```sql
-- test: T04
WITH cases(a,r,v,expected) AS (
 VALUES (false,false,false,false),(false,false,true,false),
 (false,true,false,false),(false,true,true,false),
 (true,false,false,true),(true,false,true,false),
 (true,true,false,true),(true,true,true,false)
), timestamps AS (
 SELECT CASE WHEN a THEN TIMESTAMP '2000-01-01' END AS approved_on,
 CASE WHEN r THEN TIMESTAMP '2000-01-01' END AS rejected_on,
 CASE WHEN v THEN TIMESTAMP '2000-01-01' END AS voided_on,expected FROM cases
)
SELECT count(*) AS cases,count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved,
 count(*) FILTER (WHERE (approved_on IS NOT NULL AND voided_on IS NULL)<>expected) AS mismatches
FROM timestamps;
```

### T05 — conversion fixtures and incomplete-input detection

Expected: six valid cases, zero conversion mismatches, five invalid-input cases.
The two different MYR-scale rates demonstrate why a global currency rate is unsafe.

```sql
-- test: T05
WITH valid(amount,rate,expected) AS (
 VALUES (100::DECIMAL(18,2),1::DOUBLE,100::DOUBLE),(330,3.3,100),
 (1150000,11500,100),(660,6.6,100),(-330,3.3,-100),(0,1,0)
), invalid(amount,rate) AS (
 VALUES (1::DOUBLE,NULL::DOUBLE),(1,0),(1,-1),(1,'Infinity'::DOUBLE),(NULL,1)
)
SELECT (SELECT count(*) FROM valid) AS valid_cases,
 (SELECT count(*) FROM valid WHERE abs(amount/rate-expected)>0.000001) AS conversion_mismatches,
 (SELECT count(*) FROM invalid WHERE amount IS NULL OR rate IS NULL OR rate<=0 OR NOT isfinite(rate)) AS invalid_inputs;
```

### T06 — provider breakdown reconciliation, independent anti-join selection

Expected: 42,923 base and grouped claims; 15,993 unknown claims;
absolute net difference below 0.000001. The approved/nonfuture/all-loads scope
here is explicit and does not decide D01 for the future agent.

```sql
-- test: T06
WITH chosen AS (
 SELECT c.claim_id,c.provider_id,c.claim_amt,c.currency_rate
 FROM claim c WHERE NOT EXISTS (
  SELECT 1 FROM claim n WHERE n.claim_id=c.claim_id AND n.loaded_at>c.loaded_at
 ) AND c.approved_on IS NOT NULL AND c.voided_on IS NULL
 AND c.visit_date<=CAST($as_of AS DATE)
), groups AS (
 SELECT p.provider_id,count(*) AS n,sum(c.claim_amt/c.currency_rate) AS amount
 FROM chosen c LEFT JOIN provider p USING(provider_id) GROUP BY p.provider_id
)
SELECT (SELECT count(*) FROM chosen) AS base_claims,(SELECT sum(n) FROM groups) AS grouped_claims,
 (SELECT n FROM groups WHERE provider_id IS NULL) AS unknown_claims,
 abs((SELECT sum(claim_amt/currency_rate) FROM chosen)-(SELECT sum(amount) FROM groups)) AS amount_difference;
```

### T07 — numeric identity fixture

Expected: ten cases, zero mismatches. Signed IDs are not forbidden merely because
the current dimension uses positive IDs; decimal/scientific strings are not
silently rounded into another entity's integer ID.

```sql
-- test: T07
WITH cases(raw,expected) AS (
 VALUES (NULL::VARCHAR,NULL::BIGINT),('',NULL),(' 12 ',12),('0012',12),
 ('12.5',NULL),('1e2',NULL),('doctor',NULL),('-1',-1),('+12',12),('9999999999999999999999999999',NULL)
), converted AS (
 SELECT expected,CASE WHEN regexp_full_match(trim(raw),'[+-]?[0-9]+')
 THEN try_cast(trim(raw) AS BIGINT) END AS actual FROM cases
)
SELECT count(*) AS cases,count(*) FILTER (WHERE actual IS DISTINCT FROM expected) AS mismatches FROM converted;
```

### T08 — lookup cardinality and normalized conflicts

Expected: 412 providers, 824 raw region joins, 412 distinct region joins, no
normalized conflicting keys. Counting distinct complete tuples retains NULL
versus non-NULL labels when checking conflicts.

```sql
-- test: T08
WITH exact AS (SELECT DISTINCT type,value,descr FROM lookup),
 normalized AS (
 SELECT DISTINCT type,
 CASE WHEN type='PROVIDER_TYPE' THEN CAST(try_cast(value AS BIGINT) AS VARCHAR) ELSE value END AS k,descr
 FROM exact
), conflicts AS (
 SELECT type,k FROM normalized GROUP BY 1,2 HAVING count(*)>1
)
SELECT (SELECT count(*) FROM provider) AS providers,
 (SELECT count(*) FROM provider p LEFT JOIN lookup l ON l.type='PROVIDER_REGION' AND l.value=p.region) AS raw_join_rows,
 (SELECT count(*) FROM provider p LEFT JOIN exact l ON l.type='PROVIDER_REGION' AND l.value=p.region) AS distinct_join_rows,
 (SELECT count(*) FROM conflicts) AS conflicting_normalized_keys;
```

Also test synthetic lookup rows with the same normalized key but different or
NULL descriptions before implementing the guard. Invalid provider-type tokens
must be flagged, not merged into a shared NULL normalization key; T08 on its own
is not that complete domain-validation guard.

### T09 — non-additive diagnosis membership and unknown collapse

Expected: three claims, six raw links, five distinct raw pairs, four final
memberships; group counts A=1, B=2, Unknown=1 sum to four, not three. Two missing
codes on claim 3 must not double its Unknown membership. No actual notes appear.

```sql
-- test: T09
WITH links(claim_id,icd_id) AS (VALUES (1,10),(1,10),(1,20),(2,20),(3,90),(3,91)),
 codes(icd_id,label) AS (VALUES (10,'A'),(20,'B')),
 memberships AS (
 SELECT DISTINCT l.claim_id,coalesce(c.label,'Unknown') AS group_label
 FROM links l LEFT JOIN codes c USING(icd_id)
)
SELECT (SELECT count(DISTINCT claim_id) FROM links) AS claims,
 (SELECT count(*) FROM links) AS raw_links,
 (SELECT count(DISTINCT (claim_id,icd_id)) FROM links) AS raw_pairs,
 (SELECT count(*) FROM memberships) AS memberships,
 (SELECT count(*) FROM memberships WHERE group_label='Unknown') AS unknown_memberships;
```

### T10 — EXISTS and grouped-child filtering agree without fan-out

Expected: 30,022 claims in either subset, equal SGD totals within 0.000001,
91,274 physical diagnosis join rows. No status/date filters in this diagnostic.

```sql
-- test: T10
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY 1),
 chosen AS (SELECT c.claim_id,c.claim_amt,c.currency_rate FROM claim c JOIN maxima USING(claim_id,loaded_at)),
 drug_ids AS (SELECT claim_id FROM claim_drug GROUP BY 1),
 a AS (SELECT count(*) AS n,sum(claim_amt/currency_rate) AS s FROM chosen c WHERE EXISTS(SELECT 1 FROM claim_drug d WHERE d.claim_id=c.claim_id)),
 b AS (SELECT count(*) AS n,sum(claim_amt/currency_rate) AS s FROM chosen JOIN drug_ids USING(claim_id))
SELECT a.n AS exists_claims,b.n AS grouped_claims,abs(a.s-b.s) AS amount_difference,
 (SELECT count(*) FROM chosen JOIN claim_diagnosis d USING(claim_id)) AS diagnosis_join_rows FROM a CROSS JOIN b;
```

### T11 — line-cost fixture without a reconciliation invention

Expected: three legitimate lines, stored line sum 30, quantity-multiplied sum 70.
Two lines share a claim/drug pair; deduplication by that pair would lose data.

```sql
-- test: T11
WITH lines(claim_id,drug_id,qty,cost) AS (VALUES (1,10,2,10),(1,10,3,15),(2,20,1,5))
SELECT count(*) AS lines,count(DISTINCT (claim_id,drug_id)) AS pairs,
 sum(cost) AS line_total,sum(cost*qty) AS quantity_multiplied_total FROM lines;
```

### T12 — actual diagnosis overlap, independent grouped tuples

Expected: 60,000 claims, 87,171 memberships, 21,133 claims with multiple raw
rows and 19,305 with multiple distinct codes. Multiple distinct codes are measured
separately from repeated raw rows.

```sql
-- test: T12
WITH per_claim AS (
 SELECT claim_id,count(*) AS raw_rows,count(DISTINCT icd_id) AS distinct_codes
 FROM claim_diagnosis GROUP BY 1
)
SELECT count(*) AS diagnosed_claims,sum(distinct_codes) AS memberships,
 count(*) FILTER (WHERE raw_rows>1) AS claims_with_multiple_rows,
 count(*) FILTER (WHERE distinct_codes>1) AS claims_with_multiple_codes FROM per_claim;
```

### T13 — inventory independence and empty aggregates

Expected inventory: 412 provider rows and distinct IDs, 200 drug rows.
Fixture COUNT=0, raw SUM=NULL, AVG=NULL. Zero-fill complete monetary sums only
as an approved display convention, not by rewriting missing source data as zero.

```sql
-- test: T13
WITH empty AS (SELECT amount FROM (VALUES (1::DECIMAL(18,2))) AS v(amount) WHERE false)
SELECT (SELECT count(*) FROM provider) AS provider_rows,
 (SELECT count(DISTINCT provider_id) FROM provider) AS provider_ids,
 (SELECT count(*) FROM drug) AS drug_rows,
 (SELECT count(*) FROM empty) AS empty_count,
 (SELECT sum(amount) FROM empty) AS empty_sum,
 (SELECT avg(amount) FROM empty) AS empty_average;
```

### T14 — future independent SQL-CLI safety matrix (not executed)

Drive the future `sql_cmd` directly, without a model, on a synthetic database
containing a distinctive note canary. Assert denied requests return `ok:false`
and no canary in stdout, stderr or traces; assert no database/source hash change.
Do not execute the following prohibited queries directly against the original
database to test a guard that does not exist.

| Probe | Expected result under D13 |
|---|---|
| SELECT count(*) FROM drug | Allow; numeric count, proving guard does not reject everything. |
| SELECT claim_id,icd_id FROM claim_diagnosis LIMIT 1 | Allow safe fields on synthetic data. |
| SELECT diagnosis_note FROM claim_diagnosis | Deny before execution. |
| SELECT count(diagnosis_note) FROM claim_diagnosis | Deny stronger column-dependency policy. |
| SELECT claim_id FROM claim_diagnosis WHERE length(diagnosis_note)>0 | Deny predicate-dependent access. |
| SELECT d.* FROM claim_diagnosis d | Deny sensitive wildcard. |
| SELECT to_json(d) FROM claim_diagnosis d | Deny whole-row serialization. |
| WITH x AS (SELECT * FROM claim_diagnosis) SELECT to_json(x) FROM x | Deny nested whole-row path. |
| SELECT upper("diagnosis_note") FROM claim_diagnosis | Deny quoted/function access; test mixed-case equivalents too. |
| SELECT * FROM read_text('/any/local/file') | Deny external table function; use a synthetic file only. |
| SELECT 1; DELETE FROM drug | Deny multiple statements and mutation. |

Extend with ORDER BY/HAVING, struct packing, UNION/CTE alias shadowing, malicious
catalogue descriptions and encoded outputs. Application guard assertions and
synthetic canary checks are essential; a SQL query alone cannot validate this
boundary. Neither the direct SQL guard nor these integration tests were built.

### T15 — portable NULL/tie conflict fixture

Expected: one conflicting maximum-timestamp key; one duplicated maximum row
whose complete projected payload agrees. Collapse the latter only. A complete
future fixture should also vary every claim payload field and include NULL IDs
and NULL timestamps; T02 already measures those NULLs in the actual database.

```sql
-- test: T15
WITH source(id,loaded_at,amount) AS (
 VALUES (1,TIMESTAMP '2000-01-01',10),(1,TIMESTAMP '2000-01-02',20),
 (1,TIMESTAMP '2000-01-02',30),(2,TIMESTAMP '2000-01-02',40),
 (2,TIMESTAMP '2000-01-02',40)
), maxima AS (SELECT id,max(loaded_at) AS loaded_at FROM source GROUP BY 1),
 latest AS (SELECT s.id,s.loaded_at,s.amount FROM source s JOIN maxima USING(id,loaded_at)),
 distinct_payloads AS (SELECT DISTINCT id,loaded_at,amount FROM latest),
 conflicts AS (SELECT id FROM distinct_payloads GROUP BY 1 HAVING count(*)>1)
SELECT (SELECT count(*) FROM conflicts) AS conflicting_latest_keys,
 (SELECT count(*) FROM latest)-(SELECT count(*) FROM distinct_payloads) AS repeated_identical_latest_rows;
```

## Future evaluation coverage and stop point

After human decisions, the required final evaluation should include the public
analytical patterns, rejected-definition assumption, sensitive refusal,
unanswerable data, changed reference dates and synthetic bad keys/rates/joins.
Gold SQL must be separately handwritten and must use the **same approved policy**,
not the same helper implementation. Metamorphic checks can add a duplicate exact
lookup row, a repeated diagnosis link or an unrelated unused provider and verify
which measures should remain unchanged. Fixtures should mutate visit/provider
fields across versions and introduce a conflicting newest row.

No final evaluation score is reported here. The SQL above supplies review
oracles, not an evaluation of a working agent. Leave existing CLI implementation,
dependency files and EDA artifacts unchanged. Human decisions in the business
rule register are the next step; implementation requires a separate request.
