# Lab 5 — On-the-Fly MCP Server Builder

A Streamlit app + AI agent that connects a new database to an AI platform **without writing code**:
collect parameters → test connection → generate MCP server → deploy → register → verify.
**Strictly read-only** (single `SELECT` only).

## Quick start (Windows)

```powershell
cd lab5
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Open **http://localhost:8501**. The sample database (`data/sample_store.db`) is pre-filled in the wizard.
Enter the connection details and press **Connect and build**: the agent tests, generates, deploys, registers
and verifies without further clicks. To replace a registered server, tick the replace box.
Optional: put `ANTHROPIC_API_KEY` in `.env` to enable the Claude chat agent.

Run tests: `.\.venv\Scripts\python.exe -m pytest -q`

## Folder structure
```
app.py            Streamlit wizard          agent/       Claude agent + ToolBox (the 6 operations)
core/             config, models, sql_guard, connection test, secrets store
mcp_server/       generator, template, validator, MCP client
deployment/       deployer (Docker / local fallback), aws_lambda (readiness only)
registry/         host MCP registry (JSON, duplicate-safe)
database/         sample data   generated_servers/  output   data/  sample DB + secrets (gitignored)
tests/ docs/
```

## Status notes (honest)
- **Claude Code**: the app's Register step also adds the server to Claude Code (local scope, this folder),
  replacing a local entry with the same name. Start a new Claude Code session to see it.
- **Docker**: implemented (build, run via `docker run -i`). If the daemon is not running, the deployer reports
  that and falls back to a clearly labelled `local-process` deployment. Start Docker Desktop to use containers.
- **AWS Lambda**: not deployed. A `lambda_handler.py` is generated and `deployment/aws_lambda.py` reports what is
  missing (boto3, AWS credentials, `LAMBDA_ROLE_ARN`). Nothing is faked.
- **PostgreSQL**: connection/generation code is implemented; automated tests cover only the rejection paths
  (no Postgres server is available in the test environment).

See `docs/` for architecture, security, deployment, troubleshooting and a demo script.
