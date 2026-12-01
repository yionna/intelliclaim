-- name: status_combinations
WITH populations AS (SELECT 'all_versions' AS population,* FROM claim
UNION ALL SELECT 'latest_all_loads',* FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT population,approved_on IS NOT NULL AS approval_present,rejected_on IS NOT NULL AS rejection_present,
 voided_on IS NOT NULL AS void_present,count(*) AS rows
FROM populations GROUP BY 1,2,3,4 ORDER BY 1,2,3,4;

-- name: status_rule_sensitivity
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved_brief_definition,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL AND rejected_on IS NOT NULL) AS approved_with_rejection,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL AND rejected_on IS NULL) AS approved_if_rejection_wrongly_excluded,
 count(*) FILTER (WHERE rejected_on IS NOT NULL) AS any_rejection,
 count(*) FILTER (WHERE rejected_on IS NOT NULL AND approved_on IS NULL AND voided_on IS NULL) AS rejection_only,
 count(*) FILTER (WHERE rejected_on IS NOT NULL AND voided_on IS NULL) AS rejection_nonvoid,
 count(*) FILTER (WHERE voided_on IS NOT NULL) AS voided,
 count(*) FILTER (WHERE approved_on IS NULL AND rejected_on IS NULL AND voided_on IS NULL) AS no_status
FROM c;

-- name: status_asof_sensitivity
WITH c AS (SELECT * FROM claim WHERE loaded_at<cast($as_of AS DATE)+INTERVAL 1 DAY
QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved_presence,
 count(*) FILTER (WHERE approved_on<cast($as_of AS DATE)+INTERVAL 1 DAY AND (voided_on IS NULL OR voided_on>=cast($as_of AS DATE)+INTERVAL 1 DAY)) AS approved_effective_by_reference,
 count(*) FILTER (WHERE approved_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) AS future_approval,
 count(*) FILTER (WHERE rejected_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) AS future_rejection,
 count(*) FILTER (WHERE voided_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) AS future_void
FROM c;
