"""Agent tests. Claude is replaced by a scripted fake, so no API key or credits are needed.

The 10 example questions run the REAL SQL against a REAL (temp) database, which proves
the data supports each question. A final test talks to the REAL MCP server over stdio.
"""
import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from agent import permit_agent
from agent.permit_agent import (
    AIRequestError, MissingAPIKeyError, build_system_prompt, load_settings, run_agent_loop,
)
from core.query_executor import run_query
from core.sql_validator import SQLValidationError
from database.seed import PERMITS, seed

JUNE = "application_date >= '2026-06-01' AND application_date < '2026-07-01'"

# (question, SQL the fake "Claude" generates, function(rows) -> bool checking the true answer)
TEN_QUESTIONS = [
    ("How many permits are in the database?", "SELECT COUNT(*) AS total FROM permits",
     lambda r: r == [[len(PERMITS)]]),
    ("How many electrical permits are pending?",
     "SELECT COUNT(*) FROM permits WHERE permit_type='Electrical' AND status='Pending'",
     lambda r: r[0][0] == sum(1 for p in PERMITS if p[1] == "Electrical" and p[3] == "Pending")),
    ("Show all pending permits.", "SELECT * FROM permits WHERE status='Pending'",
     lambda r: len(r) == sum(1 for p in PERMITS if p[3] == "Pending")),
    ("How many permits were submitted in June?", f"SELECT COUNT(*) FROM permits WHERE {JUNE}",
     lambda r: r[0][0] == sum(1 for p in PERMITS if p[2].startswith("2026-06"))),
    ("Show approved plumbing permits.",
     "SELECT * FROM permits WHERE permit_type='Plumbing' AND status='Approved'",
     lambda r: len(r) == sum(1 for p in PERMITS if p[1] == "Plumbing" and p[3] == "Approved") > 0),
    ("Which permits are currently under review?", "SELECT * FROM permits WHERE status='Under Review'",
     lambda r: len(r) == sum(1 for p in PERMITS if p[3] == "Under Review") > 0),
    ("How many permits were rejected?", "SELECT COUNT(*) FROM permits WHERE status='Rejected'",
     lambda r: r[0][0] == sum(1 for p in PERMITS if p[3] == "Rejected")),
    ("Show the five most recent permit applications.",
     "SELECT * FROM permits ORDER BY application_date DESC, permit_id DESC LIMIT 5",
     lambda r: len(r) == 5 and r[0][3] == max(p[2] for p in PERMITS)),
    ("How many permits are pending for each permit type?",
     "SELECT permit_type, COUNT(*) AS n FROM permits WHERE status='Pending' GROUP BY permit_type ORDER BY n DESC",
     lambda r: sum(x[1] for x in r) == sum(1 for p in PERMITS if p[3] == "Pending")),
    ("How many electrical permits are still pending from June?",
     f"SELECT COUNT(*) FROM permits WHERE permit_type='Electrical' AND status='Pending' AND {JUNE}",
     lambda r: r[0][0] == sum(1 for p in PERMITS if p[1] == "Electrical" and p[3] == "Pending" and p[2].startswith("2026-06")) > 0),
]


# ---- Fakes -----------------------------------------------------------------
def tool_use(sql, id="tu_1"):
    return SimpleNamespace(content=[SimpleNamespace(type="tool_use", id=id, name="query_permits", input={"sql": sql})])


def text(msg):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=msg)])


class FakeClaude:
    """Returns the scripted responses in order and records what it was sent."""
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_call_tool(db_path):
    """Stands in for the MCP server: same behaviour as permit_server.query_permits, on the temp DB."""
    async def call_tool(name, arguments):
        try:
            return {"ok": True, **run_query(arguments["sql"], db_path)}
        except SQLValidationError as exc:
            return {"ok": False, "error": f"Query rejected: {exc}"}
    return call_tool


def run_loop(client, call_tool, question="q"):
    return asyncio.run(run_agent_loop(client, "test-model", "system", [], call_tool, question))


# ---- Tests ----------------------------------------------------------------
@pytest.mark.parametrize("question,sql,check", TEN_QUESTIONS, ids=[f"Q{i}" for i in range(1, 11)])
def test_ten_example_questions(db_path, question, sql, check):
    client = FakeClaude(tool_use(sql), text("Here is the answer."))
    resp = run_loop(client, make_call_tool(db_path), question)
    assert resp.answer == "Here is the answer."
    assert len(resp.queries) == 1 and resp.queries[0].ok
    assert resp.queries[0].sql == sql          # exact SQL is exposed for the UI
    assert check(resp.queries[0].rows)         # rows are the real database rows
    # The user's question really reached the model:
    assert client.calls[0]["messages"][0]["content"] == question


def test_tool_result_is_sent_back_to_model(db_path):
    client = FakeClaude(tool_use("SELECT COUNT(*) FROM permits"), text("done"))
    run_loop(client, make_call_tool(db_path))
    last_message = client.calls[1]["messages"][-1]
    result = last_message["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "tu_1"
    assert json.loads(result["content"])["rows"] == [[len(PERMITS)]]


def test_rejected_sql_is_reported_and_agent_can_recover(db_path):
    client = FakeClaude(tool_use("DELETE FROM permits", "a"), tool_use("SELECT COUNT(*) FROM permits", "b"), text("ok"))
    resp = run_loop(client, make_call_tool(db_path))
    assert [q.ok for q in resp.queries] == [False, True]
    assert "rejected" in resp.queries[0].error.lower()
    # the rejection was passed to the model flagged as an error
    # (messages: [question, assistant tool_use, FIRST tool_result, ...])
    first_result = client.calls[1]["messages"][2]["content"][0]
    assert first_result["is_error"] is True


def test_no_records_found_is_passed_through(db_path):
    client = FakeClaude(tool_use("SELECT * FROM permits WHERE status='Rejected' AND permit_type='Nothing'"),
                        text("No matching records were found."))
    resp = run_loop(client, make_call_tool(db_path))
    assert resp.queries[0].ok and resp.queries[0].rows == []


def test_question_without_tool_needed(db_path):
    client = FakeClaude(text("I can't answer that from the permit database."))
    resp = run_loop(client, make_call_tool(db_path), "What is the weather?")
    assert resp.queries == [] and "can't answer" in resp.answer


def test_agent_stops_after_max_rounds(db_path):
    client = FakeClaude(*[tool_use("SELECT 1 FROM permits", f"t{i}") for i in range(20)])
    resp = run_loop(client, make_call_tool(db_path))
    assert len(client.calls) == permit_agent.MAX_TOOL_ROUNDS
    assert "could not finish" in resp.answer


def test_ai_api_failure_becomes_friendly_error(db_path):
    client = FakeClaude(RuntimeError("boom secret-key-123"))
    with pytest.raises(AIRequestError) as exc:
        run_loop(client, make_call_tool(db_path))
    assert "secret-key-123" not in str(exc.value)


def test_ai_failure_inside_mcp_session_is_not_reported_as_connection_error(monkeypatch):
    """The MCP session's task groups nest our error in ExceptionGroups; it must still surface."""
    import anthropic

    seed()
    monkeypatch.setattr(permit_agent, "load_settings", lambda: ("dummy-not-a-real-key", "test-model"))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **k: FakeClaude(RuntimeError("boom")))
    with pytest.raises(AIRequestError):
        permit_agent.ask_permit_agent("q")


def test_missing_api_key_message(monkeypatch):
    monkeypatch.setattr(permit_agent, "load_dotenv", lambda *a, **k: None)  # ignore the real .env
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(MissingAPIKeyError, match=r"\.env"):
        load_settings()


def test_settings_use_env_values_and_default_model(monkeypatch):
    monkeypatch.setattr(permit_agent, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-a-real-key")
    monkeypatch.setenv("ANTHROPIC_MODEL", "")
    assert load_settings() == ("dummy-not-a-real-key", permit_agent.DEFAULT_MODEL)


def test_system_prompt_contains_safety_rules_and_facts():
    prompt = build_system_prompt({"total_records": 59})
    assert "Never invent" in prompt and "ONLY data returned" in prompt
    assert '"total_records": 59' in prompt and "{database_facts}" not in prompt


def test_real_mcp_server_over_stdio_is_discoverable_and_read_only():
    """Starts the actual MCP server process and talks to it like any MCP client."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seed()  # make sure data/permits.db exists (idempotent)

    async def scenario():
        params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.permit_server"],
                                       cwd=str(permit_agent.PROJECT_ROOT))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                ok = json.loads((await s.call_tool("query_permits", {"sql": "SELECT COUNT(*) FROM permits"})).content[0].text)
                bad = json.loads((await s.call_tool("query_permits", {"sql": "DELETE FROM permits"})).content[0].text)
                after = json.loads((await s.call_tool("query_permits", {"sql": "SELECT COUNT(*) FROM permits"})).content[0].text)
                return names, ok, bad, after

    names, ok, bad, after = asyncio.run(scenario())
    assert "query_permits" in names
    assert ok["ok"] and ok["rows"][0][0] >= len(PERMITS)
    assert bad["ok"] is False and "rejected" in bad["error"].lower()
    assert after["rows"] == ok["rows"]
