-- Independent handwritten SQL: no semantic-layer CTEs, constants or helpers.
-- Each result is recomputed against the selected database, never copied from EDA.
-- name: summary
WITH picked AS (
 SELECT c.claim_id,c.claim_amt,c.currency_rate FROM claim c
 WHERE NOT EXISTS (SELECT 1 FROM claim newer WHERE newer.claim_id=c.claim_id AND newer.loaded_at>c.loaded_at)
 AND c.approved_on IS NOT NULL AND c.voided_on IS NULL AND c.visit_date<=CAST($as_of AS DATE)
)
SELECT count(*) AS n,sum(claim_amt/currency_rate) AS amount,avg(claim_amt/currency_rate) AS mean FROM picked;

-- name: previous_month
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS n,sum(c.claim_amt/c.currency_rate) AS amount FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE c.approved_on IS NOT NULL AND c.voided_on IS NULL
AND c.visit_date>=date_trunc('month',CAST($as_of AS DATE))-INTERVAL 1 MONTH
AND c.visit_date<date_trunc('month',CAST($as_of AS DATE));

-- name: countries
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT p.country_code,count(*) AS n,sum(c.claim_amt/c.currency_rate) AS amount
FROM claim c JOIN maxima USING(claim_id,loaded_at) LEFT JOIN provider p ON p.provider_id=c.provider_id
WHERE c.approved_on IS NOT NULL AND c.voided_on IS NULL AND c.visit_date<=CAST($as_of AS DATE)
GROUP BY p.country_code;

-- name: rejected_quarter
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS n FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE c.rejected_on IS NOT NULL
AND c.visit_date>=date_trunc('quarter',CAST($as_of AS DATE))-INTERVAL 3 MONTH
AND c.visit_date<date_trunc('quarter',CAST($as_of AS DATE));

-- name: diagnoses
WITH picked AS (
 SELECT c.claim_id FROM claim c WHERE NOT EXISTS (
 SELECT 1 FROM claim newer WHERE newer.claim_id=c.claim_id AND newer.loaded_at>c.loaded_at)
 AND c.approved_on IS NOT NULL AND c.voided_on IS NULL AND c.visit_date<=CAST($as_of AS DATE)
), membership AS (
 SELECT c.claim_id,r.icd_code FROM picked c LEFT JOIN claim_diagnosis d ON d.claim_id=c.claim_id
 LEFT JOIN ref_icd r USING(icd_id) GROUP BY c.claim_id,r.icd_code
)
SELECT icd_code,count(*) AS n FROM membership GROUP BY icd_code;

-- name: drug_cost
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT sum(d.cost/c.currency_rate) AS amount,count(*) AS lines,sum(d.qty) AS quantity
FROM claim c JOIN maxima USING(claim_id,loaded_at) JOIN claim_drug d ON d.claim_id=c.claim_id
WHERE c.approved_on IS NOT NULL AND c.voided_on IS NULL AND c.visit_date<=CAST($as_of AS DATE);

-- name: provider_inventory
SELECT p.type,count(*) AS n FROM provider p GROUP BY p.type;
