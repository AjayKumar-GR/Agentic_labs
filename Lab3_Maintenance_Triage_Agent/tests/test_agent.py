"""Agent tests. The Anthropic API is replaced by a fake: NO API key or credits are used."""
from types import SimpleNamespace

import pytest

from agent.mcp_client import MaintenanceMCPClient
from agent.triage_agent import TriageAgent
from core import work_order_service as wos
from core.approval_service import ApprovalError
from database.db import connect
from models.schemas import Urgency


class FakeLLM:
    """Mimics anthropic.Anthropic().messages.create(...) returning a forced tool_use block."""
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        answer = self.answer(kwargs) if callable(self.answer) else self.answer
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="record_triage", input=answer)])


def llm_answer(urgency="Routine", safety=False, crew="General Maintenance Crew"):
    return {"urgency": urgency, "safety_flag": safety, "recommended_crew": crew,
            "reasoning": "model reasoning", "production_impact": "none", "confidence": 0.8, "symptoms": ["x"]}


class RecordingMCP(MaintenanceMCPClient):
    """Real MCP client that records which tools were called."""
    def __init__(self, db):
        super().__init__(db)
        self.log = []

    def call_tool(self, name, arguments):
        self.log.append(name)
        return super().call_tool(name, arguments)


def test_agent_reads_queue_via_mcp_tool_and_never_assigns_during_triage(db):
    mcp = RecordingMCP(db)
    agent = TriageAgent(mcp_client=mcp, llm_client=FakeLLM(llm_answer()), db_path=db)
    proposals = agent.triage()
    assert mcp.log == ["get_work_order_queue"]                 # exactly one read, no write tool
    assert len(proposals) == 18
    assert all(o["assigned_crew"] is None for o in wos.list_queue(db_path=db))
    assert wos.dashboard_metrics(db)["assigned"] == 3          # only the 3 seeded assignments
    assert all(p.approval_status.value == "Pending Approval" and p.assigned_crew is None for p in proposals)


def test_llm_routine_answer_cannot_downgrade_safety_keyword_order(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer("Routine")), db_path=db)
    by_id = {p.work_order_id: p for p in agent.triage()}
    for wid in ("WO-1005", "WO-1006", "WO-1009", "WO-1013", "WO-1017"):
        p = by_id[wid]
        assert p.urgency == Urgency.SAFETY_CRITICAL and p.safety_flag
        assert p.recommended_crew == "Safety Response Crew"
        assert "overridden" in p.reasoning
    assert wos.get_work_order("WO-1013", db)["urgency"] == "Safety Critical"   # persisted too


def test_llm_production_stopping_with_injury_risk_becomes_safety_critical(db):
    wid = wos.create_work_order("Press", "Press", "Bay", "Press stopped, injury risk to operator", "Op", db)
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer("Production Stopping")), db_path=db)
    p = next(x for x in agent.triage() if x.work_order_id == wid)
    assert p.urgency == Urgency.SAFETY_CRITICAL


def test_llm_crew_choice_honoured_for_non_safety_and_validated(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer("Routine", crew="CNC Specialist Crew")), db_path=db)
    p = next(x for x in agent.triage() if x.work_order_id == "WO-1002")
    assert p.recommended_crew == "CNC Specialist Crew" and p.triage_source == "AI + safety rules"


def test_invented_crew_name_from_llm_is_not_used(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer("Routine", crew="Ninja Crew")), db_path=db)
    p = next(x for x in agent.triage() if x.work_order_id == "WO-1002")
    assert p.recommended_crew == "CNC Specialist Crew"          # router fallback
    assert "Ninja Crew" in p.reasoning


def test_invalid_llm_output_falls_back_to_rules(db):
    bad = {"urgency": "Super Duper Urgent", "safety_flag": False, "recommended_crew": "x",
           "reasoning": "r", "production_impact": "p", "confidence": 9}
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(bad), db_path=db)
    p = next(x for x in agent.triage() if x.work_order_id == "WO-1003")
    assert p.urgency == Urgency.PRODUCTION_STOPPING and p.triage_source.startswith("Rules only")


def test_api_error_falls_back_to_rules_and_does_not_leak_message(db):
    secret = "sk-ant-SECRET-123"
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(error=RuntimeError(f"auth failed {secret}")), db_path=db)
    proposals = agent.triage()
    assert len(proposals) == 18
    blob = " ".join(p.triage_source + p.reasoning for p in proposals)
    assert secret not in blob and "RuntimeError" in blob


def test_no_api_key_mode_still_triages_with_rules(db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    agent = TriageAgent(mcp_client=RecordingMCP(db), db_path=db)
    agent.llm = None
    ps = agent.triage()
    assert all("no API key" in p.triage_source for p in ps)


def test_llm_receives_work_order_data_and_no_assign_tool(db):
    llm = FakeLLM(llm_answer())
    TriageAgent(mcp_client=RecordingMCP(db), llm_client=llm, db_path=db).triage()
    call = llm.calls[0]
    assert [t["name"] for t in call["tools"]] == ["record_triage"]      # the model is never offered assign_work_order
    assert call["tool_choice"] == {"type": "tool", "name": "record_triage"}
    assert "WO-" in call["messages"][0]["content"]


def test_triage_only_processes_untriaged_by_default(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer()), db_path=db)
    assert len(agent.triage()) == 18
    assert agent.triage() == []                                         # nothing new
    wos.reset_triage(db)
    assert len(agent.triage()) == 18


def test_assign_after_approval_end_to_end(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer()), db_path=db)
    agent.triage()
    crew = wos.get_work_order("WO-1003", db)["recommended_crew"]
    res = agent.assign_after_approval("WO-1003", crew, "Maintenance Lead")
    assert res["success"] and wos.get_work_order("WO-1003", db)["assigned_crew"] == crew


def test_assign_after_approval_with_changed_crew_assigns_the_changed_crew(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer()), db_path=db)
    agent.triage()
    wos.change_proposed_crew("WO-1003", "Electrical Maintenance Crew", "Lead", db)
    assert wos.get_work_order("WO-1003", db)["assigned_crew"] is None   # change alone assigns nothing
    res = agent.assign_after_approval("WO-1003", "Electrical Maintenance Crew", "Lead")
    assert res["success"] and res["assigned_crew"] == "Electrical Maintenance Crew"


def test_assign_after_approval_refuses_untriaged_order(db):
    agent = TriageAgent(mcp_client=RecordingMCP(db), llm_client=FakeLLM(llm_answer()), db_path=db)
    with pytest.raises(ApprovalError, match="run triage"):
        agent.assign_after_approval("WO-1003", "Mechanical Maintenance Crew", "Lead")
