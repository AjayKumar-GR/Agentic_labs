"""The MCP server: exposes the permit database to AI agents as TOOLS.

What is happening here?
  MCP (Model Context Protocol) is a standard way for an AI app to discover and
  call tools that live in another process. This file is that other process.
  It runs over "stdio": the client starts this script and exchanges JSON
  messages through its stdin/stdout. (That is why we never print() here -
  stdout is the protocol channel. Logs must go to stderr.)

  Client (agent or Claude Code) --list_tools--> this server: "I offer query_permits"
  Client --call_tool(query_permits, {sql})--> run_query() --> JSON result back

Start manually (it will just wait for a client):  python -m mcp_server.permit_server
"""
import sys
from pathlib import Path

# Make `core` and `database` importable no matter how this file is launched.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from core.query_executor import QueryError, get_schema_info, run_query  # noqa: E402
from core.sql_validator import SQLValidationError  # noqa: E402

mcp = FastMCP("permit-database")


@mcp.tool()
def query_permits(sql: str) -> dict:
    """Run a read-only SQL SELECT query against the county permits database.

    Only a single SELECT statement on the `permits` table is allowed. Table columns:
    permit_id, applicant_name, permit_type, application_date (TEXT, YYYY-MM-DD),
    status (Pending / Approved / Rejected / Under Review), county, description.
    At most 100 rows are returned. On success returns columns, rows, row_count and
    truncated. On failure returns {"ok": false, "error": "..."} - read the error and
    fix the query.
    """
    # The docstring above is sent to the AI model as the tool description.
    try:
        result = run_query(sql)
        return {"ok": True, **result}
    except SQLValidationError as exc:
        return {"ok": False, "error_type": "rejected", "error": f"Query rejected: {exc}"}
    except QueryError as exc:
        return {"ok": False, "error_type": "failed", "error": str(exc)}
    except Exception:  # never leak internals (paths, stack traces) to the caller
        return {"ok": False, "error_type": "failed", "error": "Unexpected server error while running the query."}


@mcp.tool()
def get_permit_schema() -> dict:
    """Describe the permits table: columns, date range, and the distinct permit types,
    statuses and counties actually present. Call this if unsure which values exist."""
    try:
        return {"ok": True, **get_schema_info()}
    except Exception:
        return {"ok": False, "error": "Could not read the permit database."}


if __name__ == "__main__":
    mcp.run(transport="stdio")
