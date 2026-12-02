"""The AI agent loop, tested with a fake Anthropic client (no network, no API key)."""
import copy
from types import SimpleNamespace

import anthropic
import pytest

try:                      # newer anthropic SDKs use httpx2, older ones httpx
    import httpx2 as httpx
except ImportError:       # pragma: no cover
    import httpx

from agent.document_agent import AgentError, DocumentAgent, normalize_content
from agent.pipeline import run_pipeline


class FakeClient:
    """Plays back scripted tool_use responses; records every request."""

    def __init__(self, scripted):
        self.scripted, self.calls = list(scripted), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.scripted.pop(0)
        if isinstance(item, Exception):
            raise item
        block = SimpleNamespace(type="tool_use", name="submit_document", id=f"tu_{len(self.calls)}", input=item)
        return SimpleNamespace(content=[block], stop_reason="tool_use")


def good_content(wf):
    return DocumentAgent(api_key="", use_ai=False)._offline_content(wf, "Job Aid")


def http_error(cls, status):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx.Response(status, request=req), body=None)


def test_no_key_means_offline_mode(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert DocumentAgent().mode == "offline"
    assert DocumentAgent(api_key="sk-x").mode == "ai"
    assert DocumentAgent(api_key="sk-x", use_ai=False).mode == "offline"


def test_model_comes_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "my-model")
    assert DocumentAgent(api_key="k").model == "my-model"


def test_ai_happy_path_sends_workflow_and_offers_tool(renewal_wf):
    fake = FakeClient([good_content(renewal_wf)])
    r = DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=["STEPS"]))
    assert r.mode == "ai" and r.validation.ok and r.corrections == 0
    call = fake.calls[0]
    # claude-sonnet-5-5 rejects forced tool use with a 400, so the choice must stay "auto"
    assert call["tool_choice"] == {"type": "auto"}
    assert [t["name"] for t in call["tools"]] == ["submit_document"]
    assert "submit_document" in call["messages"][0]["content"]
    assert "Never" in call["system"] or "NEVER" in call["system"]
    assert "Step" in call["messages"][0]["content"] and "Open the Online Renewal application" in call["messages"][0]["content"]


def test_missing_step_triggers_correction_round(renewal_wf):
    bad = good_content(renewal_wf)
    del bad["steps"][6]
    fake = FakeClient([bad, good_content(renewal_wf)])
    r = DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))
    assert r.corrections == 1 and r.validation.ok and r.repaired_steps == []
    follow_up = fake.calls[1]["messages"][-1]["content"][0]
    assert follow_up["type"] == "tool_result" and "7" in follow_up["content"]
    assert len(r.content["steps"]) == 12


def test_persistent_omission_is_repaired_verbatim_from_source(renewal_wf):
    bad = good_content(renewal_wf)
    by_num = {s["number"]: s for s in bad["steps"]}
    bad["steps"].remove(by_num["3"])                      # step omitted
    by_num["5"]["warnings"] = []                          # warning dropped
    by_num["9"].update(title="Payment", instruction="Collect payment.")   # meaning changed
    fake = FakeClient([bad, copy.deepcopy(bad), copy.deepcopy(bad)])
    r = DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))
    assert r.corrections == 2
    assert r.validation.ok
    assert r.repaired_steps == ["3", "5", "9"]
    assert [s["number"] for s in r.content["steps"]] == [str(i) for i in range(1, 13)]
    assert any("exactly as written" in m for m in r.content["missing_information"])


def test_ai_reordering_and_extra_steps_are_corrected(renewal_wf):
    bad = good_content(renewal_wf)
    bad["steps"].reverse()
    bad["steps"].append({"number": "99", "title": "Invented", "instruction": "Invented step"})
    fake = FakeClient([bad] * 3)
    r = DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))
    assert [s["number"] for s in r.content["steps"]] == [str(i) for i in range(1, 13)]


def test_pipeline_with_ai_that_drops_a_step_still_validates_files(tmp_path, renewal_wf, template):
    bad = good_content(renewal_wf)
    del bad["steps"][3]
    fake = FakeClient([bad, copy.deepcopy(bad), copy.deepcopy(bad)])
    r = run_pipeline(renewal_wf, "Job Aid", template, agent=DocumentAgent(api_key="k", client=fake), out_dir=tmp_path)
    assert r.agent.repaired_steps == ["4"]
    assert r.all_steps_confirmed


def test_authentication_error_is_friendly(renewal_wf):
    fake = FakeClient([http_error(anthropic.AuthenticationError, 401)])
    with pytest.raises(AgentError, match="API key"):
        DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))


def test_unknown_model_error_is_friendly(renewal_wf):
    fake = FakeClient([http_error(anthropic.NotFoundError, 404)])
    with pytest.raises(AgentError, match="Model"):
        DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))


def test_rate_limit_error_is_friendly(renewal_wf):
    fake = FakeClient([http_error(anthropic.RateLimitError, 429)])
    with pytest.raises(AgentError, match="rate limit"):
        DocumentAgent(api_key="k", client=fake).run(renewal_wf, "Job Aid", SimpleNamespace(name="T", required_sections=[]))


def test_normalize_content_handles_garbage():
    c = normalize_content({"steps": [{"number": 1, "instruction": None, "notes": "one note"}, "junk"],
                           "troubleshooting": ["plain", {"issue": "a", "resolution": "b"}], "tips": None})
    assert c["steps"][0]["number"] == "1" and c["steps"][0]["notes"] == ["one note"]
    assert len(c["steps"]) == 1 and c["tips"] == [] and len(c["troubleshooting"]) == 2
