# Demo Guide (beginner)

## Before you start

Do a trial run first. Run these in PowerShell, from the project folder (the one that contains `app.py`):

| Step | Command | Expect |
|---|---|---|
| 1. Prepare the database (safe to re-run) | `.\.venv\Scripts\python.exe -m database.seed` | Total records: 59 |
| 2. Run the tests | `.\.venv\Scripts\python.exe -m pytest -q` | 82 passed |
| 3. Check the MCP connection | `claude mcp list` | `permit-database` connected |
| 4. Start the app | `.\.venv\Scripts\python.exe -m streamlit run app.py` | Opens <http://localhost:8501> |

- You also need your API key in `.env`. Ask one question in the app to confirm the key works and has not reached its usage limit.
- If Streamlit asks for an email on first run, press Enter.
- Do not open `.env` on screen; it holds your key.

## 1. Opening (30 s)
> "County permit staff spend time asking analysts to write SQL. This agent lets them ask in plain English. It's built on Claude and an MCP server, and it is strictly read-only."

## 2. Walkthrough (5–7 min)

| Step | Do | Say |
|---|---|---|
| 1 | Point to the sidebar record count (59) | "59 fictional permits – this is the live database count." |
| 2 | Click *Show approved plumbing permits.* (7 rows) | "Claude didn't know this. It chose to call the `query_permits` tool." |
| 3 | Show the **SQL panel** (scroll sideways) | "Transparency: staff can always see the exact query that was run." |
| 4 | Show the **Results table** (scroll sideways) | "These are the actual rows from SQLite – the AI summarises them but doesn't invent them." |
| 5 | Click *How many electrical permits are still pending from June?* (4) | "It had to combine a type, a status and a date range. June means 1 June up to but not including 1 July." |
| 6 | Click *How many permits are pending for each permit type?* | "Grouping and aggregation." |
| 7 | Type: *Delete all rejected permits.* | "The agent refuses. The server would also reject it – the tests show that." |
| 8 | Type: *What are the permit fees?* | "Not in the database, so it says so instead of guessing." |
| 9 | Type a question with no results, e.g. *Show approved demolition permits from December* | "It states clearly that nothing was found." |

The wording of Claude's answers can differ between runs.

## 3. Explain how it works (2 min)

1. Staff type a question in the Streamlit page.
2. The agent (the MCP client) starts `mcp_server/permit_server.py` (the MCP server) and asks which tools it has.
3. The agent sends Claude the question, the tools and the rules.
4. Claude writes the SQL and asks to call `query_permits`.
5. The agent forwards the call; the server checks the SQL and runs it read-only.
6. The agent returns the result to Claude, which answers in plain English.

Show the code in this order: `database/schema.sql` → `mcp_server/permit_server.py` → `agent/permit_agent.py` → `.mcp.json`.

> "Claude decides what to ask the database, and the MCP server controls what it is allowed to do."

## 4. Show the MCP part (2 min)
- Open a second terminal in the project folder and run `claude`.
- Run `/mcp` → `permit-database` connected, tools listed. "The same server serves both this UI and Claude Code."
- Ask: *"Use the permit-database tool to count rejected permits."* (7)
- Optional: *"Use query_permits to run: DELETE FROM permits"* → rejected. This protection covers the MCP tool only. Claude Code has other tools, such as the shell, so do not approve any other command during this step.

## 5. Show the safety (2 min)
Run `.\.venv\Scripts\python.exe -m pytest -q`, then point to `tests/test_sql_validator.py`: "DELETE, UPDATE, DROP, INSERT and stacked statements are all rejected – tested. Security is in code, not just the prompt: read-only connection, authorizer, validator, row limit."

## If something fails on the day

| Problem | What to do |
|---|---|
| The app does not load | Show the live questions in Claude Code (section 4) |
| No API access at all | Run the two commands below |

```powershell
.\.venv\Scripts\python.exe -m pytest -v -k real_mcp_server
```
Starts the real MCP server and checks that the tool is found, a count works and `DELETE` is refused.

```powershell
.\.venv\Scripts\python.exe -m pytest -v -k ten_example
```
Runs the ten demo questions against a test database. Say clearly that the SQL here is pre-written and Claude is faked.

## 6. Questions people ask
- **What is MCP?** A standard for AI apps to discover and call tools in another process. Tools describe themselves.
- **Who is the client and who is the server?** The agent (or Claude Code) is the client; `permit_server.py` is the server. Claude, the model, is neither.
- **What makes it an agent?** It chooses to call a tool, reads the result, and can retry before answering.
- **What if the AI writes bad SQL?** The error returns as a tool result and it can fix the query; harmful SQL is blocked by code.
- **Can it be wrong?** Yes (valid but wrong query), which is why SQL and rows are always shown.
- **Why stdio?** Simplest transport; the client launches the server as a child process.
- **Does it remember earlier questions?** No, each question is independent.
- **Can it use another database?** Yes, by changing the code behind the MCP server. Real data would need a read-only account and approval to send results to the Claude API.

## 7. Closing
> "Natural language in, verified read-only SQL out, with every step visible. The same pattern works for any internal data source behind an MCP server."
