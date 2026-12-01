"""Read-only access to the supplied database and its explicit safe schema."""

from contextlib import contextmanager
import os
from pathlib import Path

import duckdb


SAFE_COLUMNS = {
    "lookup": ("type", "value", "descr"),
    "provider": ("provider_id", "name", "type", "country_code", "region"),
    "doctor": ("doctor_id", "name", "specialty"),
    "ref_icd": ("icd_id", "icd_code", "descr"),
    "drug": ("drug_id", "name", "type"),
    "claim": (
        "claim_id", "provider_id", "doctor_id", "visit_date", "approved_on",
        "rejected_on", "voided_on", "currency_code", "currency_rate",
        "claim_amt", "grand_total", "visit_type", "loaded_at",
    ),
    "claim_diagnosis": ("claim_id", "icd_id"),
    "claim_drug": ("claim_id", "drug_id", "qty", "cost"),
}


class DataAccessError(ValueError):
    """A safe, user-facing configuration or schema error."""


@contextmanager
def open_readonly():
    """Never create a missing file or fall back to a different database."""
    configured = os.environ.get("CLAIMS_DB")
    if not configured:
        raise DataAccessError("CLAIMS_DB must name an existing local DuckDB file.")
    path = Path(configured).expanduser()
    if not path.is_file():
        raise DataAccessError("The CLAIMS_DB file does not exist.")
    try:
        con = duckdb.connect(str(path.resolve()), read_only=True, config={
            "enable_external_access": False,
            "autoload_known_extensions": False,
            "autoinstall_known_extensions": False,
            "allow_community_extensions": False,
            "allow_persistent_secrets": False,
            "python_enable_replacements": False,
            "memory_limit": "512MB",
            "threads": 2,
            "max_expression_depth": 100,
        })
    except duckdb.Error:
        raise DataAccessError("Cannot open CLAIMS_DB read-only.") from None
    try:
        # Trusted metadata only. Views/macros from a supplied file are not executable capabilities.
        tables = con.execute(
            "SELECT table_name, table_type FROM system.information_schema.tables "
            "WHERE table_catalog=system.main.current_database() AND table_schema='main'"
        ).fetchall()
        physical = {name for name, kind in tables if kind == "BASE TABLE"}
        if not set(SAFE_COLUMNS).issubset(physical):
            raise DataAccessError("The supplied database does not contain the required base tables.")
        columns = con.execute(
            "SELECT table_name,column_name FROM system.information_schema.columns "
            "WHERE table_catalog=system.main.current_database() AND table_schema='main'"
        ).fetchall()
        available = set(columns)
        if any((table, column) not in available for table, names in SAFE_COLUMNS.items() for column in names):
            raise DataAccessError("A required safe column is missing from the supplied database.")
        macros = con.execute(
            "SELECT function_name FROM system.main.duckdb_functions() "
            "WHERE database_name=system.main.current_database()"
        ).fetchall()
        if macros:
            raise DataAccessError("Stored functions/macros are not supported in the supplied database.")
        con.execute("SET max_temp_directory_size='0B'")
        con.execute("SET lock_configuration=true")
        yield con
    finally:
        con.close()


def safe_column_types():
    """Trusted catalogue metadata filtered to the same explicit SQL capability schema."""
    with open_readonly() as con:
        metadata = con.execute(
            "SELECT table_name,column_name,data_type FROM system.information_schema.columns "
            "WHERE table_catalog=system.main.current_database() AND table_schema='main'"
        ).fetchall()
    return {table: {column: typ for name, column, typ in metadata
                    if name == table and column in columns}
            for table, columns in SAFE_COLUMNS.items()}
