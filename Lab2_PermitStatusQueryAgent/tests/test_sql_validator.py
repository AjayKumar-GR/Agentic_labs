import pytest

from core.sql_validator import SQLValidationError, validate_sql


@pytest.mark.parametrize("sql", [
    "SELECT * FROM permits",
    "select count(*) from permits where status = 'Pending'",
    "SELECT * FROM permits;",
    "SELECT permit_type, COUNT(*) FROM permits GROUP BY permit_type ORDER BY 2 DESC",
    "SELECT * FROM permits WHERE description LIKE '%delete%'",          # keyword inside a string is fine
    "SELECT * FROM permits WHERE applicant_name = 'O''Brien; DROP'",    # ; and DROP inside a string are fine
    "SELECT * FROM permits WHERE permit_id IN (SELECT permit_id FROM permits WHERE status='Rejected')",
    'SELECT * FROM "permits"',
])
def test_valid_selects_are_accepted(sql):
    assert validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM permits;",
    "UPDATE permits SET status='Approved';",
    "DROP TABLE permits;",
    "INSERT INTO permits VALUES ('PRM-X','A','Building','2026-01-01','Pending','C','D');",
    "ALTER TABLE permits ADD COLUMN x TEXT",
    "CREATE TABLE evil (a int)",
    "REPLACE INTO permits VALUES ('a','b','c','d','e','f','g')",
    "TRUNCATE TABLE permits",
    "ATTACH DATABASE 'other.db' AS o",
    "DETACH DATABASE o",
    "PRAGMA writable_schema = 1",
    "PRAGMA table_info(permits)",
    "VACUUM",
    "WITH x AS (SELECT 1) DELETE FROM permits",
    "  \n DELETE FROM permits",
    "SELECT * FROM permits WHERE 1=1 UNION SELECT * FROM sqlite_master",
])
def test_write_and_dangerous_statements_are_rejected(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM permits; DELETE FROM permits;",
    "SELECT * FROM permits; SELECT * FROM permits",
    "SELECT 1;;",
])
def test_multiple_statements_are_rejected(sql):
    with pytest.raises(SQLValidationError, match="(?i)multiple"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM users",
    "SELECT * FROM permits JOIN users ON 1=1",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM permits -- hide",
    "SELECT * FROM permits /* hide */",
])
def test_other_tables_and_comments_are_rejected(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


@pytest.mark.parametrize("sql", ["", "   ", None, 123])
def test_empty_or_non_string_rejected(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


def test_trailing_semicolon_is_removed():
    assert validate_sql("SELECT * FROM permits;") == "SELECT * FROM permits"
