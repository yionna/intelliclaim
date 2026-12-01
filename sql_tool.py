"""Shared guarded executor for the direct SQL CLI and future agent/semantic tools."""
from contextlib import contextmanager
import math

import duckdb

from contract import trace
from data_access import DataAccessError, open_readonly
from sql_safety import SQLSafetyError, compile_sql


class SQLExecutionError(ValueError):
    """Sanitized execution failure: never echo SQL, paths or database values."""


def _finite(value):
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(item) for item in value)
    return True


class SQLSession:
    def __init__(self, connection):
        self._connection = connection
        self.statements = []

    def execute(self, sql, parameters=None):
        try:
            compiled = compile_sql(self._connection, sql)
        except SQLSafetyError as error:
            trace("tool_call", name="run_sql", args={"sql": "<rejected SQL redacted>"})
            trace("tool_result", name="run_sql", content={"ok": False, "error": str(error)})
            raise
        trace("tool_call", name="run_sql", args={"sql": compiled, "parameters": parameters or {}})
        try:
            cursor = self._connection.execute(compiled, parameters or {})
            result = {"columns": [column[0] for column in cursor.description],
                      "rows": [list(row) for row in cursor.fetchall()]}
        except duckdb.Error:
            error = "SQL execution failed; check safe column names, types and query structure."
            trace("tool_result", name="run_sql", content={"ok": False, "error": error})
            raise SQLExecutionError(error) from None
        if not _finite(result["rows"]):
            error = "Query produced non-finite numbers, which cannot be represented as JSON."
            trace("tool_result", name="run_sql", content={"ok": False, "error": error})
            raise SQLExecutionError(error)
        self.statements.append(compiled)
        trace("tool_result", name="run_sql", content=result)
        return result


@contextmanager
def sql_session():
    with open_readonly() as connection:
        yield SQLSession(connection)


def execute_sql(sql: str, parameters=None) -> dict:
    """One SELECT through exactly the same guard/connection path as semantic queries."""
    with sql_session() as session:
        return session.execute(sql, parameters)
