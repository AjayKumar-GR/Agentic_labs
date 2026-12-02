"""SQLite access helpers.

Key idea for beginners
----------------------
A *transaction* groups several SQL statements so they either ALL happen or NONE
happen. The assignment write (update work order + consume approval + write audit
history) must be atomic, so we open connections in manual-transaction mode
(`isolation_level=None`) and wrap writes in the `transaction()` helper below.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "maintenance.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def utc_now() -> str:
    """Current UTC time as an ISO-8601 string (seconds precision)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def resolve_db_path(db_path: str | os.PathLike | None = None) -> Path:
    """Explicit argument > LAB3_DB_PATH env var > data/maintenance.db.

    The env var is how the Streamlit app tells the separately-spawned MCP server
    process (and the tests) which database file to use.
    """
    return Path(db_path or os.environ.get("LAB3_DB_PATH") or DEFAULT_DB_PATH)


def get_connection(db_path: str | os.PathLike | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)  # manual transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connect(db_path: str | os.PathLike | None = None):
    """Open a connection and always close it."""
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE ... COMMIT, or ROLLBACK if anything raises.

    BEGIN IMMEDIATE takes the write lock up-front, so two people clicking
    Approve at the same moment cannot both pass the "not yet assigned" check.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def init_db(db_path: str | os.PathLike | None = None) -> Path:
    """Create all tables (idempotent: CREATE TABLE IF NOT EXISTS)."""
    with connect(db_path) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return resolve_db_path(db_path)


def log_event(conn: sqlite3.Connection, work_order_id: str | None, event_type: str,
              actor: str, details: str = "") -> None:
    """Append one row to the audit trail. Never updated or deleted by the app."""
    conn.execute(
        "INSERT INTO audit_log (work_order_id, event_type, actor, details, event_time) "
        "VALUES (?, ?, ?, ?, ?)",
        (work_order_id, event_type, actor, details, utc_now()),
    )
