-- name: table_sizes
SELECT 'claim' AS table_name, count(*) AS rows FROM claim
UNION ALL SELECT 'claim_diagnosis', count(*) FROM claim_diagnosis
UNION ALL SELECT 'claim_drug', count(*) FROM claim_drug
UNION ALL SELECT 'doctor', count(*) FROM doctor
UNION ALL SELECT 'drug', count(*) FROM drug
UNION ALL SELECT 'lookup', count(*) FROM lookup
UNION ALL SELECT 'provider', count(*) FROM provider
UNION ALL SELECT 'ref_icd', count(*) FROM ref_icd
ORDER BY table_name;

-- name: column_types
SELECT table_name, ordinal_position, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_catalog = current_database() AND table_schema = 'main'
ORDER BY table_name, ordinal_position;

-- name: declared_constraints
SELECT table_name, constraint_type, count(*) AS constraints
FROM duckdb_constraints() GROUP BY table_name, constraint_type ORDER BY 1, 2;

-- name: categorical_distributions
SELECT 'provider.country_code' AS field, country_code AS code, count(*) AS rows FROM provider GROUP BY 2
UNION ALL SELECT 'provider.region', region, count(*) FROM provider GROUP BY 2
UNION ALL SELECT 'provider.type', CAST(type AS VARCHAR), count(*) FROM provider GROUP BY 2
UNION ALL SELECT 'doctor.specialty', specialty, count(*) FROM doctor GROUP BY 2
UNION ALL SELECT 'drug.type', type, count(*) FROM drug GROUP BY 2
UNION ALL SELECT 'claim.visit_type', visit_type, count(*) FROM claim GROUP BY 2
UNION ALL SELECT 'claim.currency_code', currency_code, count(*) FROM claim GROUP BY 2
UNION ALL SELECT 'lookup.type', type, count(*) FROM lookup GROUP BY 2
ORDER BY 1, 2;

-- name: numeric_distributions
SELECT 'claim.claim_amt' AS field, count(*) AS rows, min(claim_amt) AS minimum,
 max(claim_amt) AS maximum, avg(claim_amt) AS mean, median(claim_amt) AS median,
 quantile_cont(claim_amt, 0.01) AS p01, quantile_cont(claim_amt, 0.99) AS p99 FROM claim
UNION ALL SELECT 'claim.grand_total', count(*), min(grand_total), max(grand_total), avg(grand_total), median(grand_total), quantile_cont(grand_total,.01), quantile_cont(grand_total,.99) FROM claim
UNION ALL SELECT 'claim.currency_rate', count(*), min(currency_rate), max(currency_rate), avg(currency_rate), median(currency_rate), quantile_cont(currency_rate,.01), quantile_cont(currency_rate,.99) FROM claim
UNION ALL SELECT 'claim_drug.qty', count(*), min(qty), max(qty), avg(qty), median(qty), quantile_cont(qty,.01), quantile_cont(qty,.99) FROM claim_drug
UNION ALL SELECT 'claim_drug.cost', count(*), min(cost), max(cost), avg(cost), median(cost), quantile_cont(cost,.01), quantile_cont(cost,.99) FROM claim_drug
ORDER BY 1;
