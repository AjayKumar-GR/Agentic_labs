"""Run a validated SELECT query and return a structured result.

Both the MCP server and the tests call run_query(). Keeping this logic in one
reusable module means there is exactly one code path that touches the database.

Data flow:  SQL string -> validate_sql() -> read-only connection -> rows -> dict
"""
import sqlite3

from core.sql_validator import SQLValidationError, validate_sql
from database.db import get_readonly_connection

MAX_ROWS = 100


class QueryError(Exception):
    """The query was valid SQL text but could not be run (bad column, denied, timeout...)."""


def run_query(sql: str, db_path=None, max_rows: int = MAX_ROWS) -> dict:
    """Validate and execute `sql`. Returns {sql, columns, rows, row_count, truncated}.

    Raises SQLValidationError (rejected before running) or QueryError (failed while running).
    """
    clean_sql = validate_sql(sql)  # security gate #1

    try:
        conn = get_readonly_connection(db_path)  # security gate #2 (read-only connection)
    except FileNotFoundError as exc:
        raise QueryError(str(exc)) from None
    except sqlite3.Error:
        raise QueryError("The permit database could not be opened.") from None

    try:
        cursor = conn.execute(clean_sql)
        columns = [c[0] for c in cursor.description] if cursor.description else []
        fetched = cursor.fetchmany(max_rows + 1)  # one extra row tells us if we truncated
    except sqlite3.DatabaseError as exc:
        message = str(exc)
        if "not authorized" in message:
            raise QueryError("This query is not permitted on the read-only permit database.") from None
        if "interrupted" in message:
            raise QueryError("The query took too long and was stopped.") from None
        raise QueryError(f"SQL error: {message}") from None  # e.g. "no such column: x"
    finally:
        conn.close()

    truncated = len(fetched) > max_rows
    rows = [list(r) for r in fetched[:max_rows]]
    return {
        "sql": clean_sql,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }


def get_permit_count(db_path=None) -> int:
    """Total number of permit records (shown in the UI sidebar)."""
    return run_query("SELECT COUNT(*) FROM permits", db_path)["rows"][0][0]


def get_schema_info(db_path=None) -> dict:
    """Column list, date range and distinct category values - helps the agent write correct SQL."""
    info = {
        "table": "permits",
        "columns": ["permit_id", "applicant_name", "permit_type", "application_date", "status", "county", "description"],
        "date_format": "application_date is text in YYYY-MM-DD format",
    }
    r = run_query("SELECT MIN(application_date), MAX(application_date), COUNT(*) FROM permits", db_path)
    info["earliest_application_date"], info["latest_application_date"], info["total_records"] = r["rows"][0]
    for col in ("permit_type", "status", "county"):
        values = run_query(f"SELECT DISTINCT {col} FROM permits ORDER BY {col}", db_path)["rows"]
        info[f"distinct_{col}_values"] = [v[0] for v in values]
    return info
