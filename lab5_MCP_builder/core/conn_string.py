"""Parse a pasted connection string into form fields.

Supports URLs (postgresql://, jdbc:postgresql://, sqlite:///) and key=value strings
(libpq "host=... dbname=..." or "Host=...;Database=...;"). Error messages never echo
the input, because it may contain a password.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlsplit

ALIASES = {
    "host": "host", "server": "host", "data source": "host", "hostaddr": "host",
    "port": "port",
    "dbname": "database", "database": "database", "initial catalog": "database",
    "user": "username", "username": "username", "user id": "username", "uid": "username",
    "password": "password", "pwd": "password",
}
PAIR = re.compile(r"""\s*([A-Za-z_][A-Za-z_ ]*?)\s*=\s*('(?:\\.|[^'\\])*'|"[^"]*"|[^\s;]*)\s*;?""")


def _unwrap(s: str) -> str:
    """Strip whitespace and quotes that surround the whole string."""
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    return s


def parse_connection_string(raw: str) -> dict:
    """Return db_type plus whichever of host, port, database, username, password were found."""
    s = _unwrap(raw)
    if s.upper().startswith("DATABASE_URL="):
        s = _unwrap(s.split("=", 1)[1])
    if not s:
        raise ValueError("Paste a connection string first.")
    if s.lower().startswith("sqlite:"):
        path = re.sub(r"^sqlite(\+\w+)?:(//)?", "", s, flags=re.I).split("?")[0]
        # sqlite:///rel.db -> rel.db, sqlite:////abs.db -> /abs.db, sqlite:///C:/x.db -> C:/x.db
        path = unquote(path[1:] if path.startswith("/") else path)
        if not path:
            raise ValueError("The SQLite string has no file path.")
        return {"db_type": "SQLite", "database": path}
    if "://" in s:
        return _parse_url(s)
    return _parse_pairs(s)


def _parse_url(s: str) -> dict:
    s = re.sub(r"^jdbc:", "", s, flags=re.I)
    scheme = s.split("://", 1)[0].lower().split("+")[0]
    if scheme not in ("postgresql", "postgres"):
        raise ValueError("Only PostgreSQL and SQLite connection strings are supported.")
    try:
        u = urlsplit(s)
        port = u.port
    except ValueError:
        raise ValueError("Could not read the host and port. Special characters in the password "
                         "must be URL-encoded (@ as %40, # as %23, / as %2F).") from None
    out = {"db_type": "PostgreSQL", "host": u.hostname or "", "port": port or 5432,
           "database": unquote(u.path.lstrip("/")),
           "username": unquote(u.username or ""), "password": unquote(u.password or "")}
    for key, value in parse_qsl(u.query):  # JDBC style: ?user=...&password=...
        field = ALIASES.get(key.lower())
        if field:
            out[field] = value
    return _finish(out)


def _parse_pairs(s: str) -> dict:
    out = {"db_type": "PostgreSQL", "port": 5432}
    semicolons = ";" in s
    if semicolons:  # values may contain spaces
        pairs = [part.split("=", 1) for part in s.split(";") if "=" in part]
    else:
        pairs = PAIR.findall(s)
    for key, value in pairs:
        field = ALIASES.get(key.strip().lower())
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
            if not semicolons:
                value = re.sub(r"\\(.)", r"\1", value)
        if field:
            out[field] = value
    return _finish(out)


def _finish(out: dict) -> dict:
    if not out.get("host"):
        raise ValueError("No host found. Expected something like "
                         "postgresql://user:password@localhost:5432/dbname")
    try:
        out["port"] = int(out["port"])
    except ValueError:
        raise ValueError("The port must be a number.") from None
    if not 1 <= out["port"] <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return {k: v for k, v in out.items() if v != ""}
