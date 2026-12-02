# Architecture

## Components

| Component | File | Responsibility |
|---|---|---|
| UI | `app.py` | Collect question, display answer / SQL / table / DB count / errors. No AI or DB logic. |
| Agent | `agent/permit_agent.py` | Starts the MCP server, discovers tools, runs the Claude tool-calling loop |
| System prompt | `agent/instructions.md` | Rules, schema, date conventions, answer style |
| MCP server | `mcp_server/permit_server.py` | Exposes `query_permits` and `get_permit_schema` over stdio |
| Validator | `core/sql_validator.py` | Allows exactly one SELECT on `permits` |
| Executor | `core/query_executor.py` | Validates → read-only connection → rows (max 100) |
| DB layer | `database/db.py` | Connection factory (read-only: `mode=ro`, `query_only`, authorizer, timeout) |
| Data | `data/permits.db` | SQLite file produced by `database/seed.py` |

## Request flow

```
1  Staff types a question in Streamlit
2  app.py → ask_permit_agent(question)
3  agent launches  python -m mcp_server.permit_server  (stdio child process)
4  agent → server: initialize, list_tools          ← MCP discovery
5  agent → server: get_permit_schema               ← date range & valid values for the prompt
6  agent → Claude: system prompt + tools + question
7  Claude → agent: tool_use query_permits {sql}
8  agent → server: call_tool query_permits {sql}
9  server: validate_sql → read-only connection → execute → ≤100 rows
10 server → agent: {ok, columns, rows, row_count, truncated}   (or {ok:false, error})
11 agent → Claude: tool_result (is_error=true when rejected, so Claude can fix the SQL)
12 Claude → agent: plain-English answer (or another tool_use: loop, max 6 rounds)
13 agent → UI: answer + every SQL query + its rows
14 UI renders answer panel, SQL panel, results table
```

Sequence of one question:

```
UI        Agent            Claude API        MCP server        SQLite
 │ ask ───►│                   │                 │                │
 │         │── tools+question ►│                 │                │
 │         │◄── tool_use(sql) ─│                 │                │
 │         │── call_tool(sql) ────────────────►  │── validate ──► │
 │         │                   │                 │◄── rows ───────│
 │         │◄─ result JSON ────────────────────  │                │
 │         │── tool_result ───►│                 │                │
 │         │◄── answer text ───│                 │                │
 │◄ answer+SQL+rows ───────────│                 │                │
```

## Design decisions
- **stdio transport**: simplest MCP transport; works unchanged for Claude Code and our own agent.
- **`run_query` shared**: one code path to the database for the server and tests.
- **Dependency injection in `run_agent_loop`**: the Claude client and the tool-caller are parameters, so tests use fakes (no API credits) and a separate test uses the real MCP server.
- **Defence in depth**: validator + read-only file + `query_only` + authorizer + row limit + timeout. The prompt is a fourth, *non-critical* layer.
- **Errors are data**: a rejected query comes back as a tool result with `is_error`, letting the agent self-correct.
- **Secrets**: the API key stays in the Streamlit/agent process; the MCP server never receives it.
