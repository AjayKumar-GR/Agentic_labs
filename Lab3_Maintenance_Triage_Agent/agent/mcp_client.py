"""MCP *client*: how our application talks to the MCP server.

The agent and the dashboard never touch the database for queue reads or assignment
writes directly - they start the MCP server as a subprocess (stdio) and call its
two tools, exactly like Claude Code would. Each call opens a short-lived session.

Least privilege: the server subprocess only receives the DB path and PYTHONPATH,
NOT our environment, so it never sees ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from database.db import resolve_db_path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class MCPToolError(RuntimeError):
    pass


class MaintenanceMCPClient:
    def __init__(self, db_path=None):
        self.db_path = str(resolve_db_path(db_path))

    def _params(self) -> StdioServerParameters:
        return StdioServerParameters(
            command=sys.executable,                      # the same venv Python
            args=["-m", "mcp_server.maintenance_server"],
            cwd=str(PROJECT_ROOT),
            env={"LAB3_DB_PATH": self.db_path, "PYTHONPATH": str(PROJECT_ROOT)},
        )

    async def _with_session(self, fn):
        async with stdio_client(self._params()) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)

    def list_tools(self) -> list[str]:
        async def go(s):
            return [t.name for t in (await s.list_tools()).tools]
        return asyncio.run(self._with_session(go))

    def call_tool(self, name: str, arguments: dict) -> dict:
        async def go(s):
            return await s.call_tool(name, arguments)
        result = asyncio.run(self._with_session(go))
        text = "".join(getattr(c, "text", "") for c in result.content)
        if result.isError:
            raise MCPToolError(f"MCP tool '{name}' failed: {text[:300]}")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise MCPToolError(f"MCP tool '{name}' returned non-JSON output.") from exc

    # -- the two primary tools ----------------------------------------------
    def get_work_order_queue(self, status: str = "Open", include_triaged: bool = True,
                             limit: int = 100) -> dict:
        return self.call_tool("get_work_order_queue",
                              {"status": status, "include_triaged": include_triaged, "limit": limit})

    def assign_work_order(self, work_order_id: str, crew: str, approval_reference: str) -> dict:
        return self.call_tool("assign_work_order", {"work_order_id": work_order_id, "crew": crew,
                                                    "approval_reference": approval_reference})
