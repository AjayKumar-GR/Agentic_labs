import sqlite3

import pytest

from database.db import get_readonly_connection, init_db
from database.seed import PERMITS, seed


def test_database_and_table_are_created(tmp_path):
    path = init_db(tmp_path / "new.db")
    assert path.exists()
    cols = [r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(permits)")]
    assert cols == ["permit_id", "applicant_name", "permit_type", "application_date", "status", "county", "description"]


def test_seed_inserts_all_records(db_path):
    count = sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    assert count == len(PERMITS) >= 50


def test_seed_is_repeatable_no_duplicates(db_path):
    assert seed(db_path) == 0
    assert seed(db_path) == 0
    count = sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    assert count == len(PERMITS)


def test_seed_has_required_variety(db_path):
    conn = sqlite3.connect(db_path)
    statuses = {r[0] for r in conn.execute("SELECT DISTINCT status FROM permits")}
    assert statuses == {"Pending", "Approved", "Rejected", "Under Review"}
    types = {r[0] for r in conn.execute("SELECT DISTINCT permit_type FROM permits")}
    assert {"Building", "Electrical", "Plumbing"} <= types
    june = conn.execute("SELECT COUNT(*) FROM permits WHERE application_date LIKE '2026-06-%'").fetchone()[0]
    assert june >= 10


def test_readonly_connection_cannot_write(db_path):
    conn = get_readonly_connection(db_path)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM permits")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("INSERT INTO permits VALUES ('X','a','Building','2026-01-01','Pending','c','d')")
    conn.close()
    # data unchanged
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM permits").fetchone()[0] == len(PERMITS)


def test_readonly_connection_authorizer_blocks_other_tables_and_pragma(db_path):
    conn = get_readonly_connection(db_path)
    for sql in ("SELECT * FROM sqlite_master", "PRAGMA table_info(permits)", "ATTACH DATABASE ':memory:' AS x"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)
    conn.close()


def test_missing_database_gives_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        get_readonly_connection(tmp_path / "nope.db")
