"""Shared data structures used by every module.

Keeping them in one small file means the extractor, agent, generator and
validator all agree on what a "step" or a "workflow" looks like.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


class WorkflowError(Exception):
    """Raised when a workflow source cannot be read or contains no steps."""


class TemplateError(Exception):
    """Raised when a template cannot be loaded or is not a valid .docx."""


@dataclass
class Step:
    """One step of the tested workflow, exactly as found in the source."""

    number: str                      # "1", "2", "3.1" ... the label used in the source
    instruction: str                 # the main instruction text
    screens: list[str] = field(default_factory=list)
    inputs: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        """Short title = first sentence of the instruction (max ~80 chars)."""
        first = self.instruction.split(". ")[0].strip().rstrip(".")
        return first if len(first) <= 80 else first[:77].rstrip() + "..."

    def all_text(self) -> str:
        parts = [self.instruction, *self.screens, *self.inputs,
                 *self.decisions, *self.notes, *self.warnings]
        return " ".join(parts)


@dataclass
class Workflow:
    """The whole tested workflow after extraction."""

    title: str
    steps: list[Step]
    source_name: str = ""
    preamble: list[str] = field(default_factory=list)          # text before Step 1
    sections: dict[str, list[str]] = field(default_factory=dict)  # Purpose, Prerequisites, Troubleshooting ...
    raw_text: str = ""
    warnings: list[str] = field(default_factory=list)          # extraction warnings (gaps, duplicates)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TemplateInfo:
    """What we learned by inspecting an agency template."""

    name: str
    path: str
    fictional: bool = False
    description: str = ""
    placeholders: dict[str, int] = field(default_factory=dict)     # e.g. {"STEPS": 1}
    headings: list[str] = field(default_factory=list)
    section_headings: dict[str, str] = field(default_factory=dict)  # section key -> heading text
    required_sections: list[str] = field(default_factory=list)     # section keys this template provides
    has_header: bool = False
    has_footer: bool = False
    image_count: int = 0
    table_count: int = 0
    accent_color: str = "1F3864"                                   # hex, used for the PDF
    organization: str = ""
