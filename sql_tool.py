"""Shared guarded executor for the direct SQL CLI and future agent/semantic tools."""
from contextlib import contextmanager
import math
import threading

import duckdb

from contract import to_json, trace
from data_access import DataAccessError, open_readonly
from runtime_limits import CURRENT_LIMITS, remaining
from sql_safety import SQLSafetyError, compile_sql


class SQLExecutionError(ValueError):
    """Sanitized execution failure: never echo SQL, paths or database values."""


class SQLLimitError(ValueError):
    """No partial results are released when a query exceeds its budget."""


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

    def execute(self, sql, parameters=None, *, aggregate_only=False):
        limits = CURRENT_LIMITS.get()
        if not isinstance(sql, str) or len(sql) > 64_000:
            raise SQLSafetyError("SQL must be a string within the supported size limit.")
        remaining(limits.deadline)
        try:
            compiled = compile_sql(self._connection, sql, aggregate_only=aggregate_only)
        except SQLSafetyError as error:
            trace("tool_call", name="run_sql", args={"sql": "<rejected SQL redacted>"})
            trace("tool_result", name="run_sql", content={"ok": False, "error": str(error)})
            raise
        trace("tool_call", name="run_sql", args={"sql": compiled, "parameters": parameters or {}})
        expired = threading.Event()
        def interrupt():
            expired.set()
            self._connection.interrupt()
        timer = threading.Timer(min(limits.query_seconds, remaining(limits.deadline)), interrupt)
        timer.daemon = True
        timer.start()
        try:
            cursor = self._connection.execute(compiled, parameters or {})
            result = {"columns": [column[0] for column in cursor.description],
                      "rows": [list(row) for row in cursor.fetchmany(limits.max_rows+1)]}
            if expired.is_set():
                raise SQLLimitError("Query execution time limit exceeded.")
            if len(result["rows"]) > limits.max_rows or len(to_json(result).encode()) > limits.max_bytes:
                raise SQLLimitError("Query result limit exceeded; aggregate or narrow the result. No partial rows were returned.")
        except SQLLimitError as error:
            trace("tool_result", name="run_sql", content={"ok": False, "error": str(error)})
            raise
        except duckdb.Error:
            error = ("Query execution time limit exceeded." if expired.is_set() else
                     "SQL execution failed; check safe column names, types and query structure.")
            trace("tool_result", name="run_sql", content={"ok": False, "error": error})
            raise SQLExecutionError(error) from None
        finally:
            timer.cancel()
            timer.join()
        remaining(limits.deadline)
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
