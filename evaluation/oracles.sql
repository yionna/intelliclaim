-- Independent handwritten ground truth. Never import agent/semantic-layer SQL.
-- Latest load selection precedes all status and visit-date predicates.
-- name: T01
SELECT count(DISTINCT claim_id) AS claim_count FROM claim;

-- name: T02
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS claim_count FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE approved_on IS NOT NULL AND voided_on IS NULL
AND visit_date>=date_trunc('month',CAST($as_of AS DATE))-INTERVAL 1 MONTH
AND visit_date<date_trunc('month',CAST($as_of AS DATE));

-- name: T03
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS claim_count FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE approved_on IS NOT NULL AND voided_on IS NULL
AND visit_date>=date_trunc('month',CAST($as_of AS DATE))-INTERVAL 1 MONTH
AND visit_date<date_trunc('month',CAST($as_of AS DATE));

-- name: T04
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS claim_count,round(sum(claim_amt),2) AS net_myr,
round(sum(claim_amt/currency_rate),2) AS net_sgd
FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE approved_on IS NOT NULL AND voided_on IS NULL AND currency_code='MYR'
AND visit_date>=date_trunc('month',CAST($as_of AS DATE))-INTERVAL 1 MONTH
AND visit_date<date_trunc('month',CAST($as_of AS DATE));

-- name: T07
WITH maxima AS (SELECT claim_id,max(loaded_at) AS loaded_at FROM claim GROUP BY claim_id)
SELECT count(*) AS claim_count FROM claim c JOIN maxima USING(claim_id,loaded_at)
WHERE rejected_on IS NOT NULL
AND visit_date>=date_trunc('quarter',CAST($as_of AS DATE))-INTERVAL 3 MONTH
AND visit_date<date_trunc('quarter',CAST($as_of AS DATE));
