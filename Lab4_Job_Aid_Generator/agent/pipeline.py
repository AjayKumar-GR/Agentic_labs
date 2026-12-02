"""End-to-end pipeline: workflow + template -> validated DOCX and PDF.

    agent.run()  ->  generate_docx() + generate_pdf()  ->  validate both files
                          ^                                        |
                          +------ repair & regenerate once <-------+  (if a check failed)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from agent.document_agent import AgentResult, DocumentAgent
from core.document_generator import generate_docx, generate_pdf
from core.document_validator import (ValidationResult, validate_content, validate_docx,
                                     validate_pdf, validate_workflow)
from core.models import TemplateInfo, Workflow

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


@dataclass
class PipelineResult:
    content: dict
    docx_path: Path
    pdf_path: Path
    validation: ValidationResult
    agent: AgentResult
    placement: dict = field(default_factory=dict)
    log: list[str] = field(default_factory=list)

    @property
    def all_steps_confirmed(self) -> bool:
        """True ONLY when every validation check passed."""
        return self.validation.ok and not self.validation.missing_steps


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:50] or "document"


def run_pipeline(workflow: Workflow, doc_type: str, template: TemplateInfo,
                 agent: DocumentAgent | None = None, out_dir: str | Path | None = None,
                 progress: Callable[[str], None] | None = None) -> PipelineResult:
    agent = agent or DocumentAgent()
    out_dir = Path(out_dir or OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    log: list[str] = []

    def say(msg: str):
        log.append(msg)
        if progress:
            progress(msg)

    ar = agent.run(workflow, doc_type, template, progress=say)
    content = ar.content

    base = f"{_slug(workflow.title)[:35]}_{_slug(doc_type)}_{_slug(template.name)[:20]}_{datetime.now():%Y%m%d_%H%M%S}"
    docx_path, pdf_path = out_dir / f"{base}.docx", out_dir / f"{base}.pdf"

    def build_and_validate(content: dict):
        say("GENERATE FILES: filling the agency template (Word) and drawing the PDF...")
        placement = generate_docx(content, template.path, doc_type, docx_path, template, workflow.source_name)
        generate_pdf(content, template, doc_type, pdf_path, workflow.source_name)
        say("VALIDATE FILES: reopening the saved Word and PDF files and checking every step...")
        res = validate_workflow(workflow)
        res.merge(validate_content(workflow, content))
        res.merge(validate_docx(docx_path, workflow, template))
        res.merge(validate_pdf(pdf_path, workflow, template))
        return placement, res

    placement, validation = build_and_validate(content)

    if not validation.ok and (validation.missing_steps or validation.weak_steps):
        say("CORRECT: file validation found missing/altered steps - restoring them from the source and regenerating once.")
        content, repaired = agent._repair(workflow, content, validation)
        ar.content = content
        ar.repaired_steps = sorted(set(ar.repaired_steps) | set(repaired))
        placement, validation = build_and_validate(content)

    say("DONE: " + ("all validation checks passed." if validation.ok else "validation reported problems - see the report."))
    return PipelineResult(content=content, docx_path=docx_path, pdf_path=pdf_path,
                          validation=validation, agent=ar, placement=placement, log=log)
