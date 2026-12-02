"""Fail-closed validation using DuckDB's own JSON SQL syntax tree; no extra parser."""

from copy import deepcopy
import json

from data_access import SAFE_COLUMNS


class SQLSafetyError(ValueError):
    """A denied SQL capability; messages never include submitted SQL or data."""


FUNCTIONS = frozenset("""
    count count_star sum avg min max median round abs floor ceil ceiling trunc
    nullif greatest least lower upper trim ltrim rtrim length concat concat_ws
    substr substring replace starts_with ends_with contains regexp_full_match
    strftime date_trunc date_part date_diff datediff date_add last_day make_date
    isfinite isnan isinf to_days to_months to_years to_hours to_minutes to_seconds
    row_number rank dense_rank lag lead first_value last_value
    stddev_samp stddev_pop variance quantile_cont quantile_disc
    generate_series range + - * / // % ** ^ ||
""".split())
CLASSES = frozenset("""
    COLUMN_REF CONSTANT FUNCTION COMPARISON CONJUNCTION CASE CAST OPERATOR
    PARAMETER WINDOW SUBQUERY BETWEEN STAR POSITIONAL_REFERENCE TYPE
""".split())
TYPES = frozenset("""
    BIGINT INTEGER SMALLINT TINYINT UBIGINT UINTEGER USMALLINT UTINYINT HUGEINT
    DOUBLE FLOAT REAL DECIMAL VARCHAR BOOLEAN DATE TIMESTAMP INTERVAL NULL
""".split())
RELATIONS = {"BASE_TABLE", "SUBQUERY", "JOIN", "EMPTY", "EXPRESSION_LIST", "TABLE_FUNCTION"}
NODES = {"SELECT_NODE", "SET_OPERATION_NODE"}
AGGREGATES = {"count", "count_star", "sum", "avg", "min", "max", "median", "stddev_samp",
              "stddev_pop", "variance", "quantile_cont", "quantile_disc"}


def _has_aggregate(expression):
    if not isinstance(expression, (dict, list)):
        return False
    if isinstance(expression, list):
        return any(_has_aggregate(child) for child in expression)
    if expression.get("class") in {"SUBQUERY", "WINDOW"}:
        return False
    if expression.get("class") == "FUNCTION" and expression.get("function_name", "").casefold() in AGGREGATES:
        return True
    return any(_has_aggregate(child) for child in expression.values())


def _aggregate_output(node):
    if node.get("type") == "SET_OPERATION_NODE":
        return _aggregate_output(node["left"]) and _aggregate_output(node["right"])
    return node.get("type") == "SELECT_NODE" and (
        bool(node.get("group_expressions")) or any(_has_aggregate(x) for x in node.get("select_list", [])))


def _objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _objects(child)


def _parse(con, sql):
    try:
        parsed = json.loads(con.execute("SELECT system.main.json_serialize_sql(?)", [sql]).fetchone()[0])
    except Exception:
        raise SQLSafetyError("SQL could not be parsed safely.") from None
    if parsed.get("error") or len(parsed.get("statements", [])) != 1:
        raise SQLSafetyError("Exactly one supported SELECT statement is required.")
    return parsed


def _cte_references(value, scope=frozenset()):
    """Resolve CTE visibility lexically, not by a global list of CTE names.

    A CTE inside a subquery must not authorize an unrelated persisted view with
    the same name outside that subquery.
    """
    references = set()
    if isinstance(value, list):
        for child in value:
            references.update(_cte_references(child, scope))
    elif isinstance(value, dict):
        if value.get("type", "").endswith("_NODE"):
            local = {entry["key"].casefold() for entry in value.get("cte_map", {}).get("map", [])}
            scope = scope | local
        if value.get("type") == "BASE_TABLE":
            name = value["table_name"].casefold()
            if name in scope and not value.get("schema_name") and not value.get("catalog_name"):
                references.add(id(value))
            elif name not in SAFE_COLUMNS:
                raise SQLSafetyError("Table is outside the permitted claims schema or CTE scope.")
        for child in value.values():
            references.update(_cte_references(child, scope))
    return references


def compile_sql(con, sql, *, aggregate_only=False):
    """Validate before binding and project source columns before executing the query.

    The emitted SQL is what is executed and traced. The safe source projection is
    a second boundary: the note is absent even from whole-row values or CTEs.
    Unknown parser constructs are denied rather than passed through to DuckDB.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise SQLSafetyError("SQL must be a nonempty string.")
    parsed = _parse(con, sql)
    if aggregate_only and not _aggregate_output(parsed["statements"][0]["node"]):
        raise SQLSafetyError("Agent custom SQL must return aggregates, not raw records; use GROUP BY or aggregate expressions.")
    cte_references = _cte_references(parsed)
    objects = list(_objects(parsed))
    cte_names = {
        entry["key"].casefold()
        for obj in objects for entry in obj.get("cte_map", {}).get("map", [])
    }
    if cte_names & SAFE_COLUMNS.keys():
        raise SQLSafetyError("CTEs cannot shadow source tables.")
    aliases = {"claim_diagnosis"} | cte_names
    aliases.update((obj.get("alias") or "claim_diagnosis").casefold() for obj in objects
                   if obj.get("type") == "BASE_TABLE" and obj.get("table_name", "").casefold() == "claim_diagnosis")
    for obj in objects:
        cls, kind = obj.get("class"), obj.get("type", "")
        if cls and cls not in CLASSES:
            raise SQLSafetyError("Unsupported SQL expression.")
        if kind.endswith("_NODE") and kind not in NODES:
            raise SQLSafetyError("Unsupported query type (including recursive queries).")
        if cls == "COLUMN_REF":
            names = [name.casefold() for name in obj["column_names"]]
            # DuckDB binds these bare identifiers to its wall clock even though
            # the parser does not classify them as functions. Never substitute
            # machine time for the request's analytical reference date.
            if len(names) == 1 and names[0] in {"current_date", "current_time", "current_timestamp", "localtime", "localtimestamp"}:
                raise SQLSafetyError("System-clock expressions are prohibited; use the supplied reference date explicitly.")
            if "diagnosis_note" in names:
                raise SQLSafetyError("Access to the sensitive column is prohibited.")
            if names[-1] in aliases:
                raise SQLSafetyError("Whole-row references are not allowed; select explicit columns.")
        if cls in {"FUNCTION", "WINDOW"}:
            if (obj.get("function_name", "").casefold() not in FUNCTIONS
                    or obj.get("schema") or obj.get("catalog") or obj.get("export_state")):
                raise SQLSafetyError("Function is outside the permitted analytical functions.")
        if cls == "TYPE" and (obj.get("type_name", "").upper() not in TYPES
                              or obj.get("schema") or obj.get("catalog")):
            raise SQLSafetyError("Unsupported cast type.")
        if kind == "TABLE_FUNCTION":
            if obj["function"].get("function_name", "").casefold() not in {"range", "generate_series"}:
                raise SQLSafetyError("External and dynamic table functions are prohibited.")
        if kind == "BASE_TABLE":
            name = obj["table_name"].casefold()
            if (obj.get("catalog_name") or obj.get("schema_name", "").casefold() not in {"", "main"}
                    or obj.get("at_clause") or (name not in SAFE_COLUMNS and id(obj) not in cte_references)
                    or (obj.get("schema_name") and name not in SAFE_COLUMNS)):
                raise SQLSafetyError("Table is outside the permitted claims schema.")
        if "from_table" in obj and obj["from_table"]["type"] not in RELATIONS:
            raise SQLSafetyError("Unsupported table source.")
        if kind == "JOIN" and any(obj[side]["type"] not in RELATIONS for side in ("left", "right")):
            raise SQLSafetyError("Unsupported joined table source.")
        if obj.get("sample") is not None:
            raise SQLSafetyError("Sampling is not supported by the safe SQL subset.")
        if kind == "SELECT_NODE":
            source = list(_objects(obj["from_table"]))
            if any(x.get("type") == "BASE_TABLE" and x.get("table_name", "").casefold() == "claim_diagnosis" for x in source):
                if any(x.get("class") == "STAR" for expression in obj["select_list"] for x in _objects(expression)):
                    raise SQLSafetyError("Sensitive-table wildcards are prohibited; select safe columns.")

    # Rewrite only validated physical table references, never the injected projections.
    for obj in objects:
        if obj.get("type") != "BASE_TABLE":
            continue
        name = obj["table_name"].casefold()
        if id(obj) in cte_references:
            continue
        columns = ",".join(f'"{column}"' for column in SAFE_COLUMNS[name])
        projection = _parse(con, f'SELECT {columns} FROM main."{name}"')["statements"][0]
        replacement = {
            "type": "SUBQUERY", "alias": obj.get("alias") or name, "sample": None,
            "subquery": deepcopy(projection), "column_name_alias": obj.get("column_name_alias", []),
        }
        obj.clear()
        obj.update(replacement)
    try:
        return con.execute("SELECT system.main.json_deserialize_sql(?)", [json.dumps(parsed)]).fetchone()[0]
    except Exception:
        raise SQLSafetyError("SQL could not be compiled safely.") from None
