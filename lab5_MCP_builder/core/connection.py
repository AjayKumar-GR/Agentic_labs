"""Real connection testing with friendly error messages. Connections are opened read-only."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL

from .models import ConnectionParams, ConnectionResult


def validate_params(p: ConnectionParams) -> list[str]:
    errs = []
    if not p.name.strip():
        errs.append("Data source name is required.")
    if p.db_type not in ("SQLite", "PostgreSQL"):
        errs.append("Unsupported database type.")
    if not p.database.strip():
        errs.append("Database name (or SQLite file path) is required.")
    if p.db_type == "PostgreSQL":
        if not p.address:
            errs.append("Server hostname or IP address is required.")
        if not (1 <= int(p.port or 0) <= 65535):
            errs.append("Port must be between 1 and 65535.")
        if not p.username.strip():
            errs.append("Username is required.")
    return errs


def make_readonly_engine(p: ConnectionParams, timeout: int = 5):
    if p.db_type == "SQLite":
        path = Path(p.database).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"SQLite file not found: {path}")
        return create_engine(f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true")
    url = URL.create("postgresql+psycopg2", username=p.username, password=p.password,
                     host=p.address, port=int(p.port), database=p.database)
    # No startup "options": connection poolers (e.g. Neon "-pooler" hosts) reject them.
    # Read-only and the timeout are applied to each transaction instead.
    engine = create_engine(url, connect_args={"connect_timeout": timeout}).execution_options(
        postgresql_readonly=True)
    event.listen(engine, "begin",
                 lambda conn: conn.exec_driver_sql("SET LOCAL statement_timeout = 5000"))
    return engine


def friendly_error(exc: Exception, p: ConnectionParams) -> str:
    msg = str(getattr(exc, "orig", exc)).lower()
    if isinstance(exc, FileNotFoundError):
        return str(exc) + " - check the file path."
    if "password authentication failed" in msg or "authentication failed" in msg:
        return "Invalid username or password. Please correct your credentials and retry."
    if "does not exist" in msg and "database" in msg:
        return f"Database '{p.database}' does not exist on that server. Check the database name."
    if "role" in msg and "does not exist" in msg:
        return "That username does not exist on the server."
    if "could not translate host" in msg or "name or service" in msg or "getaddrinfo" in msg:
        return f"Hostname '{p.address}' could not be resolved. Check the server name or use an IP address."
    if "refused" in msg or "could not connect" in msg or "actively refused" in msg:
        return f"Cannot reach {p.address}:{p.port}. Check the host/IP, port, and that the server is running."
    if "timeout" in msg or "timed out" in msg:
        return "The connection timed out. Check the host, port and firewall."
    if "file is not a database" in msg or "not a database" in msg:
        return "That file is not a valid SQLite database."
    if "unable to open" in msg:
        return "Could not open the SQLite file. Check the path and permissions."
    return "Connection failed: " + str(getattr(exc, "orig", exc)).splitlines()[0][:200]


def test_connection(p: ConnectionParams) -> ConnectionResult:
    errs = validate_params(p)
    if errs:
        return ConnectionResult(False, "Failed", " ".join(errs))
    engine = None
    try:
        engine = make_readonly_engine(p)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            tables = sorted(inspect(conn).get_table_names())
        return ConnectionResult(True, "Connected", f"Connected successfully. Found {len(tables)} table(s).", tables)
    except Exception as exc:  # noqa: BLE001 - every failure becomes a friendly message
        return ConnectionResult(False, "Failed", friendly_error(exc, p))
    finally:
        if engine is not None:
            engine.dispose()
