-- name: identifier_formats
SELECT count(*) AS rows,
 count(*) FILTER (WHERE doctor_id IS NULL) AS nulls,
 count(*) FILTER (WHERE doctor_id IS NOT NULL AND trim(doctor_id)='') AS blanks,
 count(*) FILTER (WHERE doctor_id IS NOT NULL AND trim(doctor_id)<>'' AND try_cast(doctor_id AS BIGINT) IS NULL) AS nonblank_noninteger,
 count(*) FILTER (WHERE doctor_id IS NOT NULL AND doctor_id<>trim(doctor_id)) AS surrounding_whitespace,
 count(*) FILTER (WHERE try_cast(doctor_id AS BIGINT) IS NOT NULL AND doctor_id<>cast(try_cast(doctor_id AS BIGINT) AS VARCHAR)) AS noncanonical_integer,
 count(*) FILTER (WHERE doctor_id IS NOT NULL AND trim(doctor_id)<>'' AND NOT regexp_full_match(doctor_id,'[0-9]+')) AS non_digit_nonblank
FROM claim;

-- name: code_format_quality
SELECT 'provider.country_code' AS field,count(*) AS rows,
 count(*) FILTER (WHERE country_code<>trim(country_code)) AS whitespace,
 count(*) FILTER (WHERE country_code<>upper(country_code)) AS lowercase,
 count(*) FILTER (WHERE NOT regexp_full_match(country_code,'[A-Z]{2}')) AS noncanonical FROM provider
UNION ALL SELECT 'lookup.value',count(*),count(*) FILTER (WHERE value<>trim(value)),NULL,NULL FROM lookup
UNION ALL SELECT 'doctor.specialty',count(*),count(*) FILTER (WHERE specialty<>trim(specialty)),NULL,NULL FROM doctor
UNION ALL SELECT 'drug.type',count(*),count(*) FILTER (WHERE type<>trim(type)),NULL,NULL FROM drug
UNION ALL SELECT 'claim.visit_type',count(*),count(*) FILTER (WHERE visit_type<>trim(visit_type)),NULL,NULL FROM claim;

-- name: lookup_coverage
WITH codes AS (
 SELECT 'PROVIDER_TYPE' AS lookup_type,cast(type AS VARCHAR) AS code,count(*) AS source_rows FROM provider GROUP BY 2
 UNION ALL SELECT 'PROVIDER_REGION',region,count(*) FROM provider GROUP BY 2
 UNION ALL SELECT 'SPECIALTY',specialty,count(*) FROM doctor GROUP BY 2
 UNION ALL SELECT 'DRUG_TYPE',type,count(*) FROM drug GROUP BY 2
 UNION ALL SELECT 'VISIT_TYPE',visit_type,count(*) FROM claim GROUP BY 2
)
SELECT lookup_type,code,source_rows,
 (SELECT count(*) FROM lookup l WHERE l.type=c.lookup_type AND l.value=c.code) AS exact_lookup_matches,
 (SELECT count(*) FROM lookup l WHERE l.type=c.lookup_type AND
  CASE WHEN c.lookup_type='PROVIDER_TYPE' THEN try_cast(l.value AS BIGINT)=try_cast(c.code AS BIGINT)
  ELSE l.value=c.code END) AS normalized_lookup_matches
FROM codes c ORDER BY 1,2;

-- name: lookup_join_effect
SELECT 'provider_type_exact_text' AS join_method,count(*) AS left_join_rows,count(l.value) AS matched_join_rows
FROM provider p LEFT JOIN lookup l ON l.type='PROVIDER_TYPE' AND l.value=cast(p.type AS VARCHAR)
UNION ALL SELECT 'provider_type_numeric',count(*),count(l.value)
FROM provider p LEFT JOIN lookup l ON l.type='PROVIDER_TYPE' AND try_cast(l.value AS BIGINT)=p.type
UNION ALL SELECT 'provider_region_raw_lookup',count(*),count(l.value)
FROM provider p LEFT JOIN lookup l ON l.type='PROVIDER_REGION' AND l.value=p.region
UNION ALL SELECT 'provider_region_distinct_lookup',count(*),count(l.value)
FROM provider p LEFT JOIN (SELECT DISTINCT type,value,descr FROM lookup) l ON l.type='PROVIDER_REGION' AND l.value=p.region;
