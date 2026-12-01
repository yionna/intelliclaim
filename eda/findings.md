# Claims database: exploratory findings

## Scope and reproduction

This report describes executed SQL over the supplied local database. It does not
clean data, create database objects, or implement reporting logic or an agent.
The recorded run used DuckDB **2.0.1** and the explicitly supplied reference date
**2026-11-30**. The runner never reads the system date.

From the repository root, using the existing environment:

```bash
CLAIMS_DB="$PWD/claims.duckdb" .venv/bin/python -B eda/run_eda.py --as-of 2026-11-30
```

No dependency installation or external service is needed. `--db` can override
`CLAIMS_DB`; `--output eda/another-run.json` preserves the recorded results when
exploring another date. The runner opens the file with `read_only=True`, checks
its SHA-256 before and after, and writes only an aggregate JSON artifact under
`eda/`. It runs 52 named SELECT investigations from ten numbered SQL files.
`PASS` means a query executed, not that the data passed a quality test.

[results.json](results.json) contains the complete column names and results for
every investigation, plus the database fingerprint and reference date. Decimal
results are strings there to preserve exact financial evidence. Floating-point
converted totals are approximate; the amounts below are rounded for display.
The SQL files are the authoritative definitions of every measurement.

To reproduce an individual named investigation, copy its SQL block into a local
Python session and bind the date if that block uses `$as_of`:

```python
import os
import duckdb

with duckdb.connect(os.environ["CLAIMS_DB"], read_only=True) as con:
    sql = "SELECT count(*) FROM claim WHERE visit_date > CAST($as_of AS DATE)"
    print(con.execute(sql, {"as_of": "2026-11-30"}).fetchall())
```

Only aggregate counts, distributions, and schema metadata were returned. For
`diagnosis_note`, only its null count/rate was computed; its content was never
projected, grouped, hashed, or inspected, including during duplicate checks.
No raw records were sent to external services. The database and all eight CSV
hashes were verified unchanged after the investigation.

### Population definitions

| Label | Exact meaning | Rows |
|---|---|---:|
| All versions | Every stored `claim` row | 82,549 |
| Latest, all loads | One row per `claim_id`, largest `loaded_at`, no date cutoff | 60,000 |
| Latest by reference | Filter `loaded_at < as_of + 1 day`, then select latest per ID | 60,000 |

Unless explicitly stated otherwise, relationship checks use **latest, all loads**;
column profiles and financial distributions use **all versions**. Child-table
counts use all stored child rows. These are diagnostic populations, not a chosen
business policy. No `(claim_id, loaded_at)` ties exist in this database.

## 1. Structure, size, missingness and distributions

Evidence: [01_structure.sql](queries/01_structure.sql), `table_sizes`,
`column_types`, `declared_constraints`, `categorical_distributions`, and
`numeric_distributions`; [02_column_profiles.sql](queries/02_column_profiles.sql),
`column_profiles`.

| Table | Rows | Columns | Observed grain |
|---|---:|---:|---|
| claim | 82,549 | 13 | Loaded claim version, not unique visit |
| claim_diagnosis | 91,274 | 3 | Diagnosis association; repeated claim/code pairs |
| claim_drug | 60,042 | 4 | Drug line; repeated claim/drug pairs |
| provider | 412 | 5 | Unique provider ID |
| doctor | 120 | 3 | Unique doctor ID |
| drug | 200 | 3 | Unique drug ID |
| ref_icd | 150 | 3 | Unique ICD ID and code |
| lookup | 24 | 3 | Typed code description; five duplicate rows |

**Confirmed:** All 37 columns are declared nullable. No primary-key, unique,
foreign-key or check constraints are declared. Actual uniqueness is evidence
about this dataset, not an enforced guarantee.

The only SQL-null columns are `claim.approved_on` (33,095; 40.0913%),
`rejected_on` (65,823; 79.7381%), and `voided_on` (77,748; 94.1841%).
However, `claim.doctor_id` contains 16,872 empty strings (20.4388% of stored
versions) despite zero SQL nulls. A zero-null profile alone misses this problem.
All other inspected nonsensitive strings have zero blanks.

Provider country counts are SG 206, ID 94, MY 66 and VN 46. Provider types are
1:249, 2:85, 101:45 and 201:33. Doctor specialties are 10:51, 20:16, 30:31 and
40:22. Drug types are 001:109, 002:81 and 999:10. Claim visit types are
1:65,827, 2:10,053 and 999:6,669. These are distributions of their respective
source tables; provider counts are not claim-volume distributions.

The stored local net amount ranges from 1.58 to 13,871,792.48, with pooled
median 123.00. This pooled monetary distribution mixes currencies and should
not be interpreted as a single-currency claim-size distribution. Drug quantity
ranges 1–10, median 6. Per-currency financial distributions appear in section 7.

**Implication / proposed handling:** Profile both NULL and blank values. Retain
the physical schema and data; define reporting grain before computing measures.
Use IDs for identity and currency-aware distributions for monetary comparisons.
The complete per-column profile is appended below; exact types also appear in
[schema.md](schema.md).

## 2. Candidate keys and duplicates

Evidence: [03_keys.sql](queries/03_keys.sql), all investigations;
[10_followup_checks.sql](queries/10_followup_checks.sql), `key_ranges`,
`doctor_name_collisions`, `version_payload_distinctness`, `drug_pair_value_variation`.

**Confirmed:** `provider_id`, `doctor_id`, `drug_id`, `icd_id` and `icd_code`
are unique and non-null in their dimension tables. Their integer IDs are positive.
`claim_id` spans 1–60,000 but is not unique in `claim`.
`(claim_id, loaded_at)` has 82,549 distinct, non-null tuples and is an observed
version-key candidate.

There are no exact full-row duplicates in claim, provider, doctor, drug, ref_icd
or claim_drug. Lookup has five excess exact duplicate rows: every region code
C/E/N/S/W appears twice with the same description. Its 24 rows represent only
19 distinct `(type,value)` keys; no duplicate key has conflicting descriptions.

| Child association | Distinct pairs | Repeated pair groups | Excess pair rows | Maximum multiplicity |
|---|---:|---:|---:|---:|
| claim/ICD | 87,171 | 4,048 | 4,103 | 5 |
| claim/drug | 59,632 | 409 | 410 | 3 |

The diagnosis-pair test intentionally excludes note content, so it does **not**
establish full-row diagnosis duplication. For drug lines, all 409 repeated pairs
have different costs and 372 also have different quantities. Calling those
rows erroneous duplicates is unsupported; they may represent separate lines.

Doctor names are not keys: 120 doctors have 98 distinct names; 18 repeated-name
groups cover 40 doctors, and 15 names occur across specialties. Grouping by name
can merge different doctors. Provider/drug names happen to be unique here.

**Proposed handling:** Use dimension IDs; select one claim version where required.
For diagnosis claim-frequency measures, count distinct claim IDs per diagnosis.
Do not blindly remove repeated drug pairs. Collapse exact lookup duplicates only
in a future reporting query after checking for conflicting descriptions. Ask for
stable child-line identifiers and the intended meaning of repeated associations.

## 3. Intended relationships, coverage and cardinality

Evidence: [04_relationships.sql](queries/04_relationships.sql),
`foreign_key_coverage`, `unmatched_distinct_keys`, `dimension_usage`,
`child_cardinalities`, `dimension_join_cardinalities`;
[10_followup_checks.sql](queries/10_followup_checks.sql), `orphan_icd_impact`,
`missing_dimensions_overlap`, `orphan_rates_by_version_population`.

| Intended link | Source rows | Matched rows | NULL/blank key | Nonblank unmatched |
|---|---:|---:|---:|---:|
| Latest claim → provider | 60,000 | 37,612 | 0 | 22,388 |
| Latest claim → doctor, integer conversion | 60,000 | 37,612 | 12,330 | 10,058 |
| Diagnosis association → claim ID | 91,274 | 91,274 | 0 | 0 |
| Diagnosis association → ICD | 91,274 | 89,924 | 0 | 1,350 |
| Drug line → claim ID | 60,042 | 60,042 | 0 | 0 |
| Drug line → drug | 60,042 | 60,042 | 0 | 0 |

There are 31 distinct missing provider keys and one distinct missing numeric
doctor key. Missing ICD references span 20 codes, 1,297 claims and 1,305 distinct
claim/code pairs. Every dimension row is used somewhere in the investigated
population; unused dimensions are not the cause of missing matches.

Both provider and doctor left joins retain 60,000 rows: matched dimension keys
are unique, so those joins do not multiply rows here. Inner joins retain only
37,612 claims each, dropping 37.3133%. The same 22,388 claims lack both provider
and doctor matches. **Hypothesis:** these omissions have a common upstream
cause; correlation alone cannot establish that cause.

Across all versions there are 30,815 unmatched provider references, 16,872 blank
doctor references and 13,943 unmatched nonblank doctor references. Latest by
reference has the same dimension coverage as latest across all loads here,
consistent with the observed absence of provider/doctor changes across revisions.

At the logical claim-ID grain, every claim has 1–6 diagnosis rows: 38,867 have
one and 21,133 have multiple. Drug lines are 0–3 per claim: 29,978 have none,
9,929 have one and 20,093 have multiple.

**Proposed handling:** Preserve unmatched claims using left joins and explicit
unknown groups. Distinguish missing doctor IDs from unmatched numeric IDs when
diagnosing quality. Validate join row counts on every target database; current
dimension uniqueness must not be assumed to persist. See [schema.md](schema.md)
for intended relationships versus observed cardinalities.

## 4. Identifier formats

Evidence: [05_identifiers_and_codes.sql](queries/05_identifiers_and_codes.sql),
`identifier_formats`, `code_format_quality`, `lookup_coverage`, `lookup_join_effect`.

**Confirmed:** `claim.doctor_id` is VARCHAR while `doctor.doctor_id` is BIGINT.
All nonblank claim doctor IDs are canonical digit strings: no surrounding
whitespace, nonnumeric values, or noncanonical integer forms were observed.
Safe integer conversion therefore fixes the type mismatch, but cannot fix the
12,330 missing and 10,058 unmatched doctor references in latest claims.

Provider type is BIGINT. Its values 1 and 2 correspond numerically to lookup
strings 001 and 002. Exact text matching recognizes only 78/412 providers;
typed numeric comparison recognizes all 412. This affects 334 providers.
Do not apply numeric normalization to all lookup domains: text codes and leading
zeroes may carry meaning outside this particular typed relationship.

Country codes are uppercase two-letter strings with no whitespace. No code
whitespace was found in the inspected lookup, specialty, drug-type or visit-type
columns. These checks do not prove that all code semantics are correct.

**Proposed handling:** Normalize only specified join domains using safe casts and
explicit blank treatment. Never rely on implicit cross-type conversions or names
as identifiers.

## 5. Temporal anomalies and record versioning

Evidence: [06_temporal.sql](queries/06_temporal.sql), all investigations;
[10_followup_checks.sql](queries/10_followup_checks.sql), `version_payload_distinctness`,
`approval_filter_order`.

**Confirmed:** 42,185 claim IDs have one version, 13,081 have two, and 4,734 have
three. Thus 17,815 claims have revisions and there are 22,549 excess version
rows. Among claim IDs, 4,246 change net and gross amounts; 16,054 change status
presence/timestamps. None change provider, doctor, visit date, currency, rate or
visit type in this database. These change counts overlap.

1,343 revised claims have identical business payloads across every version;
there are 2,935 excess repeated payload rows overall when ignoring `loaded_at`.
**Hypothesis:** some loads are replays. They are not exact duplicate rows because
load timestamps differ; the ingestion mechanism is unknown.

Visit dates span **2024-11-30 to 2099-12-21**. Relative to the reference day,
506 stored versions / 371 latest claims have future visits. Of the latest
claims, 203 fall in 2026-12 through 2027-09 and 168 in 2099. Those counts are
from the named `visit_month_distribution` results, not sampled records.

Loads span 2024-12-01 02:00:00 through 2026-12-02 02:00:00; 624 rows load after
the reference day. All-version approval/rejection/void timestamps after that day
number 389/93/49. All-version loads before visits number 506, approvals before
visits 308, rejections before visits 111 and voids before visits 29. No status
timestamp is later than its row's load, and no void precedes approval.
These are confirmed ordering observations; invalid entry versus legitimate
advance processing cannot be decided from the database alone.

| Population | Approved by timestamp presence | Approved, nonfuture visits | Approved visits in previous month (October 2026) |
|---|---:|---:|---:|
| All versions | 44,653 | 44,375 | 1,837 |
| Latest, all loads | 43,191 | 42,923 | 1,775 |
| Latest by reference | 42,864 | 42,665 | 1,766 |

The distinction changes real answers even when the distinct claim population
stays 60,000. Filtering approved rows **before** selecting the latest version
produces 44,413 claims rather than 43,191: it resurrects 1,222 latest-voided
claims. Revision transitions include 12,861 not-approved→approved and 1,222
approved→not-approved transitions.

Supporting SQL pattern (diagnostic; policy is unresolved):

```sql
WITH latest AS (
    SELECT * FROM claim
    WHERE loaded_at < CAST($as_of AS DATE) + INTERVAL 1 DAY
    QUALIFY row_number() OVER (
        PARTITION BY claim_id ORDER BY loaded_at DESC
    ) = 1
)
SELECT count(*)
FROM latest
WHERE approved_on IS NOT NULL AND voided_on IS NULL;
```

**Proposed handling / unresolved:** Choose and disclose whether reports show the
latest known state or the state loaded by the reference day. Date windows use
visit dates; load dates serve a different purpose. Define handling of future
visits and timestamp timezone/end-of-day boundaries. Validate key/timestamp ties
on another database and refuse arbitrary tie-breaking if conflicting. The
child tables have no load/version timestamp, so historic diagnosis/drug snapshots
cannot be reconstructed reliably from this schema.

## 6. Status overlaps and definitions

Evidence: [08_status.sql](queries/08_status.sql), all investigations;
[10_followup_checks.sql](queries/10_followup_checks.sql), `rejection_definition_sensitivity`.

| Latest-all-loads timestamp combination | Claims |
|---|---:|
| No approval, rejection or void | 5,971 |
| Rejection only | 6,037 |
| Approval, no rejection or void | 38,911 |
| Approval and rejection, no void | 4,280 |
| Approval and void, no rejection | 4,801 |

These five combinations cover all 60,000 latest claims. There is no explicit
status field. The supplied business definition says approved means
`approved_on IS NOT NULL AND voided_on IS NULL`; rejection does not override it.
The 4,280 overlapping approval/rejection claims therefore are **not a confirmed
business-rule violation**. Excluding them incorrectly reduces approved volume
from 43,191 to 38,911. No-status rows should not automatically be called pending
without an owner-approved definition.

For latest-by-reference, rejected timestamp presence counts 10,383 claims, while
rejection-only counts 6,152. Restricting visits to the previous complete quarter
(July–September 2026) gives 1,260 versus 700. **Unresolved:** does a rejection
report count any rejection timestamp, a current exclusive rejected state, or
rejection events? The schema and approval rule do not fully define this.

On this dataset, the reference-cutoff population has no status timestamps after
the reference day, so presence-based approval and effective-by-reference
approval both count 42,864. This coincidence does not prove the definitions
equivalent on another database.

## 7. Currency and financial checks

Evidence: [07_financial.sql](queries/07_financial.sql), all investigations;
[10_followup_checks.sql](queries/10_followup_checks.sql), `currency_scaled_distributions`,
`gross_rounding_followup`, `drug_pair_value_variation`, `claim_measure_by_currency_latest`.

| Currency | Stored versions | Latest claims | Observed rate, local units / SGD | Median net converted to SGD | P99 net SGD |
|---|---:|---:|---:|---:|---:|
| SGD | 44,471 | 32,374 | 1 | 60.21 | 380.71 |
| MYR | 18,674 | 13,558 | 3.3 | 59.80 | 382.06 |
| IDR | 19,404 | 14,068 | 11,500 | 60.16 | 396.63 |

**Confirmed checks with no violations:** currency rates have no NULL, nonpositive
or nonfinite values; each currency has one observed rate. Claim net and gross
amounts have no NULL, zero/negative net, negative gross, or gross-below-net rows.
Drug lines have no NULL/nonpositive quantities or NULL/negative/zero costs.
This is not proof that all positive amounts or exchange rates are correct.

The supplied rate definition implies `claim_amt / currency_rate` for SGD, and
the net amount is `claim_amt`, not `grand_total`. For approved nonfuture visits:

| Population | Claims | Net SGD | Gross SGD |
|---|---:|---:|---:|
| All versions | 44,375 | 3,657,371.84 | 3,986,537.06 |
| Latest, all loads | 42,923 | 3,534,124.89 | 3,852,197.81 |
| Latest by reference | 42,665 | 3,512,358.48 | 3,828,472.37 |

Multiplying by the rate produces approximately 111,447,622,909,598.50 for the
latest-all-loads population, rather than 3,534,124.89 SGD. Summing mixed local
currency values is also not a valid total.

Gross is close to a 9% uplift on net: 39 rows differ from
`round(claim_amt * 1.09, 2)`, all by -0.01. **Hypothesis:** a rounding convention
explains those differences. Do not infer a universal tax rule or classify those
39 rows as financial errors from this observation alone.

Drug costs sum to 6,604,331,900.03 in mixed local currencies; multiplying by qty
would instead give 36,243,922,586.26. Neither is a valid SGD aggregate. Cost is
specified as line-level, so multiplying by quantity would require a different
business definition. Of 30,022 claims with drugs, 16,736 have summed drug cost
above latest net and 15,720 above latest gross. **Confirmed discrepancy, cause
unresolved:** drug costs may not represent payable claim components, and children
have no version timestamps. Do not force reconciliation or drop lines.

All matched ID/MY/SG providers have claims in IDR/MYR/SGD respectively; 2,413
latest claims for VN providers use SGD. **Unresolved:** this may be intentional
billing; country alone must not be used to invent or replace currency codes.
Rates are constant here, but historical-rate correctness cannot be checked
without an external authoritative source (none was accessed).

**Proposed handling:** Convert per row using its explicit rate, preserve net/gross
semantics, and round at the agreed reporting boundary. Continue validating bad
rates on future inputs rather than silently dropping them. Assess monetary
outliers within currency or after conversion, not from pooled local amounts.

## 8. Lookup coverage and multiplicity

Evidence: [05_identifiers_and_codes.sql](queries/05_identifiers_and_codes.sql),
`lookup_coverage`, `lookup_join_effect`; [03_keys.sql](queries/03_keys.sql),
`lookup_key_duplicates`.

Every observed visit-type, specialty and drug-type code has exactly one typed
lookup match. Provider type has complete coverage after numeric normalization.
Every provider region has **two** raw lookup matches because of the exact
duplicate lookup rows. Joining provider to region lookup produces 824 rows from
412 providers; a distinct typed-code/description lookup yields 412.

**Proposed handling:** Always join on both lookup type and appropriately normalized
value. Check `(type,value)` uniqueness and description conflicts before joining.
Code 999 is present and covered in visit and drug types; it must not be treated
as an orphan simply because it looks like a sentinel. Any semantic relabeling
needs the typed description and agreed business meaning.

## 9. Double counting and reconciliation

Evidence: [09_fanout.sql](queries/09_fanout.sql), all investigations;
[05_identifiers_and_codes.sql](queries/05_identifiers_and_codes.sql), `lookup_join_effect`;
[10_followup_checks.sql](queries/10_followup_checks.sql), `approval_filter_order`.

| Operation on latest-all-loads claims | Output rows | Claim IDs |
|---|---:|---:|
| No child join | 60,000 | 60,000 |
| Left join diagnoses | 91,274 | 60,000 |
| Left join drugs | 90,020 | 60,000 |
| Left join both | 136,766 | 60,000 |
| Both child joins using all stored claim versions | 187,942 | 60,000 |

6,966 claims have multiple rows in both children. One claim can produce up to
18 joined rows. The predicted row count from child multiplicities was verified
against a physical join. Summing net SGD over all latest claims yields
4,971,457.75 before joins and 11,329,291.33 after both joins. These totals include
all statuses and visit dates solely to isolate the fan-out effect.

Diagnosis associations alone count 91,274 rows but 87,171 distinct claim/code
pairs over 60,000 claims. Joining diagnoses to all claim versions inflates the
association row count again to 125,603. `COUNT(DISTINCT claim_id)` can protect a
claim count, but does **not** repair a repeated financial sum. `SUM(DISTINCT
claim_amt)` is also invalid because unrelated claims can share an amount.

For latest-all-loads approved nonfuture visits, the provider breakdown is:

| Attribution | Claims | Net SGD |
|---|---:|---:|
| Known provider | 26,930 | 2,216,753.27 |
| Unknown provider | 15,993 | 1,317,371.62 |
| Total | 42,923 | 3,534,124.89 |

An inner join would silently omit the unknown amounts. Unknown groups preserve
reconciliation for single-attribution dimensions. A diagnosis breakdown is
different: claims may have multiple diagnoses, so distinct claim counts per
diagnosis are **not additive**. Requiring diagnosis groups to sum to claim totals
needs an attribution policy (primary diagnosis, fractional attribution, or an
explicitly non-additive report); this schema has no primary-diagnosis marker.

**Proposed handling:** Select claim grain first; aggregate child measures to the
required grain before joining; use `EXISTS` for child-based filters; preserve
unknown dimension groups. Define multi-diagnosis attribution rather than silently
assigning a primary diagnosis or copying the entire amount into every group.

## 10. Questions to resolve before implementing reporting rules

These are proposals/questions, not implemented transformations:

1. Should `as_of` limit loaded revisions, or just visits and calendar windows?
   What timezone and effective-time semantics apply to status timestamps?
2. Are future visits invalid data or legitimate scheduled/preapproved activity?
   The far-future year 2099 suggests a data-quality issue, but its cause is unknown.
3. What does "rejected claims" mean when approval and rejection coexist?
4. Why are provider/doctor matches missing together? Should unknown labels
   distinguish invalid IDs from absent IDs?
5. Are repeated diagnosis links distinct coding events, and are repeated drug
   pairs distinct bill lines? Can stable association IDs be supplied?
6. How should diagnosis breakdowns reconcile, given multi-diagnosis claims and
   the absence of a primary-diagnosis flag?
7. Should drug costs reconcile with claim net/gross, and to which claim version?
8. What rounding convention, rate sourcing and non-SGD target-currency rules apply?
   The supplied per-claim SGD rate does not establish arbitrary cross-rate policy.
9. How should conflicting version ties or duplicate lookup descriptions be handled
   on another database? Current absence of conflicts is not an invariant.

No database corrections, reporting policies, cleaning pipeline, agent changes,
new dependencies, commits or pushes were made in this EDA round.

## Complete column profile

The following table is generated directly from `column_profiles` in the recorded
results. Blank counts apply to nonsensitive strings only; `—` means not measured
or not applicable. Distinct counts exclude SQL NULL. Sensitive text distinctness
and blankness were intentionally not measured.

| Table | Column | Type | NULL count | NULL % | Blank count | Distinct non-NULL |
|---|---|---|---:|---:|---:|---:|
| claim | approved_on | TIMESTAMP | 33095 | 40.0913 | — | 732 |
| claim | claim_amt | DECIMAL(18,2) | 0 | 0 | — | 38790 |
| claim | claim_id | BIGINT | 0 | 0 | — | 60000 |
| claim | currency_code | VARCHAR | 0 | 0 | 0 | 3 |
| claim | currency_rate | DOUBLE | 0 | 0 | — | 3 |
| claim | doctor_id | VARCHAR | 0 | 0 | 16872 | 122 |
| claim | grand_total | DECIMAL(18,2) | 0 | 0 | — | 38790 |
| claim | loaded_at | TIMESTAMP | 0 | 0 | — | 732 |
| claim | provider_id | BIGINT | 0 | 0 | — | 443 |
| claim | rejected_on | TIMESTAMP | 65823 | 79.7381 | — | 732 |
| claim | visit_date | DATE | 0 | 0 | — | 1003 |
| claim | visit_type | VARCHAR | 0 | 0 | 0 | 3 |
| claim | voided_on | TIMESTAMP | 77748 | 94.1841 | — | 730 |
| claim_diagnosis | claim_id | BIGINT | 0 | 0 | — | 60000 |
| claim_diagnosis | diagnosis_note | VARCHAR | 0 | 0 | — | — |
| claim_diagnosis | icd_id | BIGINT | 0 | 0 | — | 170 |
| claim_drug | claim_id | BIGINT | 0 | 0 | — | 30022 |
| claim_drug | cost | DECIMAL(18,2) | 0 | 0 | — | 29222 |
| claim_drug | drug_id | BIGINT | 0 | 0 | — | 200 |
| claim_drug | qty | INTEGER | 0 | 0 | — | 10 |
| doctor | doctor_id | BIGINT | 0 | 0 | — | 120 |
| doctor | name | VARCHAR | 0 | 0 | 0 | 98 |
| doctor | specialty | VARCHAR | 0 | 0 | 0 | 4 |
| drug | drug_id | BIGINT | 0 | 0 | — | 200 |
| drug | name | VARCHAR | 0 | 0 | 0 | 200 |
| drug | type | VARCHAR | 0 | 0 | 0 | 3 |
| lookup | descr | VARCHAR | 0 | 0 | 0 | 19 |
| lookup | type | VARCHAR | 0 | 0 | 0 | 5 |
| lookup | value | VARCHAR | 0 | 0 | 0 | 16 |
| provider | country_code | VARCHAR | 0 | 0 | 0 | 4 |
| provider | name | VARCHAR | 0 | 0 | 0 | 412 |
| provider | provider_id | BIGINT | 0 | 0 | — | 412 |
| provider | region | VARCHAR | 0 | 0 | 0 | 5 |
| provider | type | BIGINT | 0 | 0 | — | 4 |
| ref_icd | descr | VARCHAR | 0 | 0 | 0 | 150 |
| ref_icd | icd_code | VARCHAR | 0 | 0 | 0 | 150 |
| ref_icd | icd_id | BIGINT | 0 | 0 | — | 150 |
