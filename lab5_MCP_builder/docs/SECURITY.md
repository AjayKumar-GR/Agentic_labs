# Security

Read-only is enforced in code and by the database (never by the AI prompt):
1. **Code guard** (`core/sql_guard.py`): exactly one `SELECT`/`WITH…SELECT`; rejects INSERT, UPDATE, DELETE, DROP,
   ALTER, CREATE, TRUNCATE, REPLACE, multiple statements, PRAGMA/ATTACH, `SELECT … INTO`, `pg_sleep`, etc.
   String literals and comments are stripped before keyword checks. It also refuses nested comments, unquoted `$`,
   backslashes in `E'…'` strings and, for PostgreSQL, any `;` other than a trailing one (even inside quoted text).
2. **Read-only connection**: SQLite opened with `mode=ro` + `PRAGMA query_only`; a test bypasses the guard and
   confirms SQLite itself refuses writes. PostgreSQL uses read-only transactions, but SQL containing several
   statements can `COMMIT` out of one, so they are **not** a barrier on their own.
3. **Database role** (set this up yourself): for PostgreSQL, connect as a role that only has `SELECT` grants.
   The guard is a keyword filter, not a full SQL parser, so this is the protection that does not depend on it.
4. **Limits**: row cap (`MCP_MAX_ROWS`, default 100) and timeout (`MCP_QUERY_TIMEOUT`, default 10s).

Servers generated earlier carry their own copy of the guard: **regenerate and redeploy** them to pick up changes.

Credentials: kept in memory in the UI, written to `data/secrets/<name>.env` (gitignored, chmod 600 where supported),
passed to servers only as environment variables / `docker --env-file`. Generated code never contains them, and the
validator fails the build if a password value appears. Passwords are masked in the UI and excluded from `repr`.
Known limitation: the secrets file is plain text on disk — use a secrets manager in production.
