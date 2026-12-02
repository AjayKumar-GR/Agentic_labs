"""The AI agent: Claude + the MCP permit tools.

What makes this an "agent" (not just a chatbot)?
  Claude does not know the permit data. Instead we give it TOOLS. It decides
  by itself when to use a tool, writes the arguments (the SQL), reads the
  result, and may call the tool again (e.g. to fix a mistake) before it
  finally answers. That decide -> act -> observe loop is the agent loop.

Data flow for one question:
  1. Open an MCP session to mcp_server/permit_server.py (a separate process).
  2. Ask the server which tools exist (list_tools)  -> real discovery, nothing hardcoded.
  3. Send question + tool descriptions to Claude (Anthropic API).
  4. Claude replies with a `tool_use` block containing SQL.
  5. We forward that call to the MCP server (call_tool); it validates and runs the SQL.
  6. We hand the JSON result back to Claude as a `tool_result`.
  7. Claude writes the plain-English answer. We return answer + SQL + rows to the UI.
"""
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INSTRUCTIONS_PATH = Path(__file__).resolve().parent / "instructions.md"
DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TOOL_ROUNDS = 6  # safety cap so the agent can never loop forever


# ---- Errors the UI can show as friendly messages --------------------------
class AgentError(Exception):
    """Base class: message is safe to display to staff."""


class MissingAPIKeyError(AgentError):
    pass


class MCPConnectionError(AgentError):
    pass


class AIRequestError(AgentError):
    pass


# ---- Result types ---------------------------------------------------------
@dataclass
class QueryRecord:
    """One call to the query_permits tool."""
    sql: str
    ok: bool
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    error: str = ""
    truncated: bool = False


@dataclass
class AgentResponse:
    answer: str
    queries: list = field(default_factory=list)  # list[QueryRecord]


def load_settings() -> tuple[str, str]:
    """Read ANTHROPIC_API_KEY / ANTHROPIC_MODEL from the environment (.env supported)."""
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        raise MissingAPIKeyError(
            "ANTHROPIC_API_KEY is missing. Open the .env file in the project folder, "
            "add your key as ANTHROPIC_API_KEY=..., save, and restart the app."
        )
    return api_key, (os.getenv("ANTHROPIC_MODEL") or "").strip() or DEFAULT_MODEL


def build_system_prompt(schema_facts: dict) -> str:
    template = INSTRUCTIONS_PATH.read_text(encoding="utf-8")
    return template.replace("{database_facts}", json.dumps(schema_facts, indent=2))


def mcp_tools_to_anthropic(mcp_tools) -> list:
    """Translate MCP tool descriptions into the format the Anthropic API expects."""
    return [
        {"name": t.name, "description": t.description or "", "input_schema": t.inputSchema}
        for t in mcp_tools
    ]


def _parse_tool_result(mcp_result) -> dict:
    """MCP returns content blocks; our server puts JSON text in the first block."""
    for block in mcp_result.content:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"ok": False, "error": text[:500]}
    return {"ok": False, "error": "The tool returned no data."}


async def run_agent_loop(client, model, system_prompt, tools, call_tool, question, history=None) -> AgentResponse:
    """The agent loop. `client` and `call_tool` are injected so tests can fake them.

    call_tool(name, arguments) -> dict   (in real use this calls the MCP server)
    """
    messages = list(history or []) + [{"role": "user", "content": question}]
    queries: list[QueryRecord] = []

    for _ in range(MAX_TOOL_ROUNDS):
        try:
            response = await asyncio.to_thread(
                client.messages.create,
                model=model, max_tokens=1500, system=system_prompt, tools=tools, messages=messages,
            )
        except Exception as exc:  # network, auth, rate limit, bad model name...
            raise AIRequestError(f"The AI request failed ({type(exc).__name__}). Check your API key, model name and internet connection.") from None

        tool_calls = [b for b in response.content if b.type == "tool_use"]
        if not tool_calls:
            answer = "".join(b.text for b in response.content if b.type == "text").strip()
            return AgentResponse(answer=answer or "(The model returned no text.)", queries=queries)

        # Keep Claude's tool_use message in the conversation, then answer each call.
        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for call in tool_calls:
            result = await call_tool(call.name, dict(call.input))
            if call.name == "query_permits":
                queries.append(QueryRecord(
                    sql=result.get("sql") or str(call.input.get("sql", "")),
                    ok=bool(result.get("ok")),
                    columns=result.get("columns", []),
                    rows=result.get("rows", []),
                    error=result.get("error", ""),
                    truncated=bool(result.get("truncated", False)),
                ))
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": json.dumps(result, default=str),
                "is_error": not result.get("ok", False),
            })
        messages.append({"role": "user", "content": tool_results})

    return AgentResponse(
        answer="I could not finish answering within the allowed number of steps. Please rephrase the question.",
        queries=queries,
    )


async def ask_permit_agent_async(question: str, history=None) -> AgentResponse:
    """Full pipeline: start the MCP server, discover tools, run the agent loop."""
    import anthropic
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    api_key, model = load_settings()  # fails early with a helpful message
    client = anthropic.Anthropic(api_key=api_key)

    # Launch the MCP server as a child process using the SAME Python (the venv).
    # We do not pass the API key to it - the server has no need for it.
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_server.permit_server"], cwd=str(PROJECT_ROOT),
    )
    try:
        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = mcp_tools_to_anthropic((await session.list_tools()).tools)

                async def call_tool(name, arguments):
                    return _parse_tool_result(await session.call_tool(name, arguments))

                facts = await call_tool("get_permit_schema", {})
                if not facts.get("ok"):
                    raise MCPConnectionError(facts.get("error", "The permit database could not be opened."))
                system_prompt = build_system_prompt(facts)
                return await run_agent_loop(client, model, system_prompt, tools, call_tool, question, history)
    except AgentError:
        raise
    except Exception as exc:
        # anyio wraps errors in (nested) ExceptionGroups; look at the real ones.
        errors = _leaf_exceptions(exc)
        for inner in errors:
            if isinstance(inner, AgentError):
                raise inner from None
        raise MCPConnectionError(f"Could not connect to the MCP permit server ({type(errors[0]).__name__}).") from None


def _leaf_exceptions(exc: BaseException) -> list:
    """Flatten an ExceptionGroup, however deeply nested, into the underlying exceptions."""
    inner = getattr(exc, "exceptions", None)
    if not inner:
        return [exc]
    return [leaf for e in inner for leaf in _leaf_exceptions(e)]


def ask_permit_agent(question: str, history=None) -> AgentResponse:
    """Synchronous wrapper (Streamlit calls this)."""
    return asyncio.run(ask_permit_agent_async(question, history))
