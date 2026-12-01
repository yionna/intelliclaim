-- name: candidate_keys
SELECT 'claim.claim_id' AS candidate, count(*) AS rows, count(DISTINCT claim_id) AS distinct_nonnull,
 count(*) FILTER (WHERE claim_id IS NULL) AS nulls FROM claim
UNION ALL SELECT 'provider.provider_id',count(*),count(DISTINCT provider_id),count(*) FILTER (WHERE provider_id IS NULL) FROM provider
UNION ALL SELECT 'doctor.doctor_id',count(*),count(DISTINCT doctor_id),count(*) FILTER (WHERE doctor_id IS NULL) FROM doctor
UNION ALL SELECT 'drug.drug_id',count(*),count(DISTINCT drug_id),count(*) FILTER (WHERE drug_id IS NULL) FROM drug
UNION ALL SELECT 'ref_icd.icd_id',count(*),count(DISTINCT icd_id),count(*) FILTER (WHERE icd_id IS NULL) FROM ref_icd
UNION ALL SELECT 'ref_icd.icd_code',count(*),count(DISTINCT icd_code),count(*) FILTER (WHERE icd_code IS NULL) FROM ref_icd
UNION ALL SELECT 'lookup.(type,value)',count(*),count(DISTINCT (type,value)),count(*) FILTER (WHERE type IS NULL OR value IS NULL) FROM lookup
UNION ALL SELECT 'claim.(claim_id,loaded_at)',count(*),count(DISTINCT (claim_id,loaded_at)),count(*) FILTER (WHERE claim_id IS NULL OR loaded_at IS NULL) FROM claim
UNION ALL SELECT 'claim_diagnosis.(claim_id,icd_id)',count(*),count(DISTINCT (claim_id,icd_id)),count(*) FILTER (WHERE claim_id IS NULL OR icd_id IS NULL) FROM claim_diagnosis
UNION ALL SELECT 'claim_drug.(claim_id,drug_id)',count(*),count(DISTINCT (claim_id,drug_id)),count(*) FILTER (WHERE claim_id IS NULL OR drug_id IS NULL) FROM claim_drug
ORDER BY 1;

-- name: exact_duplicates_safe_tables
SELECT 'claim' AS table_name, (SELECT count(*) FROM claim) - count(*) AS excess_exact_rows
FROM (SELECT DISTINCT claim_id,provider_id,doctor_id,visit_date,approved_on,rejected_on,voided_on,currency_code,currency_rate,claim_amt,grand_total,visit_type,loaded_at FROM claim)
UNION ALL SELECT 'provider',(SELECT count(*) FROM provider)-count(*) FROM (SELECT DISTINCT provider_id,name,type,country_code,region FROM provider)
UNION ALL SELECT 'doctor',(SELECT count(*) FROM doctor)-count(*) FROM (SELECT DISTINCT doctor_id,name,specialty FROM doctor)
UNION ALL SELECT 'drug',(SELECT count(*) FROM drug)-count(*) FROM (SELECT DISTINCT drug_id,name,type FROM drug)
UNION ALL SELECT 'ref_icd',(SELECT count(*) FROM ref_icd)-count(*) FROM (SELECT DISTINCT icd_id,icd_code,descr FROM ref_icd)
UNION ALL SELECT 'lookup',(SELECT count(*) FROM lookup)-count(*) FROM (SELECT DISTINCT type,value,descr FROM lookup)
UNION ALL SELECT 'claim_drug',(SELECT count(*) FROM claim_drug)-count(*) FROM (SELECT DISTINCT claim_id,drug_id,qty,cost FROM claim_drug)
ORDER BY 1;

-- name: repeated_pairs
WITH d AS (SELECT claim_id,icd_id,count(*) AS n FROM claim_diagnosis GROUP BY 1,2),
 r AS (SELECT claim_id,drug_id,count(*) AS n FROM claim_drug GROUP BY 1,2)
SELECT 'diagnosis_pair' AS key, count(*) FILTER (WHERE n>1) AS repeated_groups,
 coalesce(sum(n-1) FILTER (WHERE n>1),0) AS excess_rows,max(n) AS max_multiplicity FROM d
UNION ALL SELECT 'drug_pair',count(*) FILTER (WHERE n>1),coalesce(sum(n-1) FILTER (WHERE n>1),0),max(n) FROM r;

-- name: lookup_key_duplicates
SELECT type,value,count(*) AS rows,count(DISTINCT descr) AS distinct_descriptions
FROM lookup GROUP BY 1,2 HAVING count(*)>1 ORDER BY 1,2;

-- name: name_uniqueness
SELECT 'provider' AS table_name, count(*) AS rows,count(DISTINCT name) AS distinct_names FROM provider
UNION ALL SELECT 'doctor',count(*),count(DISTINCT name) FROM doctor
UNION ALL SELECT 'drug',count(*),count(DISTINCT name) FROM drug
UNION ALL SELECT 'ref_icd.descr',count(*),count(DISTINCT descr) FROM ref_icd;
