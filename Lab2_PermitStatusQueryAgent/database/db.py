"""Database access helpers (the ONLY place that opens SQLite connections).

Two kinds of connections exist on purpose:

* write connection  -> used only by setup code (schema creation + seeding).
* read-only connection -> used by the MCP server / agent. It has THREE layers
  of protection so a bad SQL string cannot change data, even if the AI
  model or the validator made a mistake:
    1. The file is opened in SQLite "read-only" mode (mode=ro).
    2. PRAGMA query_only = ON.
    3. An "authorizer" callback that only permits SELECT on the permits table.
"""
import os
import sqlite3
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
ALLOWED_TABLE = "permits"


def get_db_path() -> Path:
    """Database location. Defaults to data/permits.db; override with PERMITS_DB_PATH."""
    override = os.getenv("PERMITS_DB_PATH")
    return Path(override) if override else PROJECT_ROOT / "data" / "permits.db"


def init_db(db_path=None) -> Path:
    """Create the database file and the permits table (safe to run repeatedly)."""
    db_path = Path(db_path) if db_path else get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return db_path


def get_write_connection(db_path=None) -> sqlite3.Connection:
    """Normal read/write connection. Setup scripts only - never given to the agent."""
    return sqlite3.connect(Path(db_path) if db_path else get_db_path())


def _authorizer(action, arg1, arg2, db_name, source):
    """SQLite calls this for every operation a statement wants to perform.

    We say yes only to: running a SELECT, calling built-in functions (COUNT,
    strftime...), and reading columns of the permits table. Everything else
    (INSERT, DROP, ATTACH, PRAGMA, reading sqlite_master ...) is denied.
    """
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 == ALLOWED_TABLE:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def get_readonly_connection(db_path=None, timeout_seconds: float = 5.0) -> sqlite3.Connection:
    """Open the database with all read-only protections enabled."""
    db_path = Path(db_path) if db_path else get_db_path()
    if not db_path.exists():
        # mode=ro would also fail, but this gives a clearer message.
        raise FileNotFoundError(f"Database file not found: {db_path.name}. Run: python -m database.seed")
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")  # must run BEFORE the authorizer is installed
    conn.set_authorizer(_authorizer)

    # Abort runaway queries (e.g. huge cross joins) after a few seconds.
    deadline = time.monotonic() + timeout_seconds
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 100_000)
    return conn
