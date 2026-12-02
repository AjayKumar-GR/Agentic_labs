import importlib.util

import pytest

from core.connection import test_connection as check_conn
from core.models import ConnectionParams
from core.sql_guard import UnsafeQueryError, validate_select
from mcp_server.generator import generate_server


@pytest.mark.parametrize("sql", [
    "SELECT 1", "select * from t;", "WITH a AS (SELECT 1) SELECT * FROM a",
    "SELECT 'drop table x delete' AS s", "SELECT 1 -- comment", 'SELECT "update" FROM t',
    "SELECT 'C:\\temp' AS p", "SELECT 1 /* note */", "SELECT '$5' AS price"])
def test_select_allowed(sql):
    assert validate_select(sql)


# Each of these looks like one harmless SELECT to a naive reader but is several statements
# (or a hidden call) to PostgreSQL.
@pytest.mark.parametrize("dialect", ["sqlite", "postgresql"])
@pytest.mark.parametrize("sql", [
    r"SELECT E'\''; COMMIT; DELETE FROM t; --'",           # backslash-escaped quote
    "SELECT 1 /* /* */ ' */ ; COMMIT; DELETE FROM t; --'",  # nested comment
    "SELECT 1 --x\r; COMMIT; DELETE FROM t",                # carriage return ends a comment
    "SELECT $a1$ ' $a1$; COMMIT; DELETE FROM t; --'",       # dollar quote with a digit in its tag
    "SELECT dblink_exec('dbname=d', 'DELETE FROM t')"])     # writes over a second connection
def test_hidden_statements_rejected(sql, dialect):
    with pytest.raises(UnsafeQueryError):
        validate_select(sql, dialect)


def test_semicolon_inside_text_only_allowed_on_sqlite():
    sql = "SELECT 'a;b' AS s"
    assert validate_select(sql, "sqlite")
    assert validate_select("SELECT 1;", "postgresql") == "SELECT 1"  # trailing one is dropped
    for dialect in ("postgresql", ""):  # unknown dialect gets the strict rule
        with pytest.raises(UnsafeQueryError):
            validate_select(sql, dialect)
    with pytest.raises(UnsafeQueryError):
        validate_select(sql)


@pytest.mark.parametrize("dialect,allowed", [("sqlite", True), ("postgresql", False)])
def test_generated_server_passes_its_dialect_to_the_guard(params, tmp_path, monkeypatch,
                                                          dialect, allowed):
    server = generate_server(params, tmp_path / "g").server_file
    spec = importlib.util.spec_from_file_location("gen_srv_dialect", server)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("MCP_DB_DIALECT", dialect)
    monkeypatch.setattr(mod, "_run", lambda sql, max_rows=None: {"sql": sql})  # no database needed
    if allowed:
        assert "a;b" in mod.run_select_query("SELECT 'a;b' AS s")
    else:
        with pytest.raises(ValueError, match="refused"):
            mod.run_select_query("SELECT 'a;b' AS s")


@pytest.mark.parametrize("sql", [
    "INSERT INTO t VALUES (1)", "UPDATE t SET a=1", "DELETE FROM t", "DROP TABLE t",
    "ALTER TABLE t ADD c int", "CREATE TABLE x(a)", "TRUNCATE t", "REPLACE INTO t VALUES (1)",
    "SELECT 1; SELECT 2", "SELECT 1; DROP TABLE t", "", "   ", "PRAGMA table_info(t)",
    "ATTACH DATABASE 'x' AS y", "WITH a AS (SELECT 1) DELETE FROM t", "SELECT * INTO n FROM t",
    "/* hi */ DROP TABLE t", "SELECT pg_sleep(100)", "SELECT 'unterminated"])
def test_writes_rejected(sql):
    with pytest.raises(UnsafeQueryError):
        validate_select(sql)


def test_valid_connection(params):
    r = check_conn(params)
    assert r.ok and r.status == "Connected" and "customers" in r.tables


def test_missing_file_rejected():
    r = check_conn(ConnectionParams(name="x", db_type="SQLite", database="/no/such.db"))
    assert not r.ok and r.status == "Failed"


def test_not_a_database(tmp_path):
    f = tmp_path / "bad.db"
    f.write_text("this is not sqlite" * 50)
    assert not check_conn(ConnectionParams(name="x", db_type="SQLite", database=str(f))).ok


def test_postgres_unreachable_rejected():
    r = check_conn(ConnectionParams(name="x", db_type="PostgreSQL", host="127.0.0.1", port=1,
                                    database="d", username="u", password="p"))
    assert not r.ok and r.status == "Failed"


def test_validation_messages():
    r = check_conn(ConnectionParams(name="", db_type="PostgreSQL"))
    assert not r.ok and "required" in r.message.lower()


def test_retry_after_failure(params):
    bad = ConnectionParams(name="x", db_type="SQLite", database="/nope.db")
    assert not check_conn(bad).ok
    assert check_conn(params).ok  # corrected parameters succeed
