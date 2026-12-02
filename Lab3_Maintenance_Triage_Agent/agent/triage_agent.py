"""The Maintenance Triage Agent.

LEARNING NOTES
--------------
What is the agent?
    A program that pursues a goal by *observing*, *deciding* and *acting through tools*:
        observe  -> call the MCP tool get_work_order_queue (real data, not hard-coded)
        analyse  -> ask Claude to analyse each work order (structured output)
        decide   -> deterministic safety rules + crew router validate/override the AI
        propose  -> produce TriageProposal objects for a HUMAN to review
    It stops there. Assignment is a separate, human-triggered step (see assign_after_approval).

How is that different from a chatbot?
    A chatbot only turns your text into reply text. This agent calls tools against real
    systems, applies rules to the model's output, and produces validated records.

Why can't the LLM do the assignment?
    Structurally: the LLM is never given the assign tool. Claude is only offered a single
    "record_triage" schema (to force structured JSON). The assign_work_order MCP tool is
    only reachable from `assign_after_approval`, which the dashboard calls after a click.

Operations are kept in separate functions on purpose:
    fetch_queue -> analyse_with_llm (classification) -> build_proposal (recommendation)
    -> [human approval: core.approval_service] -> assign_after_approval (assignment)
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv
from pydantic import ValidationError

from agent.classification import resolve_urgency
from agent.mcp_client import MaintenanceMCPClient
from core import crew_router, work_order_service
from core.approval_service import issue_approval
from models.schemas import LLMTriageOutput, TriageProposal, Urgency

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "claude-haiku-5-5"
INSTRUCTIONS = (Path(__file__).resolve().parent / "instructions.md").read_text(encoding="utf-8")

RECORD_TRIAGE_TOOL = {
    "name": "record_triage",
    "description": "Record the structured triage analysis for the work order.",
    "input_schema": {
        "type": "object",
        "properties": {
            "symptoms": {"type": "array", "items": {"type": "string"}},
            "urgency": {"type": "string", "enum": [u.value for u in Urgency]},
            "safety_flag": {"type": "boolean"},
            "recommended_crew": {"type": "string"},
            "reasoning": {"type": "string"},
            "production_impact": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["urgency", "safety_flag", "recommended_crew", "reasoning",
                     "production_impact", "confidence"],
    },
}


def api_key_configured() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def make_llm_client():
    """Return an Anthropic client, or None when no key is configured."""
    if not api_key_configured():
        return None
    import anthropic
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment


class TriageAgent:
    def __init__(self, mcp_client: MaintenanceMCPClient | None = None, llm_client=None,
                 model: str | None = None, db_path=None, max_workers: int = 4):
        self.mcp = mcp_client or MaintenanceMCPClient(db_path)
        self.llm = llm_client if llm_client is not None else make_llm_client()
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "").strip() or DEFAULT_MODEL
        self.db_path = db_path
        self.max_workers = max_workers

    # ---- step 1: OBSERVE ---------------------------------------------------
    def fetch_queue(self, only_untriaged: bool = True) -> list[dict]:
        """Call the real MCP read tool. The agent has no other source of work orders."""
        result = self.mcp.get_work_order_queue(status="Open", include_triaged=not only_untriaged)
        if not result.get("success"):
            raise RuntimeError(f"get_work_order_queue failed: {result.get('error')}")
        return result["work_orders"]

    # ---- step 2: ANALYSE (classification by the LLM) -------------------------
    def analyse_with_llm(self, order: dict, crew_info: list[dict]) -> LLMTriageOutput:
        """Ask Claude for a structured analysis. Raises on any problem (caller falls back)."""
        if self.llm is None:
            raise RuntimeError("no API key configured")
        crews = "\n".join(f"- {c['crew_name']}: {c['specialty']}" for c in crew_info
                          if c["availability"] == "Available")
        payload = {k: order.get(k) for k in ("work_order_id", "machine_name", "machine_type",
                                             "location", "description", "submitted_by", "created_at")}
        resp = self.llm.messages.create(
            model=self.model, max_tokens=800,
            system=f"{INSTRUCTIONS}\n\nAVAILABLE CREWS:\n{crews}",
            tools=[RECORD_TRIAGE_TOOL],
            tool_choice={"type": "tool", "name": "record_triage"},   # force structured output
            messages=[{"role": "user", "content": "Work order to triage:\n" + json.dumps(payload, indent=2)}],
        )
        block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
        if block is None:
            raise ValueError("model returned no structured triage")
        return LLMTriageOutput.model_validate(block.input)   # never trust raw LLM output

    # ---- step 3: DECIDE + RECOMMEND (rules validate the LLM) -----------------
    def build_proposal(self, order: dict, llm_out: LLMTriageOutput | None, availability: dict[str, str],
                       fallback_reason: str | None = None) -> TriageProposal:
        """Combine AI opinion + deterministic safety/routing into a validated proposal."""
        text = order["description"]
        decision = resolve_urgency(text, llm_out.urgency if llm_out else None,
                                   llm_out.safety_flag if llm_out else False)
        route = crew_router.route_crew(order.get("machine_type", ""), text, decision.urgency,
                                       decision.safety_flag, availability)

        crew, warning = route.crew_name, route.unavailable_warning
        notes = []
        if llm_out and not decision.safety_flag:
            # Honour the AI's crew only if it is a real, available crew; otherwise use the router's.
            suggested = llm_out.recommended_crew
            if availability.get(suggested) == "Available":
                if suggested != route.crew_name:
                    notes.append(f"Routing rules suggested '{route.crew_name}'; AI chose '{suggested}'.")
                crew, warning = suggested, None
            else:
                notes.append(f"AI suggested unknown/unavailable crew '{suggested}'; used routing rules.")
        elif llm_out and decision.safety_flag:
            notes.append("Safety-critical: crew fixed by routing rule (Safety Response Crew).")

        if llm_out:
            reasoning = llm_out.reasoning
            impact, conf, source = llm_out.production_impact, llm_out.confidence, "AI + safety rules"
        else:
            reasoning = "Rule-based triage only. " + route.rationale
            impact = {Urgency.SAFETY_CRITICAL: "Potential injury/hazard; area must be made safe first.",
                      Urgency.PRODUCTION_STOPPING: "Production is stopped or at risk.",
                      Urgency.ROUTINE: "No immediate production impact."}[decision.urgency]
            conf, source = None, f"Rules only ({fallback_reason or 'AI unavailable'})"
        extras = " ".join(x for x in [decision.note, *notes, warning] if x)
        return TriageProposal(
            work_order_id=order["work_order_id"], machine_name=order["machine_name"],
            machine_type=order.get("machine_type") or "", location=order.get("location") or "",
            description=text, urgency=decision.urgency, safety_flag=decision.safety_flag,
            recommended_crew=crew, reasoning=(reasoning + " " + extras).strip(),
            production_impact=impact, confidence=conf, safety_keywords=decision.safety_keywords,
            triage_source=source, crew_unavailable_warning=warning)

    def _triage_one(self, order: dict, crew_info: list[dict], availability: dict[str, str]) -> TriageProposal:
        try:
            out = self.analyse_with_llm(order, crew_info) if self.llm is not None else None
            reason = None if out else "no API key"
        except Exception as exc:  # network, auth, bad JSON, validation... never leak details/secrets
            out, reason = None, f"AI error: {type(exc).__name__}"
            if isinstance(exc, ValidationError):
                reason = "AI output failed validation"
        return self.build_proposal(order, out, availability, reason)

    # ---- the triage phase: read-only with respect to assignments ------------------
    def triage(self, only_untriaged: bool = True, persist: bool = True,
               progress: Callable[[int, int], None] | None = None) -> list[TriageProposal]:
        """Observe -> analyse -> propose. NEVER calls assign_work_order."""
        queue = self.fetch_queue(only_untriaged)
        crew_info = crew_router.list_crews(self.db_path)
        availability = {c["crew_name"]: c["availability"] for c in crew_info}
        done = 0
        proposals: list[TriageProposal] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            for p in pool.map(lambda o: self._triage_one(o, crew_info, availability), queue):
                proposals.append(p)
                done += 1
                if progress:
                    progress(done, len(queue))
        if persist:
            for p in proposals:   # saves proposal columns only; cannot assign
                work_order_service.save_proposal(p, self.db_path)
        return proposals

    # ---- the assignment phase: only after a human clicked Approve -------------------
    def assign_after_approval(self, work_order_id: str, crew: str, approved_by: str) -> dict:
        """Called by the dashboard when the human clicks Approve.

        1. record the human's explicit approval (backend-validated, single-use)
        2. call the MCP write tool with that approval evidence
        3. the MCP server re-validates and writes inside a DB transaction
        The returned dict is the database-confirmed result.
        """
        approval = issue_approval(work_order_id, crew, approved_by, self.db_path)
        return self.mcp.assign_work_order(work_order_id, approval["crew_name"],
                                          approval["approval_reference"])
