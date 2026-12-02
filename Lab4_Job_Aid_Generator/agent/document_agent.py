"""The document generation agent.

An "agent" is more than one prompt. This one runs a small LOOP:

    PLAN      read the workflow, note how many steps must appear
    GENERATE  ask Claude for structured content (through the submit_document tool)
    CHECK     validate the content against the rule-based source steps
    CORRECT   if steps are missing/changed, tell Claude exactly what is wrong and retry
    REPAIR    last resort: restore any still-bad step verbatim from the source
    REPORT    return the content plus a log of everything that happened

Without an API key it runs in OFFLINE mode: same loop, but GENERATE is a plain
Python function that formats the source (no AI writing). The UI labels this clearly.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.document_validator import ValidationResult, validate_content
from core.models import TemplateInfo, Workflow

INSTRUCTIONS_PATH = Path(__file__).with_name("instructions.md")
DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_SOURCE_CHARS = 60_000
TOOL_NAME = "submit_document"

_STR_LIST = {"type": "array", "items": {"type": "string"}}
TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": "Submit the finished structured document content.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "purpose": {"type": "string"},
            "audience": {"type": "string"},
            "prerequisites": _STR_LIST,
            "learning_objectives": _STR_LIST,
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "number": {"type": "string", "description": "Exactly the source step label"},
                        "title": {"type": "string"},
                        "instruction": {"type": "string"},
                        "screens": _STR_LIST,
                        "inputs": _STR_LIST,
                        "decisions": _STR_LIST,
                        "notes": _STR_LIST,
                        "warnings": _STR_LIST,
                    },
                    "required": ["number", "title", "instruction"],
                },
            },
            "troubleshooting": {
                "type": "array",
                "items": {"type": "object",
                          "properties": {"issue": {"type": "string"}, "resolution": {"type": "string"}},
                          "required": ["issue", "resolution"]},
            },
            "tips": _STR_LIST,
            "missing_information": _STR_LIST,
        },
        "required": ["title", "purpose", "audience", "steps"],
    },
}


class AgentError(Exception):
    """Raised for API / configuration problems the user should see."""


@dataclass
class AgentResult:
    content: dict
    mode: str                                   # "ai" or "offline"
    log: list[str] = field(default_factory=list)
    validation: ValidationResult | None = None
    corrections: int = 0                        # AI retry rounds used
    repaired_steps: list[str] = field(default_factory=list)   # restored verbatim from the source


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def _list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    return [str(x) for x in v if str(x).strip()]


def normalize_content(raw: dict) -> dict:
    """Make sure every expected key exists with the right type."""
    steps = []
    for s in raw.get("steps") or []:
        if not isinstance(s, dict):
            continue
        steps.append({
            "number": str(s.get("number", "")).strip(),
            "title": str(s.get("title", "") or "").strip(),
            "instruction": str(s.get("instruction", "") or "").strip(),
            **{k: _list(s.get(k)) for k in ("screens", "inputs", "decisions", "notes", "warnings")},
        })
    trouble = []
    for t in raw.get("troubleshooting") or []:
        if isinstance(t, dict):
            trouble.append({"issue": str(t.get("issue", "")), "resolution": str(t.get("resolution", ""))})
        elif str(t).strip():
            trouble.append(str(t))
    return {
        "title": str(raw.get("title", "") or "").strip(),
        "purpose": str(raw.get("purpose", "") or "").strip(),
        "audience": str(raw.get("audience", "") or "").strip(),
        "prerequisites": _list(raw.get("prerequisites")),
        "learning_objectives": _list(raw.get("learning_objectives")),
        "steps": steps,
        "troubleshooting": trouble,
        "tips": _list(raw.get("tips")),
        "missing_information": _list(raw.get("missing_information")),
    }


def source_step_dict(step) -> dict:
    """A step exactly as in the source (used for offline mode and for repairs)."""
    return {"number": step.number, "title": step.title, "instruction": step.instruction,
            "screens": list(step.screens), "inputs": list(step.inputs), "decisions": list(step.decisions),
            "notes": list(step.notes), "warnings": list(step.warnings)}


def _split_issue(line: str):
    m = re.split(r"\s*(?::|–|—| - |→|->)\s*", line, maxsplit=1)
    return {"issue": m[0], "resolution": m[1]} if len(m) == 2 and m[1] else line


# ----------------------------------------------------------------------
# the agent
# ----------------------------------------------------------------------
class DocumentAgent:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 client=None, max_corrections: int = 2, use_ai: bool = True):
        self.api_key = api_key if api_key is not None else os.getenv("ANTHROPIC_API_KEY", "")
        self.model = model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL
        self.client = client
        self.max_corrections = max_corrections
        self.use_ai = use_ai and bool(client or self.api_key.strip())

    @property
    def mode(self) -> str:
        return "ai" if self.use_ai else "offline"

    # ---- main loop -----------------------------------------------------
    def run(self, workflow: Workflow, doc_type: str, template: TemplateInfo,
            progress: Callable[[str], None] | None = None) -> AgentResult:
        log: list[str] = []

        def say(msg: str):
            log.append(msg)
            if progress:
                progress(msg)

        n = len(workflow.steps)
        say(f"PLAN: read '{workflow.title}' - {n} source step(s) must appear in the output.")
        say(f"Mode: {'AI (' + self.model + ')' if self.use_ai else 'OFFLINE (no API key - content is formatted from the source, not AI-written)'}.")

        if self.use_ai:
            say("GENERATE: asking Claude to write the structured document...")
            messages = [{"role": "user", "content": self._build_prompt(workflow, doc_type, template)}]
            content, assistant_msg, tool_id = self._call_claude(messages)
        else:
            say("GENERATE: formatting the extracted workflow into the document structure...")
            content = self._offline_content(workflow, doc_type)
            assistant_msg = tool_id = None

        result = validate_content(workflow, content)
        corrections = 0
        while self.use_ai and not result.ok and corrections < self.max_corrections:
            corrections += 1
            say(f"CHECK: validator found problems -> asking Claude to correct them (round {corrections}).")
            for c in result.failures:
                say(f"   - {c.name}: {c.detail}")
            messages += [
                {"role": "assistant", "content": assistant_msg},
                {"role": "user", "content": [{
                    "type": "tool_result", "tool_use_id": tool_id, "is_error": True,
                    "content": "The validator rejected your document:\n" + result.problems_text() +
                               "\n\nFix these problems and call submit_document again with the COMPLETE document. "
                               "Keep every source step, in order, with its notes/warnings/inputs/screens/decisions "
                               "and the source wording of operational details."}]},
            ]
            content, assistant_msg, tool_id = self._call_claude(messages)
            result = validate_content(workflow, content)

        repaired: list[str] = []
        if not result.ok:
            content, repaired = self._repair(workflow, content, result)
            if repaired:
                say("REPAIR: restored from the source text exactly: step " + ", ".join(repaired) + ".")
            result = validate_content(workflow, content)

        if result.ok:
            say(f"CHECK: content validation passed - all {n} steps present, in order, details intact.")
        else:
            say("CHECK: content validation still reports problems:")
            for c in result.failures:
                say(f"   - {c.name}: {c.detail}")
        return AgentResult(content=content, mode=self.mode, log=log, validation=result,
                           corrections=corrections, repaired_steps=repaired)

    # ---- AI pieces -----------------------------------------------------
    def _get_client(self):
        if self.client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover
                raise AgentError("The 'anthropic' package is not installed. Run: python -m pip install -r requirements.txt") from exc
            self.client = anthropic.Anthropic(api_key=self.api_key, max_retries=2, timeout=300.0)
        return self.client

    def _build_prompt(self, wf: Workflow, doc_type: str, template: TemplateInfo) -> str:
        steps = [source_step_dict(s) for s in wf.steps]
        extras = {k: v for k, v in wf.sections.items() if v}
        raw = wf.raw_text[:MAX_SOURCE_CHARS]
        return (
            f"Document type requested: {doc_type}\n"
            f"Template: {template.name}\n"
            f"Template sections (in order): {', '.join(template.required_sections) or 'none detected'}\n"
            f"Number of source steps: {len(steps)}  (your output must contain exactly {len(steps)} steps, "
            f"numbered {', '.join(s['number'] for s in steps)})\n\n"
            f"=== Extracted workflow title ===\n{wf.title}\n\n"
            f"=== Text before step 1 ===\n{json.dumps(wf.preamble, ensure_ascii=False)}\n\n"
            f"=== Named sections in the source (purpose, prerequisites, troubleshooting, tips ...) ===\n"
            f"{json.dumps(extras, ensure_ascii=False, indent=1)}\n\n"
            f"=== Extracted steps (ground truth) ===\n{json.dumps(steps, ensure_ascii=False, indent=1)}\n\n"
            f"=== Full source text ===\n{raw}\n\n"
            f"Create the {doc_type} now by calling {TOOL_NAME}."
        )

    def _call_claude(self, messages: list[dict]):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise AgentError("The 'anthropic' package is not installed.") from exc
        client = self._get_client()
        system = INSTRUCTIONS_PATH.read_text(encoding="utf-8")
        try:
            resp = client.messages.create(
                model=self.model, max_tokens=16000, system=system, messages=messages,
                tools=[TOOL_SCHEMA], tool_choice={"type": "auto"},  # claude-sonnet-5-5 rejects forced tool_choice ("tool"/"any")
            )
        except anthropic.AuthenticationError as exc:
            raise AgentError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY in your .env file.") from exc
        except anthropic.NotFoundError as exc:
            raise AgentError(f"Model '{self.model}' was not found. Check ANTHROPIC_MODEL in your .env file.") from exc
        except anthropic.RateLimitError as exc:
            raise AgentError("Anthropic rate limit reached. Wait a minute and try again.") from exc
        except anthropic.APIConnectionError as exc:
            raise AgentError("Could not reach the Anthropic API. Check your internet connection.") from exc
        except anthropic.APIStatusError as exc:
            raise AgentError(f"The Anthropic API returned an error ({exc.status_code}): {exc.message}") from exc
        block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use" and b.name == TOOL_NAME), None)
        if block is None:
            raise AgentError("The model did not return structured content. Please try again.")
        if getattr(resp, "stop_reason", "") == "max_tokens":
            raise AgentError("The model's answer was cut off (workflow too long). Try a shorter workflow.")
        return normalize_content(block.input), resp.content, block.id

    # ---- offline pieces ------------------------------------------------
    def _offline_content(self, wf: Workflow, doc_type: str) -> dict:
        sec = wf.sections
        missing: list[str] = []
        purpose = " ".join(sec.get("purpose", []))
        if not purpose:
            purpose = f"This {doc_type.lower()} describes the tested workflow: {wf.title}."
            missing.append("The source workflow does not state a purpose; the purpose shown was derived from the title only.")
        audience = " ".join(sec.get("audience", []))
        if not audience:
            audience = "Counter staff"
            missing.append("The source workflow does not state an audience; 'Counter staff' is the intended audience of this tool.")
        steps = [source_step_dict(s) for s in wf.steps]
        return normalize_content({
            "title": wf.title,
            "purpose": purpose,
            "audience": audience,
            "prerequisites": sec.get("prerequisites", []),
            "learning_objectives": [f"Complete step {s['number']}: {s['title']}" for s in steps] if doc_type == "Training Document" else [],
            "steps": steps,
            "troubleshooting": [_split_issue(l) for l in sec.get("troubleshooting", [])],
            "tips": sec.get("tips", []),
            "missing_information": missing,
        })

    # ---- last-resort repair -------------------------------------------
    def _repair(self, wf: Workflow, content: dict, result: ValidationResult):
        """Rebuild the step list in source order; use the source version for any bad step."""
        by_num: dict[str, dict] = {}
        for s in content.get("steps", []):
            by_num.setdefault(s["number"], s)
        bad = set(result.missing_steps) | set(result.weak_steps)
        repaired, steps = [], []
        for src in wf.steps:
            if src.number in bad or src.number not in by_num:
                steps.append(source_step_dict(src))
                repaired.append(src.number)
            else:
                steps.append(by_num[src.number])
        fixed = dict(content, steps=steps)
        if repaired:
            fixed["missing_information"] = list(content.get("missing_information", [])) + [
                f"Step {n} is shown exactly as written in the source because the generated text did not preserve all of its details."
                for n in repaired]
        return fixed, repaired
