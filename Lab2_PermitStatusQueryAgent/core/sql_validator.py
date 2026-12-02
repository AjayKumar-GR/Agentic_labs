"""SQL validation: the first security gate (the database connection is the second).

The AI model writes SQL, and models can be tricked or simply make mistakes.
So we never trust that SQL. Before anything reaches SQLite we check that it is
ONE read-only SELECT statement that only touches the permits table.
"""
import re

ALLOWED_TABLE = "permits"

FORBIDDEN_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "REPLACE",
    "TRUNCATE", "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX", "ANALYZE",
    "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "LOAD_EXTENSION",
    "EXPLAIN", "UPSERT", "MERGE", "GRANT", "REVOKE",
}


class SQLValidationError(ValueError):
    """Raised when a query is not allowed. The message is safe to show to users."""


def _mask_string_literals(sql: str) -> str:
    """Return the SQL with 'string contents' blanked out, and reject tricky syntax.

    Blanking strings means a harmless value such as  description = 'please delete'
    is not mistaken for a DELETE statement. While scanning we also reject SQL
    comments and non-standard quoting, because they are classic ways to hide things.
    """
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":  # string literal; '' is an escaped quote
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    break
                i += 1
            else:
                raise SQLValidationError("Unterminated string literal.")
            out.append("''")
        elif ch == '"':  # quoted identifier, e.g. "permits"
            end = sql.find('"', i + 1)
            if end == -1:
                raise SQLValidationError("Unterminated quoted identifier.")
            out.append(sql[i + 1:end])
            i = end
        elif ch in "`[]":
            raise SQLValidationError("Backtick and bracket quoting are not allowed.")
        elif sql.startswith("--", i) or sql.startswith("/*", i):
            raise SQLValidationError("SQL comments are not allowed.")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def validate_sql(sql: str) -> str:
    """Check a query and return a cleaned version, or raise SQLValidationError."""
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("The query is empty.")

    masked = _mask_string_literals(sql.strip())

    # Allow at most one trailing semicolon; any other ';' means multiple statements.
    body = masked.rstrip()
    if body.endswith(";"):
        body = body[:-1].rstrip()
        sql = sql.strip().rstrip()[:-1].rstrip()
    else:
        sql = sql.strip()
    if ";" in body:
        raise SQLValidationError("Multiple SQL statements are not allowed.")

    if not re.match(r"SELECT\b", body, re.IGNORECASE):
        raise SQLValidationError("Only SELECT queries are allowed (this database is read-only).")

    for word in re.findall(r"[A-Za-z_]+", body):
        if word.upper() in FORBIDDEN_KEYWORDS:
            raise SQLValidationError(f"The keyword {word.upper()} is not allowed (read-only database).")

    if re.search(r"\bsqlite_\w*", body, re.IGNORECASE):
        raise SQLValidationError("Access to SQLite system tables is not allowed.")

    # Every table after FROM / JOIN must be 'permits' (or a sub-query in parentheses).
    for table in re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_]\w*|\()", body, re.IGNORECASE):
        if table != "(" and table.lower() != ALLOWED_TABLE:
            raise SQLValidationError(f"Table '{table}' is not available. Only the '{ALLOWED_TABLE}' table can be queried.")

    return sql
