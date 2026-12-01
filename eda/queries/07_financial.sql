-- name: currency_profile
SELECT currency_code,count(*) AS rows,min(currency_rate) AS minimum_rate,max(currency_rate) AS maximum_rate,
 count(DISTINCT currency_rate) AS distinct_rates,
 count(*) FILTER (WHERE currency_rate IS NULL OR currency_rate<=0 OR NOT isfinite(currency_rate)) AS unusable_rates,
 count(*) FILTER (WHERE claim_amt<0) AS negative_net,count(*) FILTER (WHERE claim_amt=0) AS zero_net,
 count(*) FILTER (WHERE grand_total<claim_amt) AS gross_below_net,
 sum(claim_amt) AS local_net_sum FROM claim GROUP BY 1 ORDER BY 1;

-- name: financial_quality
SELECT count(*) AS rows,count(*) FILTER (WHERE claim_amt IS NULL) AS null_net,
 count(*) FILTER (WHERE claim_amt<0) AS negative_net,count(*) FILTER (WHERE claim_amt=0) AS zero_net,
 count(*) FILTER (WHERE grand_total IS NULL) AS null_gross,count(*) FILTER (WHERE grand_total<0) AS negative_gross,
 count(*) FILTER (WHERE grand_total<claim_amt) AS gross_below_net,
 min(grand_total-claim_amt) AS min_gross_net_difference,
 max(grand_total-claim_amt) AS max_gross_net_difference,
 min(grand_total/nullif(claim_amt,0)) AS min_gross_net_ratio,
 max(grand_total/nullif(claim_amt,0)) AS max_gross_net_ratio FROM claim;

-- name: drug_line_quality
SELECT count(*) AS rows,count(*) FILTER (WHERE qty IS NULL) AS null_qty,
 count(*) FILTER (WHERE qty<=0) AS nonpositive_qty,count(*) FILTER (WHERE cost IS NULL) AS null_cost,
 count(*) FILTER (WHERE cost<0) AS negative_cost,count(*) FILTER (WHERE cost=0) AS zero_cost,
 sum(cost) AS line_cost_sum,sum(cost*qty) AS quantity_multiplied_sum FROM claim_drug;

-- name: financial_population_sensitivity
WITH latest AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 cutoff AS (SELECT * FROM claim WHERE loaded_at<cast($as_of AS DATE)+INTERVAL 1 DAY
 QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 populations AS (SELECT 'all_versions' AS population,* FROM claim
 UNION ALL SELECT 'latest_all_loads',* FROM latest
 UNION ALL SELECT 'latest_loaded_by_reference',* FROM cutoff)
SELECT population,count(*) AS approved_nonfuture,
 sum(claim_amt) AS mixed_local_net_not_a_valid_total,
 sum(claim_amt/nullif(currency_rate,0)) AS net_sgd_dividing_rate,
 sum(claim_amt*currency_rate) AS incorrect_rate_multiplication,
 sum(grand_total/nullif(currency_rate,0)) AS gross_sgd
FROM populations WHERE approved_on IS NOT NULL AND voided_on IS NULL AND visit_date<=cast($as_of AS DATE)
GROUP BY 1 ORDER BY 1;

-- name: drug_cost_vs_claim
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 d AS (SELECT claim_id,sum(cost) AS drug_cost FROM claim_drug GROUP BY 1)
SELECT count(*) AS claims_with_drugs,
 count(*) FILTER (WHERE d.drug_cost>c.claim_amt) AS drug_sum_exceeds_net,
 count(*) FILTER (WHERE d.drug_cost>c.grand_total) AS drug_sum_exceeds_gross,
 count(*) FILTER (WHERE d.drug_cost=c.claim_amt) AS drug_sum_equals_net
FROM c JOIN d USING(claim_id);

-- name: currency_country_distribution
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT coalesce(p.country_code,'Unknown') AS country,c.currency_code,count(*) AS claims
FROM c LEFT JOIN provider p USING(provider_id) GROUP BY 1,2 ORDER BY 1,2;
