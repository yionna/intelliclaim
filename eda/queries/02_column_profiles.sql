-- Only the null count/rate is computed for diagnosis_note; its values are never projected,
-- grouped, hashed, measured for length, or transmitted.
-- name: column_profiles
SELECT 'claim' AS table_name, 'claim_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "claim_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "claim_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "claim_id") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'provider_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "provider_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "provider_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "provider_id") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'doctor_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "doctor_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "doctor_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "doctor_id" IS NOT NULL AND trim("doctor_id")='') AS blanks,
 count(DISTINCT "doctor_id") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'visit_date' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "visit_date" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "visit_date" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "visit_date") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'approved_on' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "approved_on" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "approved_on" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "approved_on") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'rejected_on' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "rejected_on" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "rejected_on" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "rejected_on") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'voided_on' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "voided_on" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "voided_on" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "voided_on") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'currency_code' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "currency_code" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "currency_code" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "currency_code" IS NOT NULL AND trim("currency_code")='') AS blanks,
 count(DISTINCT "currency_code") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'currency_rate' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "currency_rate" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "currency_rate" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "currency_rate") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'claim_amt' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "claim_amt" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "claim_amt" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "claim_amt") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'grand_total' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "grand_total" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "grand_total" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "grand_total") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'visit_type' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "visit_type" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "visit_type" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "visit_type" IS NOT NULL AND trim("visit_type")='') AS blanks,
 count(DISTINCT "visit_type") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim' AS table_name, 'loaded_at' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "loaded_at" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "loaded_at" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "loaded_at") AS distinct_nonnull
FROM "claim"
UNION ALL
SELECT 'claim_diagnosis' AS table_name, 'claim_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "claim_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "claim_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "claim_id") AS distinct_nonnull
FROM "claim_diagnosis"
UNION ALL
SELECT 'claim_diagnosis' AS table_name, 'icd_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "icd_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "icd_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "icd_id") AS distinct_nonnull
FROM "claim_diagnosis"
UNION ALL
SELECT 'claim_diagnosis' AS table_name, 'diagnosis_note' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "diagnosis_note" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "diagnosis_note" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 NULL::BIGINT AS distinct_nonnull
FROM "claim_diagnosis"
UNION ALL
SELECT 'claim_drug' AS table_name, 'claim_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "claim_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "claim_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "claim_id") AS distinct_nonnull
FROM "claim_drug"
UNION ALL
SELECT 'claim_drug' AS table_name, 'drug_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "drug_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "drug_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "drug_id") AS distinct_nonnull
FROM "claim_drug"
UNION ALL
SELECT 'claim_drug' AS table_name, 'qty' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "qty" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "qty" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "qty") AS distinct_nonnull
FROM "claim_drug"
UNION ALL
SELECT 'claim_drug' AS table_name, 'cost' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "cost" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "cost" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "cost") AS distinct_nonnull
FROM "claim_drug"
UNION ALL
SELECT 'doctor' AS table_name, 'doctor_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "doctor_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "doctor_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "doctor_id") AS distinct_nonnull
FROM "doctor"
UNION ALL
SELECT 'doctor' AS table_name, 'name' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "name" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "name" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "name" IS NOT NULL AND trim("name")='') AS blanks,
 count(DISTINCT "name") AS distinct_nonnull
FROM "doctor"
UNION ALL
SELECT 'doctor' AS table_name, 'specialty' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "specialty" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "specialty" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "specialty" IS NOT NULL AND trim("specialty")='') AS blanks,
 count(DISTINCT "specialty") AS distinct_nonnull
FROM "doctor"
UNION ALL
SELECT 'drug' AS table_name, 'drug_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "drug_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "drug_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "drug_id") AS distinct_nonnull
FROM "drug"
UNION ALL
SELECT 'drug' AS table_name, 'name' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "name" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "name" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "name" IS NOT NULL AND trim("name")='') AS blanks,
 count(DISTINCT "name") AS distinct_nonnull
FROM "drug"
UNION ALL
SELECT 'drug' AS table_name, 'type' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "type" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "type" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "type" IS NOT NULL AND trim("type")='') AS blanks,
 count(DISTINCT "type") AS distinct_nonnull
FROM "drug"
UNION ALL
SELECT 'lookup' AS table_name, 'type' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "type" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "type" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "type" IS NOT NULL AND trim("type")='') AS blanks,
 count(DISTINCT "type") AS distinct_nonnull
FROM "lookup"
UNION ALL
SELECT 'lookup' AS table_name, 'value' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "value" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "value" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "value" IS NOT NULL AND trim("value")='') AS blanks,
 count(DISTINCT "value") AS distinct_nonnull
FROM "lookup"
UNION ALL
SELECT 'lookup' AS table_name, 'descr' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "descr" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "descr" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "descr" IS NOT NULL AND trim("descr")='') AS blanks,
 count(DISTINCT "descr") AS distinct_nonnull
FROM "lookup"
UNION ALL
SELECT 'provider' AS table_name, 'provider_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "provider_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "provider_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "provider_id") AS distinct_nonnull
FROM "provider"
UNION ALL
SELECT 'provider' AS table_name, 'name' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "name" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "name" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "name" IS NOT NULL AND trim("name")='') AS blanks,
 count(DISTINCT "name") AS distinct_nonnull
FROM "provider"
UNION ALL
SELECT 'provider' AS table_name, 'type' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "type" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "type" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "type") AS distinct_nonnull
FROM "provider"
UNION ALL
SELECT 'provider' AS table_name, 'country_code' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "country_code" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "country_code" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "country_code" IS NOT NULL AND trim("country_code")='') AS blanks,
 count(DISTINCT "country_code") AS distinct_nonnull
FROM "provider"
UNION ALL
SELECT 'provider' AS table_name, 'region' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "region" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "region" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "region" IS NOT NULL AND trim("region")='') AS blanks,
 count(DISTINCT "region") AS distinct_nonnull
FROM "provider"
UNION ALL
SELECT 'ref_icd' AS table_name, 'icd_id' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "icd_id" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "icd_id" IS NULL) / nullif(count(*),0),4) AS null_pct,
 NULL::BIGINT AS blanks,
 count(DISTINCT "icd_id") AS distinct_nonnull
FROM "ref_icd"
UNION ALL
SELECT 'ref_icd' AS table_name, 'icd_code' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "icd_code" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "icd_code" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "icd_code" IS NOT NULL AND trim("icd_code")='') AS blanks,
 count(DISTINCT "icd_code") AS distinct_nonnull
FROM "ref_icd"
UNION ALL
SELECT 'ref_icd' AS table_name, 'descr' AS column_name, count(*) AS rows,
 count(*) FILTER (WHERE "descr" IS NULL) AS nulls,
 round(100.0 * count(*) FILTER (WHERE "descr" IS NULL) / nullif(count(*),0),4) AS null_pct,
 count(*) FILTER (WHERE "descr" IS NOT NULL AND trim("descr")='') AS blanks,
 count(DISTINCT "descr") AS distinct_nonnull
FROM "ref_icd"
ORDER BY 1,2;
