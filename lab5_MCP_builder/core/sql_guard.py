"""Read-only SQL guard. STDLIB ONLY - this file is embedded verbatim into generated servers.

Allows exactly one SELECT (or WITH ... SELECT) statement. Everything else is rejected.
"""
import re

FORBIDDEN = {
    "insert", "update", "delete", "drop", "alter", "create", "truncate", "replace",
    "merge", "upsert", "grant", "revoke", "attach", "detach", "pragma", "vacuum",
    "reindex", "copy", "call", "exec", "execute", "into", "reset",
    "lock", "load_extension", "pg_sleep", "pg_read_file", "pg_read_binary_file",
    "lo_import", "lo_export", "dblink", "commit", "rollback", "begin", "savepoint",
    "listen", "notify",
}


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT."""


def _strip_literals_and_comments(sql: str) -> str:
    out, i, n = [], 0, len(sql)
    while i < n:
        c = sql[i]
        if sql.startswith("--", i):
            end = re.search(r"[\r\n]", sql[i:])  # PostgreSQL ends it at either one
            i = i + end.start() if end else n
            out.append(" ")
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            if j == -1:
                raise UnsafeQueryError("Unterminated comment.")
            if "/*" in sql[i + 2:j]:  # PostgreSQL nests comments, SQLite does not
                raise UnsafeQueryError("Nested comments are not allowed.")
            i = j + 2
            out.append(" ")
        elif c in ("'", '"', "`"):
            j = i + 1
            while True:
                if j >= n:
                    raise UnsafeQueryError("Unterminated quoted string.")
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:  # escaped quote
                        j += 2
                        continue
                    break
                j += 1
            # In E'...' a backslash can escape the quote, so the text may not end where it seems to.
            if (c == "'" and re.search(r"(?<![\w$])[eE]\Z", sql[max(0, i - 2):i])
                    and "\\" in sql[i + 1:j]):
                raise UnsafeQueryError("Backslashes in E'...' strings are not allowed.")
            out.append(" _q_ ")
            i = j + 1
        elif c == "$":  # dollar quoting has many tag forms, so refuse every unquoted $
            raise UnsafeQueryError("'$' is only allowed inside quoted text.")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def validate_select(sql: str, dialect: str = "postgresql") -> str:
    """Return the cleaned SQL if it is a single read-only SELECT, else raise UnsafeQueryError.

    Any dialect other than "sqlite" gets the strict semicolon rule.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise UnsafeQueryError("Query is empty.")
    skeleton = _strip_literals_and_comments(sql).strip()
    skeleton = skeleton.rstrip(";").strip()
    if ";" in skeleton:
        raise UnsafeQueryError("Multiple statements are not allowed.")
    words = re.findall(r"[A-Za-z_][A-Za-z_0-9]*", skeleton.lower())
    if not words or words[0] not in ("select", "with"):
        raise UnsafeQueryError("Only SELECT queries are allowed.")
    bad = sorted({w for w in words if w in FORBIDDEN or w.startswith("dblink")})
    if bad:
        raise UnsafeQueryError(f"Write/unsafe keyword not allowed: {', '.join(bad).upper()}")
    cleaned = sql.strip().rstrip(";").strip()
    # PostgreSQL runs several statements sent together, and one of them can COMMIT out of the
    # read-only transaction. Stacking needs a ";", so refuse any left in the raw text. This does
    # not rely on the parsing above matching the server's. SQLite runs only one statement.
    if dialect != "sqlite" and ";" in cleaned:
        raise UnsafeQueryError("';' is not allowed inside a query, even in quoted text.")
    return cleaned
