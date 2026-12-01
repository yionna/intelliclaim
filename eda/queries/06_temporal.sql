-- name: date_ranges
SELECT 'visit_date' AS field,cast(min(visit_date) AS VARCHAR) AS earliest,cast(max(visit_date) AS VARCHAR) AS latest,
 count(*) FILTER (WHERE visit_date>cast($as_of AS DATE)) AS after_reference_day FROM claim
UNION ALL SELECT 'loaded_at',cast(min(loaded_at) AS VARCHAR),cast(max(loaded_at) AS VARCHAR),count(*) FILTER (WHERE loaded_at>=cast($as_of AS DATE)+INTERVAL 1 DAY) FROM claim
UNION ALL SELECT 'approved_on',cast(min(approved_on) AS VARCHAR),cast(max(approved_on) AS VARCHAR),count(*) FILTER (WHERE approved_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) FROM claim
UNION ALL SELECT 'rejected_on',cast(min(rejected_on) AS VARCHAR),cast(max(rejected_on) AS VARCHAR),count(*) FILTER (WHERE rejected_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) FROM claim
UNION ALL SELECT 'voided_on',cast(min(voided_on) AS VARCHAR),cast(max(voided_on) AS VARCHAR),count(*) FILTER (WHERE voided_on>=cast($as_of AS DATE)+INTERVAL 1 DAY) FROM claim;

-- name: version_distribution
WITH versions AS (SELECT claim_id,count(*) AS version_count FROM claim GROUP BY 1)
SELECT version_count,count(*) AS claim_ids FROM versions GROUP BY 1 ORDER BY 1;

-- name: version_changes
WITH versions AS (
 SELECT claim_id,count(*) AS n,
 count(DISTINCT provider_id)>1 AS provider_changed,
 count(DISTINCT doctor_id)>1 OR (count(doctor_id)>0 AND count(doctor_id)<count(*)) AS doctor_changed,
 count(DISTINCT visit_date)>1 AS visit_date_changed,
 count(DISTINCT claim_amt)>1 AS amount_changed,
 count(DISTINCT grand_total)>1 AS gross_changed,
 count(DISTINCT (approved_on IS NOT NULL,rejected_on IS NOT NULL,voided_on IS NOT NULL))>1 AS status_presence_changed,
 count(DISTINCT (approved_on,rejected_on,voided_on))>1 AS status_timestamps_changed,
 count(DISTINCT currency_code)>1 AS currency_changed,
 count(DISTINCT currency_rate)>1 AS rate_changed,
 count(DISTINCT visit_type)>1 AS visit_type_changed
 FROM claim GROUP BY 1
)
SELECT count(*) FILTER (WHERE n>1) AS revised_claims,
 count(*) FILTER (WHERE provider_changed) AS provider_changed,
 count(*) FILTER (WHERE doctor_changed) AS doctor_changed,
 count(*) FILTER (WHERE visit_date_changed) AS visit_date_changed,
 count(*) FILTER (WHERE amount_changed) AS amount_changed,
 count(*) FILTER (WHERE gross_changed) AS gross_changed,
 count(*) FILTER (WHERE status_presence_changed) AS status_presence_changed,
 count(*) FILTER (WHERE status_timestamps_changed) AS status_timestamps_changed,
 count(*) FILTER (WHERE currency_changed) AS currency_changed,
 count(*) FILTER (WHERE rate_changed) AS rate_changed,
 count(*) FILTER (WHERE visit_type_changed) AS visit_type_changed FROM versions;

-- name: temporal_ordering
SELECT 'all_versions' AS population,count(*) AS rows,
 count(*) FILTER (WHERE loaded_at<visit_date) AS load_before_visit,
 count(*) FILTER (WHERE approved_on<visit_date) AS approval_before_visit,
 count(*) FILTER (WHERE rejected_on<visit_date) AS rejection_before_visit,
 count(*) FILTER (WHERE voided_on<visit_date) AS void_before_visit,
 count(*) FILTER (WHERE approved_on>loaded_at) AS approval_after_load,
 count(*) FILTER (WHERE rejected_on>loaded_at) AS rejection_after_load,
 count(*) FILTER (WHERE voided_on>loaded_at) AS void_after_load,
 count(*) FILTER (WHERE voided_on<approved_on) AS void_before_approval
FROM claim
UNION ALL
SELECT 'latest_all_loads',count(*),count(*) FILTER (WHERE loaded_at<visit_date),
 count(*) FILTER (WHERE approved_on<visit_date),count(*) FILTER (WHERE rejected_on<visit_date),
 count(*) FILTER (WHERE voided_on<visit_date),count(*) FILTER (WHERE approved_on>loaded_at),
 count(*) FILTER (WHERE rejected_on>loaded_at),count(*) FILTER (WHERE voided_on>loaded_at),
 count(*) FILTER (WHERE voided_on<approved_on)
FROM (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1);

-- name: temporal_population_sensitivity
WITH latest AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 cutoff AS (SELECT * FROM claim WHERE loaded_at<cast($as_of AS DATE)+INTERVAL 1 DAY
 QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1),
 populations AS (SELECT 'all_versions' AS population,* FROM claim
 UNION ALL SELECT 'latest_all_loads',* FROM latest
 UNION ALL SELECT 'latest_loaded_by_reference',* FROM cutoff)
SELECT population,count(*) AS rows,count(DISTINCT claim_id) AS claim_ids,
 count(*) FILTER (WHERE visit_date>cast($as_of AS DATE)) AS future_visits,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved_by_presence,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL AND visit_date<=cast($as_of AS DATE)) AS approved_nonfuture,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL
 AND visit_date>=date_trunc('month',cast($as_of AS DATE))-INTERVAL 1 MONTH
 AND visit_date<date_trunc('month',cast($as_of AS DATE))) AS approved_previous_month
FROM populations GROUP BY 1 ORDER BY 1;

-- name: visit_month_distribution
WITH c AS (SELECT * FROM claim QUALIFY row_number() OVER (PARTITION BY claim_id ORDER BY loaded_at DESC)=1)
SELECT strftime(visit_date,'%Y-%m') AS visit_month,count(*) AS claims,
 count(*) FILTER (WHERE approved_on IS NOT NULL AND voided_on IS NULL) AS approved_by_presence
FROM c GROUP BY 1 ORDER BY 1;

-- name: revision_transitions
WITH v AS (SELECT claim_id,loaded_at,approved_on IS NOT NULL AND voided_on IS NULL AS approved,
 lag(approved_on IS NOT NULL AND voided_on IS NULL) OVER (PARTITION BY claim_id ORDER BY loaded_at) AS previous_approved FROM claim)
SELECT previous_approved,approved,count(*) AS transitions FROM v WHERE previous_approved IS NOT NULL GROUP BY 1,2 ORDER BY 1,2;
