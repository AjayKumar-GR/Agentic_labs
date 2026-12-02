"""Minimal MCP stdio client used by the host app to discover tools and call them."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from core.secrets_store import load_env_file


@dataclass
class ToolOutcome:
    is_error: bool
    text: str


def _params(entry: dict) -> StdioServerParameters:
    env = dict(os.environ)
    if entry.get("env_file"):
        env.update(load_env_file(entry["env_file"]))
    env.update(entry.get("extra_env", {}))
    return StdioServerParameters(command=entry["command"], args=entry["args"], env=env)


async def _with_session(entry: dict, fn, timeout: float):
    async def go():
        async with stdio_client(_params(entry)) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await fn(s)
    return await asyncio.wait_for(go(), timeout)


def list_tools(entry: dict, timeout: float = 60) -> list[dict]:
    async def fn(s):
        res = await s.list_tools()
        return [{"name": t.name, "description": (t.description or "").strip()} for t in res.tools]
    return asyncio.run(_with_session(entry, fn, timeout))


def call_tools(entry: dict, calls: list[tuple[str, dict]], timeout: float = 60) -> list[ToolOutcome]:
    """Run several tool calls in one server session."""
    async def fn(s):
        outs = []
        for name, args in calls:
            res = await s.call_tool(name, args)
            text = "".join(getattr(c, "text", "") for c in res.content)
            outs.append(ToolOutcome(bool(res.isError), text))
        return outs
    return asyncio.run(_with_session(entry, fn, timeout))
