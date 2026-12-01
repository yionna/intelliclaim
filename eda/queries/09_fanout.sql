-- Multiplicity calculated from per-claim child counts avoids materializing cross products.
-- name: child_join_fanout
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 d AS (SELECT claim_id,count(*) AS n FROM claim_diagnosis GROUP BY 1),
 r AS (SELECT claim_id,count(*) AS n FROM claim_drug GROUP BY 1)
SELECT count(*) AS base_claims,sum(greatest(coalesce(d.n,0),1)) AS diagnosis_left_join_rows,
 sum(greatest(coalesce(r.n,0),1)) AS drug_left_join_rows,
 sum(greatest(coalesce(d.n,0),1)*greatest(coalesce(r.n,0),1)) AS both_left_join_rows,
 count(*) FILTER (WHERE d.n>1 AND r.n>1) AS claims_with_both_sides_multiple,
 max(greatest(coalesce(d.n,0),1)*greatest(coalesce(r.n,0),1)) AS max_join_rows_per_claim,
 sum(c.claim_amt/nullif(c.currency_rate,0)) AS base_net_sgd,
 sum(c.claim_amt/nullif(c.currency_rate,0)*greatest(coalesce(d.n,0),1)*greatest(coalesce(r.n,0),1)) AS fanout_net_sgd
FROM c LEFT JOIN d USING(claim_id) LEFT JOIN r USING(claim_id);

-- name: physical_child_join_validation
WITH c AS (SELECT claim_id FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT 'latest_claims_both_children' AS population,count(*) AS joined_rows,count(DISTINCT c.claim_id) AS claim_ids
FROM c LEFT JOIN claim_diagnosis d USING(claim_id) LEFT JOIN claim_drug r USING(claim_id)
UNION ALL SELECT 'all_versions_both_children',count(*),count(DISTINCT c.claim_id)
FROM claim c LEFT JOIN claim_diagnosis d USING(claim_id) LEFT JOIN claim_drug r USING(claim_id);

-- name: diagnosis_count_inflation
WITH c AS (SELECT claim_id FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 pairs AS (SELECT claim_id,icd_id FROM claim_diagnosis GROUP BY 1,2)
SELECT (SELECT count(*) FROM claim_diagnosis) AS raw_diagnosis_rows,
 (SELECT count(*) FROM pairs) AS distinct_claim_diagnosis_pairs,
 (SELECT count(DISTINCT claim_id) FROM claim_diagnosis) AS diagnosed_claims,
 (SELECT count(*) FROM claim cl JOIN claim_diagnosis d USING(claim_id)) AS joined_to_all_claim_versions,
 (SELECT count(*) FROM c JOIN claim_diagnosis d USING(claim_id)) AS joined_to_latest_claims;

-- name: provider_reconciliation
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 a AS (SELECT * FROM c WHERE approved_on IS NOT NULL AND voided_on IS NULL AND visit_date<=cast($as_of AS DATE))
SELECT count(*) AS total_approved_claims,count(p.provider_id) AS attributed_claims,
 count(*) FILTER (WHERE p.provider_id IS NULL) AS unknown_provider_claims,
 sum(a.claim_amt/nullif(a.currency_rate,0)) AS total_sgd,
 sum(a.claim_amt/nullif(a.currency_rate,0)) FILTER (WHERE p.provider_id IS NOT NULL) AS attributed_sgd,
 sum(a.claim_amt/nullif(a.currency_rate,0)) FILTER (WHERE p.provider_id IS NULL) AS unknown_provider_sgd
FROM a LEFT JOIN provider p USING(provider_id);
