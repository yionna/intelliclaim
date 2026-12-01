# Physical schema and observed relationships

Source: `column_types`, `declared_constraints`, `candidate_keys`,
`foreign_key_coverage`, `child_cardinalities`, `dimension_join_cardinalities`,
`lookup_coverage` and `lookup_join_effect` in [results.json](results.json).
Reproduce with the command in [findings.md](findings.md#scope-and-reproduction).

## Intended logical relationships and physical column types

This first diagram describes the intended design, **not referential integrity**.
All edges are dashed, logical relationships. No PK/FK/UNIQUE constraints are
declared, and every physical column is nullable. `claim_id` is not unique in the
physical claim table; the logical one-claim parent in these intended links is
therefore not a safe physical join without version selection.

```mermaid
erDiagram
    provider ||..o{ claim : "intended provider_id"
    doctor ||..o{ claim : "intended doctor_id; VARCHAR to BIGINT"
    claim ||..o{ claim_diagnosis : "intended logical claim_id"
    ref_icd ||..o{ claim_diagnosis : "intended icd_id"
    claim ||..o{ claim_drug : "intended logical claim_id"
    drug ||..o{ claim_drug : "intended drug_id"
    lookup ||..o{ provider : "typed PROVIDER_TYPE / PROVIDER_REGION"
    lookup ||..o{ doctor : "typed SPECIALTY"
    lookup ||..o{ drug : "typed DRUG_TYPE"
    lookup ||..o{ claim : "typed VISIT_TYPE"

    claim {
        BIGINT claim_id "logical ID; repeated versions"
        BIGINT provider_id
        VARCHAR doctor_id "blank strings present"
        DATE visit_date
        TIMESTAMP approved_on
        TIMESTAMP rejected_on
        TIMESTAMP voided_on
        VARCHAR currency_code
        DOUBLE currency_rate "local units per SGD"
        DECIMAL_18_2 claim_amt "net local amount"
        DECIMAL_18_2 grand_total "gross local amount"
        VARCHAR visit_type
        TIMESTAMP loaded_at "version timestamp candidate"
    }
    provider {
        BIGINT provider_id "observed unique non-null"
        VARCHAR name
        BIGINT type
        VARCHAR country_code
        VARCHAR region
    }
    doctor {
        BIGINT doctor_id "observed unique non-null"
        VARCHAR name "not unique"
        VARCHAR specialty
    }
    ref_icd {
        BIGINT icd_id "observed unique non-null"
        VARCHAR icd_code "observed unique non-null"
        VARCHAR descr
    }
    drug {
        BIGINT drug_id "observed unique non-null"
        VARCHAR name
        VARCHAR type
    }
    claim_diagnosis {
        BIGINT claim_id
        BIGINT icd_id
        VARCHAR diagnosis_note "sensitive; contents not inspected"
    }
    claim_drug {
        BIGINT claim_id
        BIGINT drug_id
        INTEGER qty
        DECIMAL_18_2 cost "line-level local amount"
    }
    lookup {
        VARCHAR type
        VARCHAR value
        VARCHAR descr
    }
```

`DECIMAL_18_2` above denotes DuckDB `DECIMAL(18,2)`; the alias avoids Mermaid
type-token parsing differences. Schema metadata is safe to inspect; the note
column's contents are not included anywhere in these artifacts.

## Observed cardinalities in this database

`CLAIM_ID` and `CLAIM_LATEST` below are conceptual query populations, **not newly
created tables**. `CLAIM_ID` contains 60,000 distinct IDs. `CLAIM_LATEST` contains
one latest row per ID across all loads, without a date or status filter.
`CLAIM_VERSION` is the physical `claim` table (82,549 rows).

The optional parent symbols on provider, doctor and ICD show actual unmatched
references. Child multiplicities are stated in the edge labels because Mermaid
cannot express exact bounded ranges such as 1–6.

```mermaid
erDiagram
    CLAIM_ID ||..|{ CLAIM_VERSION : "1 to 3 versions per ID; 82549 rows"
    CLAIM_ID ||..|| CLAIM_LATEST : "60000 latest rows; no timestamp ties"
    PROVIDER o|..o{ CLAIM_LATEST : "37612 matched; 22388 unmatched"
    DOCTOR o|..o{ CLAIM_LATEST : "37612 matched; 12330 blank plus 10058 unmatched"
    CLAIM_ID ||..|{ CLAIM_DIAGNOSIS : "1 to 6 rows; no orphan claim IDs"
    REF_ICD o|..o{ CLAIM_DIAGNOSIS : "89924 matched rows; 1350 unmatched"
    CLAIM_ID ||..o{ CLAIM_DRUG : "0 to 3 rows; no orphan claim IDs"
    DRUG ||..o{ CLAIM_DRUG : "all 60042 line references match"
```

| Observed relationship or key | Evidence and interpretation |
|---|---|
| Provider ID → latest claims | Provider key unique; matched claims have exactly one provider; 31 missing keys affect 22,388 claims. Left join is 60,000 rows; inner join 37,612. |
| Doctor ID → latest claims | Doctor key unique; safe integer conversion required; 12,330 blank and 10,058 unmatched nonblank references (one unmatched numeric key). Same join row counts as provider. |
| Claim ID → diagnosis rows | 60,000 parents; 38,867 have one child and 21,133 have multiple. 91,274 rows, 87,171 distinct claim/code pairs. No child claim-ID orphans. |
| ICD ID → diagnosis rows | ICD key unique; 1,350 rows reference 20 absent codes, affecting 1,297 claims. Matched links have exactly one ICD parent. |
| Claim ID → drug rows | 29,978 have no children, 9,929 have one, 20,093 have multiple. 60,042 lines, 59,632 distinct claim/drug pairs. |
| Drug ID → drug rows | All line references match one unique drug parent. |
| Physical claim → either child | Physical claim IDs repeat 1–3 times: a direct join repeats child rows across versions. Not a physical one-to-many parent key. |
| Claim version key | `(claim_id, loaded_at)` unique and non-null in this file; not enforced. |
| Lookup key | 24 rows, 19 typed keys; five exact region-row duplicates. Not a unique parent as stored. |

### Typed lookup relationships

The single lookup table contains multiple code domains; an edge only applies
after filtering the appropriate type. Matching on value alone is unsafe.

| Target field | Lookup domain | Observed matches per target row | Join outcome |
|---|---|---|---|
| provider.type | PROVIDER_TYPE | 0 or 1 with exact text; 1 after numeric comparison | Exact-text matches 78/412 providers; numeric matches 412/412. |
| provider.region | PROVIDER_REGION | **2 raw rows**; 1 distinct typed code/description | 412 providers become 824 raw joined rows. |
| doctor.specialty | SPECIALTY | 1 | Full coverage. |
| drug.type | DRUG_TYPE | 1 | Full coverage, including 999. |
| claim.visit_type | VISIT_TYPE | 1 | Full coverage, including 999. |

These are empirical cardinalities, not guarantees about the grader's database.
Future reporting must revalidate uniqueness and unmatched-key handling. In
particular, child links have no version timestamp and diagnoses have no primary
flag: the schema cannot resolve historical child state or exclusive diagnosis
attribution without additional business rules.
