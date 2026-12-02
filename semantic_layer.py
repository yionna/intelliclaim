"""Deterministic claims queries and execution metadata; no LLM calls."""

from business_rules import (
    BASE_ASSUMPTIONS, DOCTOR_KEY, LATEST, LOOKUP_KEY, STATUS, DataQualityError,
    reference_date, report_context, reporting_window, sql_literal,
)
from contract import trace
from data_access import SAFE_COLUMNS, safe_column_types
from sql_tool import sql_session


def _zero(session, sql, message):
    if session.execute(sql)["rows"][0][0]:
        raise DataQualityError(message)


def _claims(session, *, require_visit_date=True):
    _zero(session, "SELECT count(*) FROM claim WHERE claim_id IS NULL OR loaded_at IS NULL",
          "NULL claim identity or load timestamp prevents reliable version selection.")
    _zero(session, f"WITH {LATEST} SELECT count(*) FROM (SELECT claim_id FROM latest GROUP BY claim_id HAVING count(*)>1)",
          "Conflicting latest versions prevent an unambiguous claim report.")
    if require_visit_date:
        _zero(session, f"WITH {LATEST} SELECT count(*) FROM latest WHERE visit_date IS NULL",
              "A selected claim has no visit date; a complete dated report is unavailable.")


def _dimension(session, table, key):
    _zero(session, f'SELECT count(*) FROM (SELECT "{key}" FROM (SELECT DISTINCT * FROM "{table}") '
          f'GROUP BY "{key}" HAVING "{key}" IS NULL OR count(*)>1)',
          "Conflicting or missing dimension identities prevent this attribution.")
    return f'safe_{table} AS (SELECT DISTINCT * FROM "{table}")'


def _lookup(session, domain):
    where = f"type={sql_literal(domain)}"
    _zero(session, f"SELECT count(*) FROM lookup WHERE {where} AND ({LOOKUP_KEY}) IS NULL",
          "A required lookup domain has an invalid or missing code.")
    _zero(session, f"SELECT count(*) FROM (SELECT code FROM (SELECT DISTINCT {LOOKUP_KEY} AS code,descr "
          f"FROM lookup WHERE {where}) GROUP BY code HAVING count(*)>1)",
          "Conflicting descriptions for a normalized lookup key prevent this attribution.")


LOOKUP_CTE = f"typed_lookup AS (SELECT DISTINCT type,{LOOKUP_KEY} AS code,descr FROM lookup)"
DRUG_CTE = """drug_by_claim AS (
 SELECT claim_id,sum(cost) AS drug_cost,sum(qty) AS drug_quantity,count(*) AS drug_line_count,
 count(*) FILTER (WHERE cost IS NULL) AS bad_cost,
 count(*) FILTER (WHERE qty IS NULL) AS bad_qty FROM claim_drug GROUP BY claim_id
)"""


def _result(session, sql, assumptions, evidence=None):
    result = session.execute(sql)
    return {**result, "sql": [session.statements[-1]], "assumptions": assumptions,
            "evidence": evidence or {}}


def _evidence(scope, measures, groups=(), currency="SGD", methods=()):
    """Only deterministic helper code grants domain meaning, never model aliases."""
    definitions = {
        "claim_count": ("count", "claims", "Claim count"),
        "claims": ("count", "claims", "Distinct claim diagnosis memberships"),
        "net_amount": ("money", currency, "Net claim amount"),
        "average_claim_size": ("money", currency, "Average claim size"),
        "drug_cost": ("money", currency, "Drug cost"),
        "drug_quantity": ("quantity", "drug units", "Drug quantity"),
        "drug_line_count": ("count", "drug lines", "Drug line count"),
        "providers": ("count", "providers", "Provider count"),
    }
    return {"scope": scope, "groups": list(groups), "methods": list(methods),
            "columns": {m: dict(zip(("kind", "unit", "label"), definitions[m])) | {"metric": m}
                        for m in measures}}


def _integers(values):
    if values is None:
        return None
    values = tuple(values)
    if not values or any(type(value) is not int for value in values):
        raise ValueError("ID filters must be nonempty sequences of integers.")
    return ",".join(str(value) for value in values)


class ClaimsAnalytics:
    """A fresh session for each method call; no answer caches or stored snapshots."""

    def __init__(self, as_of):
        self.as_of = reference_date(as_of)

    def report(self, *, dimensions=(), measures=("claim_count", "net_amount"),
               period=None, months=None, status="approved", countries=None,
               diagnosis_ids=None, drug_ids=None, native_currency=None,
               top=None, include_unknown=True, temporal_scope="historical",
               start_date=None, end_date=None):
        """Aggregate selected claims. Non-SGD native totals require an explicit filter.

        Returned columns/rows are data, not a final natural-language agent answer.
        SQL, assumptions and typed metadata are supplied to the result ledger.
        """
        dimensions, measures = tuple(dimensions), tuple(measures)
        allowed_dimensions = {"month", "country", "provider", "specialty", "provider_type", "region", "visit_type"}
        allowed_measures = {"claim_count", "net_amount", "average_claim_size", "drug_cost", "drug_quantity", "drug_line_count"}
        if (len(set(dimensions)) != len(dimensions) or not set(dimensions) <= allowed_dimensions
                or not measures or len(set(measures)) != len(measures) or not set(measures) <= allowed_measures):
            raise ValueError("Unsupported or repeated dimensions/measures.")
        if status not in STATUS:
            raise ValueError("Unsupported claim status definition.")
        if top is not None and (type(top) is not int or top < 1 or not dimensions):
            raise ValueError("top requires dimensions and a positive integer.")
        scope = report_context(self.as_of, status=status, period=period, months=months,
                               temporal_scope=temporal_scope, start_date=start_date, end_date=end_date)
        start, end = scope["start"], scope["end_exclusive"]
        countries = tuple(countries) if countries is not None else None
        if countries is not None and (not countries or any(not isinstance(x, str) or not x.strip() for x in countries)):
            raise ValueError("countries must be a nonempty sequence of country codes.")
        if native_currency is not None and (not isinstance(native_currency, str) or not native_currency.strip()):
            raise ValueError("native_currency must be an explicit nonempty currency code.")
        diagnosis_ids, drug_ids = _integers(diagnosis_ids), _integers(drug_ids)
        assumptions = list(BASE_ASSUMPTIONS)
        if temporal_scope == "inventory":
            assumptions[1] = "Database inventory covers all visit dates, including future or undated visits; status is selected separately."
        elif start_date is not None:
            assumptions[1] = "The explicit visit-date window is inclusive at both supplied dates and is not intersected with the historical cutoff."
        assumptions.append("Approved means approval present and void absent, regardless of rejection." if status == "approved"
                           else "Rejected means rejection timestamp present, including approved or voided overlaps." if status == "rejected"
                           else f"Explicit {status} status scope replaces the approved-only default.")
        assumptions.append(f"Amounts are native {native_currency}, restricted to claims recorded in that currency."
                           if native_currency else "Net amounts are in SGD, dividing each recorded net amount by its own stored rate.")
        if not include_unknown:
            assumptions.append("Unknown dimension groups are excluded from this requested breakdown/ranking.")
        with sql_session() as session:
            _claims(session, require_visit_date=temporal_scope != "inventory")
            ctes, joins = [LATEST], []
            need_provider = bool(set(dimensions) & {"country", "provider", "provider_type", "region"}) or countries is not None
            if need_provider:
                ctes.append(_dimension(session, "provider", "provider_id"))
                joins.append("LEFT JOIN safe_provider p ON p.provider_id=c.provider_id")
            if "specialty" in dimensions:
                ctes.append(_dimension(session, "doctor", "doctor_id"))
                joins.append(f"LEFT JOIN safe_doctor d ON d.doctor_id=({DOCTOR_KEY})")
            domains = {"specialty": "SPECIALTY", "provider_type": "PROVIDER_TYPE", "region": "PROVIDER_REGION", "visit_type": "VISIT_TYPE"}
            for dimension in dimensions:
                if dimension in domains:
                    _lookup(session, domains[dimension])
            if set(dimensions) & domains.keys():
                ctes.append(LOOKUP_CTE)
            for dimension, code in {"specialty": "d.specialty", "provider_type": "cast(p.type AS VARCHAR)", "region": "p.region", "visit_type": "c.visit_type"}.items():
                if dimension in dimensions:
                    joins.append(f"LEFT JOIN typed_lookup l_{dimension} ON l_{dimension}.type={sql_literal(domains[dimension])} AND l_{dimension}.code={code}")
            need_drugs = bool(set(measures) & {"drug_cost", "drug_quantity", "drug_line_count"})
            if need_drugs:
                ctes.append(DRUG_CTE)
                joins.append("LEFT JOIN drug_by_claim b ON b.claim_id=c.claim_id")
                assumptions.append("All recorded drug lines are preserved; cost is line-level and linked to the selected parent, not reconstructed historical lines.")
            expressions = {
                "month": ("strftime(c.visit_date,'%Y-%m')", "strftime(c.visit_date,'%Y-%m')"),
                "country": ("nullif(trim(p.country_code),'')", "nullif(trim(p.country_code),'')"),
                "provider": ("p.provider_id", "nullif(trim(p.name),'')"),
                "specialty": ("d.specialty", "l_specialty.descr"),
                "provider_type": ("cast(p.type AS VARCHAR)", "l_provider_type.descr"),
                "region": ("p.region", "l_region.descr"),
                "visit_type": ("c.visit_type", "l_visit_type.descr"),
            }
            fields, groups = [], []
            for dimension in dimensions:
                key, label = expressions[dimension]
                if dimension == "month":
                    fields.append(f"{key} AS month")
                    groups.append("month")
                else:
                    fields.extend([f"{key} AS {dimension}_key", f"coalesce({label},'Unknown') AS {dimension}",
                                   f"({key} IS NULL OR {label} IS NULL) AS {dimension}_unknown"])
                    groups.extend([f"{dimension}_key", dimension, f"{dimension}_unknown"])
            selected = ["c.*", *fields]
            if need_drugs:
                selected.extend(f"coalesce(b.{field},0) AS {field}" for field in
                                ("drug_cost", "drug_quantity", "drug_line_count", "bad_cost", "bad_qty"))
            where = [STATUS[status]]
            if end:
                where.append(f"c.visit_date<DATE {sql_literal(end)}")
            if start:
                where.append(f"c.visit_date>=DATE {sql_literal(start)}")
            if countries is not None:
                where.append("p.country_code IN (" + ",".join(sql_literal(x) for x in countries) + ")")
                assumptions.append("Country comparison is restricted to the explicitly requested provider country codes.")
            if native_currency:
                where.append(f"c.currency_code={sql_literal(native_currency)}")
            if diagnosis_ids:
                where.append(f"EXISTS (SELECT 1 FROM claim_diagnosis x WHERE x.claim_id=c.claim_id AND x.icd_id IN ({diagnosis_ids}))")
            if drug_ids:
                where.append(f"EXISTS (SELECT 1 FROM claim_drug x WHERE x.claim_id=c.claim_id AND x.drug_id IN ({drug_ids}))")
            ctes.append("scope AS (SELECT " + ",".join(selected) + " FROM latest c " + " ".join(joins) + " WHERE " + " AND ".join(where) + ")")
            prefix = "WITH " + ",\n".join(ctes)
            if not include_unknown:
                unknowns = [f"NOT {d}_unknown" for d in dimensions if d != "month"]
                if unknowns:
                    ctes.append("known_scope AS (SELECT * FROM scope WHERE " + " AND ".join(unknowns) + ")")
                    prefix = "WITH " + ",\n".join(ctes)
            source = "known_scope" if not include_unknown and any(d != "month" for d in dimensions) else "scope"
            invalid = []
            if set(measures) & {"net_amount", "average_claim_size"}:
                invalid.append("claim_amt IS NULL")
                if not native_currency:
                    invalid.append("currency_rate IS NULL OR currency_rate<=0 OR NOT isfinite(currency_rate)")
            if "drug_cost" in measures:
                invalid.append("bad_cost>0")
                if not native_currency:
                    invalid.append("drug_line_count>0 AND (currency_rate IS NULL OR currency_rate<=0 OR NOT isfinite(currency_rate))")
            if "drug_quantity" in measures:
                invalid.append("bad_qty>0")
            if invalid:
                _zero(session, prefix + f" SELECT count(*) FROM {source} WHERE " + " OR ".join(f"({x})" for x in invalid),
                      "Missing amounts, quantities or invalid currency rates prevent a complete requested measure.")
            net = "claim_amt" if native_currency else "claim_amt/currency_rate"
            drug_cost = "drug_cost" if native_currency else "CASE WHEN drug_line_count=0 THEN 0 ELSE drug_cost/currency_rate END"
            metric = {
                "claim_count": "count(*)", "net_amount": f"coalesce(sum({net}),0)",
                "average_claim_size": f"avg({net})", "drug_cost": f"coalesce(sum({drug_cost}),0)",
                "drug_quantity": "coalesce(sum(drug_quantity),0)", "drug_line_count": "coalesce(sum(drug_line_count),0)",
            }
            columns = groups + [f"{metric[m]} AS {m}" for m in measures]
            query = prefix + " SELECT " + ",".join(columns) + f" FROM {source}"
            if groups:
                query += " GROUP BY " + ",".join(groups)
            # Dense month grids are safe for a single series or explicitly named countries.
            if start and (dimensions == ("month",) or (dimensions == ("month", "country") and countries)):
                ctes.append("aggregated AS (" + query[query.index(" SELECT ", len(prefix)) + 1:] + ")")
                calendar = f"calendar AS (SELECT strftime(d,'%Y-%m') AS month FROM generate_series(DATE {sql_literal(start)},DATE {sql_literal(end)}-INTERVAL 1 MONTH,INTERVAL 1 MONTH) m(d))"
                ctes.append(calendar)
                keys = ["g.month AS month"]
                grid = "calendar g"
                on = "a.month=g.month"
                if dimensions == ("month", "country"):
                    ctes.append("requested_countries AS (SELECT DISTINCT code FROM (VALUES " + ",".join(f"({sql_literal(x)})" for x in countries) + ") v(code))")
                    grid += " CROSS JOIN requested_countries r"
                    keys.extend(["r.code AS country_key", "r.code AS country", "false AS country_unknown"])
                    on += " AND a.country_key=r.code"
                values = [f"a.{m} AS {m}" if m == "average_claim_size" else f"coalesce(a.{m},0) AS {m}" for m in measures]
                query = "WITH " + ",\n".join(ctes) + " SELECT " + ",".join(keys + values) + f" FROM {grid} LEFT JOIN aggregated a ON {on}"
                assumptions.append("Complete requested months are shown; empty counts and complete sums are zero, empty averages undefined.")
            if top:
                query += f" ORDER BY {measures[0]} DESC NULLS LAST," + ",".join(groups) + f" LIMIT {top}"
                assumptions.append("Top N uses the first requested measure; equal values use stable group keys for deterministic ordering.")
            elif groups:
                query += " ORDER BY " + ",".join(groups)
            scope.update(currency=native_currency or "SGD", countries=list(countries) if countries else None,
                         diagnosis_filter=diagnosis_ids, drug_filter=drug_ids,
                         top=top, include_unknown=include_unknown, grain="latest claim")
            methods = ["latest_version", "preserve_unknown" if include_unknown else "exclude_unknown"]
            if not native_currency and set(measures) & {"net_amount", "average_claim_size", "drug_cost"}:
                methods.append("per_row_fx")
            return _result(session, query, assumptions,
                           _evidence(scope, measures, groups, native_currency or "SGD", methods))

    def provider_inventory(self):
        """Catalogue entity count, including unused providers, independent of claims."""
        with sql_session() as session:
            provider = _dimension(session, "provider", "provider_id")
            _lookup(session, "PROVIDER_TYPE")
            return _result(session, f"WITH {provider},{LOOKUP_CTE} SELECT cast(p.type AS VARCHAR) AS type_code,"
                           "coalesce(l.descr,'Unknown') AS provider_type,count(*) AS providers FROM safe_provider p "
                           "LEFT JOIN typed_lookup l ON l.type='PROVIDER_TYPE' AND l.code=cast(p.type AS VARCHAR) "
                           "GROUP BY p.type,l.descr ORDER BY p.type",
                           ["Count provider entities, including unused providers; do not restrict by claim status/date."],
                           _evidence({"temporal_scope": "inventory", "status": "all", "grain": "provider"},
                                     ("providers",), ("type_code", "provider_type"), methods=("provider_inventory",)))

    def diagnosis_ranking(self, *, period=None, months=None, top=10, include_unknown=True):
        if type(top) is not int or top < 1:
            raise ValueError("top must be a positive integer.")
        start, end = reporting_window(self.as_of, period, months)
        with sql_session() as session:
            _claims(session)
            icd = _dimension(session, "ref_icd", "icd_id")
            _zero(session, "SELECT count(*) FROM (SELECT icd_code FROM (SELECT DISTINCT icd_id,icd_code,descr FROM ref_icd) "
                  "GROUP BY icd_code HAVING icd_code IS NULL OR count(*)>1)",
                  "Diagnosis code identity is ambiguous; code-to-ID ranking requires clarification.")
            where = [STATUS["approved"], f"c.visit_date<DATE {sql_literal(end)}"]
            if start:
                where.append(f"c.visit_date>=DATE {sql_literal(start)}")
            if not include_unknown:
                where.append("r.icd_id IS NOT NULL")
            query = f"WITH {LATEST},{icd} SELECT r.icd_code AS diagnosis_code,coalesce(r.descr,'Unknown') AS diagnosis,"
            query += "count(DISTINCT c.claim_id) AS claims FROM latest c LEFT JOIN claim_diagnosis x ON x.claim_id=c.claim_id "
            query += "LEFT JOIN safe_ref_icd r ON r.icd_id=x.icd_id WHERE " + " AND ".join(where)
            query += f" GROUP BY r.icd_code,r.descr ORDER BY claims DESC,diagnosis_code NULLS LAST LIMIT {top}"
            assumptions = list(BASE_ASSUMPTIONS) + [
                "Approved claims use approval present and void absent, regardless of rejection.",
                "Distinct-claim diagnosis groups overlap and are non-additive; their sum is not total claim volume.",
                "Repeated diagnosis links count once per claim and final diagnosis group; absent diagnoses and missing codes form an Unknown group.",
                "Ranking ties use diagnosis code for deterministic ordering.",
            ]
            if not include_unknown:
                assumptions.append("Unknown diagnosis references are excluded from the ranking.")
            scope = report_context(self.as_of, period=period, months=months)
            scope.update(grain="distinct claim per diagnosis", top=top, include_unknown=include_unknown)
            return _result(session, query, assumptions,
                           _evidence(scope, ("claims",), ("diagnosis_code", "diagnosis"),
                                     methods=("latest_version", "overlapping_diagnoses")))


def get_catalogue():
    """Safe metadata only; never return the denied column or sample records."""
    trace("tool_call", name="get_catalogue", args={})
    try:
        types = safe_column_types()
    except ValueError as error:
        trace("tool_result", name="get_catalogue", content={"ok": False, "error": str(error)})
        raise
    result = {"tables": {name: list(columns) for name, columns in SAFE_COLUMNS.items()},
            "types": types,
            "grains": {"claim": "stored version; select latest before filters",
                       "claim_diagnosis": "possibly repeated claim/diagnosis membership",
                       "claim_drug": "preserved bill lines; cost is line-level"},
            "defaults": BASE_ASSUMPTIONS + ["Approved excludes voids but not rejections.",
                                           "Net SGD is claim_amt divided by currency_rate."]}
    trace("tool_result", name="get_catalogue", content=result)
    return result
