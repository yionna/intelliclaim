-- name: key_ranges
SELECT 'claim.claim_id' AS key,min(claim_id) AS minimum,max(claim_id) AS maximum,
 count(*) FILTER (WHERE claim_id<=0) AS nonpositive FROM claim
UNION ALL SELECT 'provider.provider_id',min(provider_id),max(provider_id),count(*) FILTER (WHERE provider_id<=0) FROM provider
UNION ALL SELECT 'doctor.doctor_id',min(doctor_id),max(doctor_id),count(*) FILTER (WHERE doctor_id<=0) FROM doctor
UNION ALL SELECT 'drug.drug_id',min(drug_id),max(drug_id),count(*) FILTER (WHERE drug_id<=0) FROM drug
UNION ALL SELECT 'ref_icd.icd_id',min(icd_id),max(icd_id),count(*) FILTER (WHERE icd_id<=0) FROM ref_icd;

-- name: doctor_name_collisions
WITH n AS (SELECT name,count(*) AS ids,count(DISTINCT specialty) AS specialties FROM doctor GROUP BY 1)
SELECT count(*) FILTER (WHERE ids>1) AS repeated_name_groups,
 sum(ids) FILTER (WHERE ids>1) AS doctors_in_repeated_name_groups,
 count(*) FILTER (WHERE specialties>1) AS names_across_specialties FROM n;

-- name: orphan_icd_impact
SELECT count(*) AS unmatched_link_rows,count(DISTINCT icd_id) AS unmatched_codes,
 count(DISTINCT claim_id) AS affected_claims,
 count(DISTINCT (claim_id,icd_id)) AS distinct_unmatched_pairs
FROM claim_diagnosis d WHERE NOT EXISTS(SELECT 1 FROM ref_icd r WHERE r.icd_id=d.icd_id);

-- name: missing_dimensions_overlap
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT p.provider_id IS NULL AS provider_unmatched,d.doctor_id IS NULL AS doctor_unmatched,count(*) AS claims
FROM c LEFT JOIN provider p ON p.provider_id=c.provider_id
LEFT JOIN doctor d ON d.doctor_id=try_cast(c.doctor_id AS BIGINT)
GROUP BY 1,2 ORDER BY 1,2;

-- name: currency_scaled_distributions
SELECT currency_code,count(*) AS rows,min(claim_amt/currency_rate) AS min_net_sgd,
 median(claim_amt/currency_rate) AS median_net_sgd,
 quantile_cont(claim_amt/currency_rate,.99) AS p99_net_sgd,
 max(claim_amt/currency_rate) AS max_net_sgd,
 count(*) FILTER (WHERE grand_total<>round(claim_amt*1.09,2)) AS not_exact_rounded_nine_percent
FROM claim GROUP BY 1 ORDER BY 1;

-- name: version_payload_distinctness
WITH v AS (
 SELECT claim_id,count(*) AS n,
 count(DISTINCT (provider_id,doctor_id,visit_date,approved_on,rejected_on,voided_on,currency_code,currency_rate,claim_amt,grand_total,visit_type)) AS payloads
 FROM claim GROUP BY 1
)
SELECT count(*) FILTER (WHERE n>1) AS revised_claims,
 count(*) FILTER (WHERE n>1 AND payloads=1) AS revised_claims_identical_business_payload,
 sum(n-payloads) AS excess_repeated_payload_rows FROM v;

-- name: approval_filter_order
WITH correct AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 wrong AS (SELECT * FROM claim WHERE approved_on IS NOT NULL AND voided_on IS NULL
 QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT (SELECT count(*) FROM correct WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS latest_then_approved,
 (SELECT count(*) FROM wrong) AS approved_then_latest,
 (SELECT count(*) FROM wrong w JOIN correct c USING(claim_id) WHERE c.voided_on IS NOT NULL) AS resurrected_voided_claims;

-- name: rejection_definition_sensitivity
WITH c AS (SELECT * FROM claim WHERE loaded_at<cast($as_of AS DATE)+INTERVAL 1 DAY
 QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT count(*) FILTER (WHERE rejected_on IS NOT NULL) AS rejection_timestamp_present,
 count(*) FILTER (WHERE rejected_on IS NOT NULL AND approved_on IS NULL AND voided_on IS NULL) AS rejection_only,
 count(*) FILTER (WHERE rejected_on IS NOT NULL AND visit_date>=date_trunc('quarter',cast($as_of AS DATE))-INTERVAL 3 MONTH
 AND visit_date<date_trunc('quarter',cast($as_of AS DATE))) AS previous_quarter_any_rejection,
 count(*) FILTER (WHERE rejected_on IS NOT NULL AND approved_on IS NULL AND voided_on IS NULL
 AND visit_date>=date_trunc('quarter',cast($as_of AS DATE))-INTERVAL 3 MONTH
 AND visit_date<date_trunc('quarter',cast($as_of AS DATE))) AS previous_quarter_rejection_only
FROM c;

-- name: orphan_rates_by_version_population
WITH p AS (SELECT 'all_versions' AS population,* FROM claim
 UNION ALL SELECT 'latest_by_reference',* FROM claim WHERE loaded_at<cast($as_of AS DATE)+INTERVAL 1 DAY
 QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT population,count(*) AS rows,
 count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM provider d WHERE d.provider_id=p.provider_id)) AS unmatched_provider,
 count(*) FILTER (WHERE doctor_id IS NULL OR trim(doctor_id)='') AS blank_doctor,
 count(*) FILTER (WHERE try_cast(doctor_id AS BIGINT) IS NOT NULL AND NOT EXISTS(SELECT 1 FROM doctor d WHERE d.doctor_id=try_cast(p.doctor_id AS BIGINT))) AS unmatched_numeric_doctor
FROM p GROUP BY 1 ORDER BY 1;

-- name: gross_rounding_followup
WITH d AS (SELECT grand_total-round(claim_amt*1.09,2) AS rounding_difference FROM claim)
SELECT count(*) AS rows,count(*) FILTER (WHERE rounding_difference<>0) AS nonzero_differences,
 min(rounding_difference) AS minimum_difference,max(rounding_difference) AS maximum_difference,
 count(*) FILTER (WHERE abs(rounding_difference)>.01) AS differences_over_one_cent FROM d;

-- name: drug_pair_value_variation
WITH p AS (SELECT claim_id,drug_id,count(*) AS n,count(DISTINCT qty) AS quantities,count(DISTINCT cost) AS costs FROM claim_drug GROUP BY 1,2)
SELECT count(*) FILTER (WHERE n>1) AS repeated_pairs,
 count(*) FILTER (WHERE n>1 AND quantities>1) AS repeated_pairs_with_different_quantities,
 count(*) FILTER (WHERE n>1 AND costs>1) AS repeated_pairs_with_different_costs FROM p;

-- name: claim_measure_by_currency_latest
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT currency_code,count(*) AS latest_claims,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved_by_presence
FROM c GROUP BY 1 ORDER BY 1;
