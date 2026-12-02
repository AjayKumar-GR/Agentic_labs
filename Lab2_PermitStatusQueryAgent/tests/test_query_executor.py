import sqlite3

import pytest

from core.query_executor import MAX_ROWS, QueryError, get_permit_count, get_schema_info, run_query
from core.sql_validator import SQLValidationError
from database.seed import PERMITS


def test_select_returns_columns_and_rows(db_path):
    r = run_query("SELECT permit_id, status FROM permits LIMIT 3", db_path)
    assert r["columns"] == ["permit_id", "status"]
    assert r["row_count"] == 3 and len(r["rows"]) == 3
    assert r["truncated"] is False


def test_count_query(db_path):
    assert run_query("SELECT COUNT(*) AS n FROM permits", db_path)["rows"] == [[len(PERMITS)]]
    assert get_permit_count(db_path) == len(PERMITS)


def test_filtering(db_path):
    r = run_query("SELECT permit_id FROM permits WHERE permit_type='Electrical' AND status='Pending'", db_path)
    expected = sum(1 for p in PERMITS if p[1] == "Electrical" and p[3] == "Pending")
    assert r["row_count"] == expected > 0


def test_grouping(db_path):
    r = run_query("SELECT status, COUNT(*) AS n FROM permits GROUP BY status", db_path)
    assert dict(map(tuple, r["rows"])) == {
        s: sum(1 for p in PERMITS if p[3] == s) for s in ("Pending", "Approved", "Rejected", "Under Review")
    }


def test_sorting_most_recent_first(db_path):
    r = run_query("SELECT application_date FROM permits ORDER BY application_date DESC LIMIT 5", db_path)
    dates = [row[0] for row in r["rows"]]
    assert dates == sorted(dates, reverse=True)
    assert dates[0] == max(p[2] for p in PERMITS)


def test_june_date_range_is_inclusive_of_first_and_last_day(db_path):
    sql = "SELECT COUNT(*) FROM permits WHERE application_date >= '2026-06-01' AND application_date < '2026-07-01'"
    expected = sum(1 for p in PERMITS if "2026-06-01" <= p[2] <= "2026-06-30")
    assert run_query(sql, db_path)["rows"][0][0] == expected
    assert any(p[2] == "2026-06-01" for p in PERMITS) and any(p[2] == "2026-06-30" for p in PERMITS)


def test_no_rows_is_not_an_error(db_path):
    r = run_query("SELECT * FROM permits WHERE status='Nonexistent'", db_path)
    assert r["rows"] == [] and r["row_count"] == 0


def test_row_limit_is_enforced(tmp_path):
    from database.db import get_write_connection, init_db
    path = init_db(tmp_path / "big.db")
    conn = get_write_connection(path)
    conn.executemany(
        "INSERT INTO permits VALUES (?,?,?,?,?,?,?)",
        [(f"P{i}", "n", "Building", "2026-01-01", "Pending", "c", "d") for i in range(250)],
    )
    conn.commit(); conn.close()
    r = run_query("SELECT * FROM permits", path)
    assert r["row_count"] == MAX_ROWS == 100
    assert r["truncated"] is True


@pytest.mark.parametrize("sql", [
    "DELETE FROM permits;",
    "UPDATE permits SET status='Approved';",
    "DROP TABLE permits;",
    "INSERT INTO permits VALUES ('x','a','Building','2026-01-01','Pending','c','d');",
    "SELECT * FROM permits; DELETE FROM permits;",
])
def test_malicious_queries_rejected_and_data_untouched(db_path, sql):
    with pytest.raises(SQLValidationError):
        run_query(sql, db_path)
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM permits").fetchone()[0] == len(PERMITS)
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM permits WHERE status='Approved'").fetchone()[0] == \
        sum(1 for p in PERMITS if p[3] == "Approved")


def test_bad_column_gives_clear_query_error(db_path):
    with pytest.raises(QueryError, match="no such column"):
        run_query("SELECT nonsense FROM permits", db_path)


def test_missing_database_gives_query_error(tmp_path):
    with pytest.raises(QueryError, match="not found"):
        run_query("SELECT 1 FROM permits", tmp_path / "missing.db")


def test_error_messages_do_not_leak_paths(tmp_path):
    with pytest.raises(QueryError) as exc:
        run_query("SELECT 1 FROM permits", tmp_path / "missing.db")
    assert str(tmp_path) not in str(exc.value)


def test_schema_info(db_path):
    info = get_schema_info(db_path)
    assert info["total_records"] == len(PERMITS)
    assert info["earliest_application_date"] == min(p[2] for p in PERMITS)
    assert "Pending" in info["distinct_status_values"]
