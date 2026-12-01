-- Relationship measures use the latest loaded claim row without a date cutoff.
-- This is a diagnostic population, not an endorsed reporting policy.
-- name: foreign_key_coverage
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 links AS (
 SELECT 'claim.provider_id -> provider' AS relationship,provider_id IS NULL AS null_key,
 EXISTS(SELECT 1 FROM provider p WHERE p.provider_id=c.provider_id) AS matched FROM c
 UNION ALL SELECT 'claim.doctor_id -> doctor',doctor_id IS NULL OR trim(doctor_id)='',
 EXISTS(SELECT 1 FROM doctor d WHERE d.doctor_id=try_cast(c.doctor_id AS BIGINT)) FROM c
 UNION ALL SELECT 'claim_diagnosis.claim_id -> claim',claim_id IS NULL,
 EXISTS(SELECT 1 FROM claim c WHERE c.claim_id=d.claim_id) FROM claim_diagnosis d
 UNION ALL SELECT 'claim_diagnosis.icd_id -> ref_icd',icd_id IS NULL,
 EXISTS(SELECT 1 FROM ref_icd r WHERE r.icd_id=d.icd_id) FROM claim_diagnosis d
 UNION ALL SELECT 'claim_drug.claim_id -> claim',claim_id IS NULL,
 EXISTS(SELECT 1 FROM claim c WHERE c.claim_id=d.claim_id) FROM claim_drug d
 UNION ALL SELECT 'claim_drug.drug_id -> drug',drug_id IS NULL,
 EXISTS(SELECT 1 FROM drug r WHERE r.drug_id=d.drug_id) FROM claim_drug d
)
SELECT relationship,count(*) AS source_rows,count(*) FILTER (WHERE null_key) AS null_or_blank_keys,
 count(*) FILTER (WHERE matched) AS matched_rows,
 count(*) FILTER (WHERE NOT null_key AND NOT matched) AS nonnull_unmatched_rows
FROM links GROUP BY 1 ORDER BY 1;

-- name: unmatched_distinct_keys
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT 'provider' AS dimension,count(DISTINCT provider_id) AS unmatched_distinct_keys FROM c
WHERE provider_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM provider p WHERE p.provider_id=c.provider_id)
UNION ALL SELECT 'doctor',count(DISTINCT try_cast(doctor_id AS BIGINT)) FROM c
WHERE try_cast(doctor_id AS BIGINT) IS NOT NULL AND NOT EXISTS(SELECT 1 FROM doctor d WHERE d.doctor_id=try_cast(c.doctor_id AS BIGINT));

-- name: dimension_usage
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT 'provider' AS dimension,count(*) AS dimension_rows,
 count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM c WHERE c.provider_id=p.provider_id)) AS unused_rows FROM provider p
UNION ALL SELECT 'doctor',count(*),count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM c WHERE try_cast(c.doctor_id AS BIGINT)=d.doctor_id)) FROM doctor d
UNION ALL SELECT 'drug',count(*),count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM claim_drug c WHERE c.drug_id=d.drug_id)) FROM drug d
UNION ALL SELECT 'ref_icd',count(*),count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM claim_diagnosis c WHERE c.icd_id=d.icd_id)) FROM ref_icd d;

-- name: child_cardinalities
WITH c AS (SELECT DISTINCT claim_id FROM claim),
 d AS (SELECT claim_id,count(*) AS n,count(DISTINCT icd_id) AS distinct_codes FROM claim_diagnosis GROUP BY 1),
 r AS (SELECT claim_id,count(*) AS n,count(DISTINCT drug_id) AS distinct_codes FROM claim_drug GROUP BY 1)
SELECT 'diagnosis_rows' AS relationship,count(*) AS claims,
 count(*) FILTER (WHERE d.n IS NULL) AS zero_children,count(*) FILTER (WHERE d.n=1) AS one_child,
 count(*) FILTER (WHERE d.n>1) AS multiple_children,max(coalesce(d.n,0)) AS max_children,
 sum(coalesce(d.n,0)) AS child_rows,sum(coalesce(d.distinct_codes,0)) AS distinct_claim_code_pairs
FROM c LEFT JOIN d USING(claim_id)
UNION ALL SELECT 'drug_rows',count(*),count(*) FILTER (WHERE r.n IS NULL),count(*) FILTER (WHERE r.n=1),count(*) FILTER (WHERE r.n>1),max(coalesce(r.n,0)),sum(coalesce(r.n,0)),sum(coalesce(r.distinct_codes,0)) FROM c LEFT JOIN r USING(claim_id);

-- name: dimension_join_cardinalities
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT 'provider' AS dimension,(SELECT count(*) FROM c) AS source_claims,
 count(*) AS left_join_rows,count(p.provider_id) AS inner_join_rows,
 count(DISTINCT c.claim_id) AS distinct_claims_after_left_join
FROM c LEFT JOIN provider p ON c.provider_id=p.provider_id
UNION ALL SELECT 'doctor',(SELECT count(*) FROM c),count(*),count(d.doctor_id),count(DISTINCT c.claim_id)
FROM c LEFT JOIN doctor d ON try_cast(c.doctor_id AS BIGINT)=d.doctor_id;
