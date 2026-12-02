"""Validation: proves (or disproves) that every source step made it into the output.

The SOURCE workflow (parsed by rule-based code, not by the AI) is the ground truth.
We compare the AI's content, the saved DOCX and the saved PDF against it.

How "included" is decided for a step:
  1. its marker  "Step N:"  exists in the output,
  2. markers appear in the same order as the source,
  3. the important words of the source instruction / notes / warnings / inputs /
     screens / decisions appear inside THAT step's part of the output
     (so the AI may re-word, but may not drop or change the substance),
  4. negations survive: "Do not edit" must not become "Edit", or the reverse.
     Key words alone cannot see this, so it is checked separately.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from core.document_generator import DEFAULT_HEADINGS
from core.models import TemplateInfo, Workflow

COVERAGE_THRESHOLD = 0.6
DETAIL_KEYS = ("screens", "inputs", "decisions", "notes", "warnings")

STOPWORDS = set("""
that this with from have will your their there then than when what which into onto over also each
only should must does done been being were they them these those about after before while where
here such some most other another page screen select click choose press
""".split())

NEGATION_RE = re.compile(r"\b(?:not|no|never|cannot|without|none|nothing|neither|nor)\b|\b\w+n't\b")
SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?;])\s+|\s+•\s+")
FILLER_WORDS = set("a an and are be do does in is it its of on that the this to".split())


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class ValidationResult:
    checks: list[Check] = field(default_factory=list)
    missing_steps: list[str] = field(default_factory=list)      # step numbers absent from the output
    weak_steps: list[str] = field(default_factory=list)         # present but details missing

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append(Check(name, passed, detail))

    @property
    def ok(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    def merge(self, other: "ValidationResult") -> "ValidationResult":
        self.checks += other.checks
        self.missing_steps += [s for s in other.missing_steps if s not in self.missing_steps]
        self.weak_steps += [s for s in other.weak_steps if s not in self.weak_steps]
        return self

    def problems_text(self) -> str:
        return "\n".join(f"- {c.name}: {c.detail}" for c in self.failures)


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def key_words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'\-/]*", text.lower())
    return {w.strip("'-/") for w in words if (len(w) >= 4 and w not in STOPWORDS) or w.isdigit()}


def coverage(source: str, output: str) -> float:
    """Share (0-1) of the source's key words that also occur in the output."""
    src = key_words(source)
    if not src:
        return 1.0
    out = key_words(output)
    return len(src & out) / len(src)


def _normalize(text: str) -> str:
    return " ".join(str(text).replace("’", "'").split()).lower()


def count_negations(text: str) -> int:
    return len(NEGATION_RE.findall(_normalize(text)))


def _statements(items: list[str]) -> list[tuple[str, bool, set[str]]]:
    """Split texts into (sentence, is_negated, words other than the negation)."""
    result = []
    for item in items:
        for sentence in SENTENCE_BREAK_RE.split(_normalize(item)):
            if not sentence:
                continue
            words = set(re.findall(r"[a-z0-9]+(?:'[a-z]+)?", sentence))
            words = {w for w in words if w not in FILLER_WORDS and not NEGATION_RE.search(w)}
            result.append((sentence, bool(NEGATION_RE.search(sentence)), words))
    return result


def _overlaps(words: set[str], other: set[str]) -> bool:
    return len(words & other) >= COVERAGE_THRESHOLD * len(words)


def negation_changes(source: list[str], output: list[str], headings: list[str]) -> list[str]:
    """Sentences whose meaning was flipped by dropping or adding a negation.

    ``headings`` are short step titles: they may carry a negation over from the
    source, and are also checked for contradicting it.
    """
    src = _statements(source)
    out = _statements(output + headings)
    changed = []
    # dropped: a "do not ..." sentence has no negated counterpart in the output
    for sentence, negated, words in src:
        if negated and not any(o_neg and _overlaps(words, o_words) for _, o_neg, o_words in out):
            changed.append(sentence)
    # flipped: an output sentence says the same thing as the source, with the opposite sense
    for sentence, negated, words in out:
        same = {s_neg for _, s_neg, s_words in src
                if words and s_words and _overlaps(words, s_words) and _overlaps(s_words, words)}
        if same and negated not in same:
            changed.append(sentence)
    return list(dict.fromkeys(changed))


def _marker_regex(number: str) -> re.Pattern:
    return re.compile(rf"(?mi)^[ \t]*step\s+{re.escape(number)}\s*:")


def segment_steps(text: str, numbers: list[str], heading_texts: list[str]) -> tuple[dict[str, str], list[str]]:
    """Cut the output text into per-step segments.

    Returns ({number: segment_text}, [numbers that were found, in output order]).
    """
    positions: dict[str, int] = {}
    for n in numbers:
        m = _marker_regex(n).search(text)
        if m:
            positions[n] = m.start()
    found_in_order = sorted(positions, key=lambda n: positions[n])

    # where the step list ends: first section heading line after the last marker
    last_start = max(positions.values()) if positions else 0
    end_of_steps = len(text)
    for h in heading_texts:
        for m in re.finditer(rf"(?mi)^[ \t]*{re.escape(h)}[ \t]*$", text):
            if m.start() > last_start:
                end_of_steps = min(end_of_steps, m.start())
    starts = sorted(positions.values())
    segments: dict[str, str] = {}
    for n, pos in positions.items():
        later = [s for s in starts if s > pos]
        segments[n] = text[pos:(later[0] if later else end_of_steps)]
    return segments, found_in_order


def _check_steps_in_text(wf: Workflow, text: str, heading_texts: list[str], label: str) -> ValidationResult:
    res = ValidationResult()
    numbers = [s.number for s in wf.steps]
    segments, found_order = segment_steps(text, numbers, heading_texts)

    missing = [n for n in numbers if n not in segments]
    res.missing_steps = missing
    res.add(f"{label}: every source step is present",
            not missing,
            f"All {len(numbers)} steps found." if not missing else f"Missing step(s): {', '.join(missing)}")

    expected = [n for n in numbers if n in segments]
    res.add(f"{label}: step order matches the source", found_order == expected,
            "Order preserved." if found_order == expected else f"Found order {found_order}, expected {expected}")

    weak: list[str] = []
    problems: list[str] = []
    for s in wf.steps:
        seg = segments.get(s.number)
        if seg is None:
            continue
        low = [f"instruction ({coverage(s.instruction, seg):.0%})"] if coverage(s.instruction, seg) < COVERAGE_THRESHOLD else []
        for key in DETAIL_KEYS:
            for item in getattr(s, key):
                if coverage(item, seg) < COVERAGE_THRESHOLD:
                    low.append(f"{key[:-1]} '{item[:40]}...'")
        # Line and page breaks make sentences unreliable here, so only count negations.
        if count_negations(seg) < count_negations(s.all_text()):
            low.append("a negation such as 'not' or 'never' is missing")
        if low:
            weak.append(s.number)
            problems.append(f"Step {s.number}: " + "; ".join(low))
    res.weak_steps = weak
    res.add(f"{label}: step details (instruction, notes, warnings, inputs, screens, decisions) are intact",
            not weak, "All step details found." if not weak else " | ".join(problems))
    return res


def _heading_texts(template: TemplateInfo | None) -> list[str]:
    hs = list(DEFAULT_HEADINGS.values())
    if template:
        hs += list(template.section_headings.values()) + list(template.headings)
    return [h for h in dict.fromkeys(hs) if h]


# ----------------------------------------------------------------------
# 1. the source workflow
# ----------------------------------------------------------------------
def validate_workflow(wf: Workflow) -> ValidationResult:
    res = ValidationResult()
    res.add("Source workflow is readable", bool(wf.raw_text.strip()), f"{len(wf.raw_text)} characters read.")
    res.add("Workflow steps were extracted", len(wf.steps) > 0, f"{len(wf.steps)} step(s) extracted.")
    empty = [s.number for s in wf.steps if not s.instruction or s.instruction.startswith("(no description")]
    res.add("Every step has an instruction", not empty, "OK" if not empty else f"Step(s) without text: {', '.join(empty)}")
    res.add("Source step numbering is consistent", not wf.warnings, "OK" if not wf.warnings else " ".join(wf.warnings))
    return res


# ----------------------------------------------------------------------
# 2. the agent's structured content (before any file is written)
# ----------------------------------------------------------------------
def validate_content(wf: Workflow, content: dict) -> ValidationResult:
    res = ValidationResult()
    res.add("Content has a title", bool(str(content.get("title", "")).strip()), "")
    steps = content.get("steps") or []
    src_numbers = [s.number for s in wf.steps]
    out_numbers = [str(s.get("number", "")).strip() for s in steps]

    missing = [n for n in src_numbers if n not in out_numbers]
    res.missing_steps = missing
    res.add("Content: every source step is included", not missing,
            f"All {len(src_numbers)} steps included." if not missing else f"Missing step(s): {', '.join(missing)}")

    extra = [n for n in out_numbers if n not in src_numbers]
    res.add("Content: no steps that are not in the source", not extra,
            "OK" if not extra else f"Step(s) not in the source: {', '.join(extra)}")

    dup = sorted({n for n in out_numbers if out_numbers.count(n) > 1})
    res.add("Content: no duplicated steps", not dup, "OK" if not dup else f"Duplicated: {', '.join(dup)}")

    present = [n for n in out_numbers if n in src_numbers]
    expected = [n for n in src_numbers if n in present]
    res.add("Content: step order matches the source", present == expected,
            "Order preserved." if present == expected else f"Order is {present}, expected {expected}")

    by_num = {str(s.get("number", "")).strip(): s for s in steps}
    weak, problems = [], []
    for s in wf.steps:
        out = by_num.get(s.number)
        if out is None:
            continue
        seg = " ".join(str(out.get(k, "")) if not isinstance(out.get(k), list) else " ".join(map(str, out.get(k)))
                       for k in ("title", "instruction", *DETAIL_KEYS))
        low = []
        if coverage(s.instruction, seg) < COVERAGE_THRESHOLD:
            low.append(f"instruction ({coverage(s.instruction, seg):.0%} of key words)")
        for key in DETAIL_KEYS:
            for item in getattr(s, key):
                if coverage(item, seg) < COVERAGE_THRESHOLD:
                    low.append(f"{key[:-1]} '{item[:40]}...'")
        source_items = [s.instruction, *(item for key in DETAIL_KEYS for item in getattr(s, key))]
        output_items = [str(out.get("instruction", ""))]
        for key in DETAIL_KEYS:
            value = out.get(key) or []
            output_items += [value] if isinstance(value, str) else [str(v) for v in value]
        title = str(out.get("title", ""))
        headings = [] if title.endswith("...") else [title]    # a cut-off title may lose its "not"
        for sentence in negation_changes(source_items, output_items, headings):
            low.append(f"negation changed (keep 'not'/'never' exactly as in the source): '{sentence[:80]}'")
        if low:
            weak.append(s.number)
            problems.append(f"Step {s.number}: " + "; ".join(low))
    res.weak_steps = weak
    res.add("Content: step details are preserved", not weak,
            "All details preserved." if not weak else " | ".join(problems))
    return res


# ----------------------------------------------------------------------
# 3. the saved files
# ----------------------------------------------------------------------
def docx_text(path: str | Path) -> str:
    """All text of a .docx in reading order (body paragraphs and tables)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    lines: list[str] = []
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            lines.append(Paragraph(child, doc).text)
        elif child.tag.endswith("}tbl"):
            for row in Table(child, doc).rows:
                lines.append(" | ".join(c.text for c in row.cells))
    return "\n".join(lines)


def pdf_text(path: str | Path) -> str:
    reader = PdfReader(str(path))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def validate_docx(path: str | Path, wf: Workflow, template: TemplateInfo | None = None) -> ValidationResult:
    res = ValidationResult()
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        res.add("Word file exists and is not empty", False, f"{path} missing or empty")
        res.missing_steps = [s.number for s in wf.steps]
        return res
    try:
        text = docx_text(path)
    except Exception as exc:
        res.add("Word file opens correctly", False, f"{exc.__class__.__name__}: {exc}")
        res.missing_steps = [s.number for s in wf.steps]
        return res
    res.add("Word file opens correctly", True, f"{path.name} ({path.stat().st_size:,} bytes)")
    headings = _heading_texts(template)
    res.merge(_check_steps_in_text(wf, text, headings, "Word"))

    if template:
        missing = [h for k, h in template.section_headings.items()
                   if k in template.required_sections and not re.search(re.escape(h), text, re.I)]
        res.add("Word: required template sections are present", not missing,
                f"All {len(template.section_headings)} template sections present." if not missing
                else "Missing section heading(s): " + ", ".join(missing))
    leftover = sorted(set(re.findall(r"\{\{\s*[A-Z_]+\s*\}\}", text)))
    res.add("Word: no unfilled template fields", not leftover, "OK" if not leftover else ", ".join(leftover))
    return res


def validate_pdf(path: str | Path, wf: Workflow, template: TemplateInfo | None = None) -> ValidationResult:
    res = ValidationResult()
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        res.add("PDF file exists and is not empty", False, f"{path} missing or empty")
        res.missing_steps = [s.number for s in wf.steps]
        return res
    try:
        reader = PdfReader(str(path))
        pages = len(reader.pages)
        text = pdf_text(path)
    except Exception as exc:
        res.add("PDF file opens correctly", False, f"{exc.__class__.__name__}: {exc}")
        res.missing_steps = [s.number for s in wf.steps]
        return res
    res.add("PDF file opens correctly", pages > 0, f"{path.name}: {pages} page(s), {path.stat().st_size:,} bytes")
    # PDF text extraction can break lines differently, so collapse headings onto single lines
    res.merge(_check_steps_in_text(wf, text, _heading_texts(template), "PDF"))
    if template:
        missing = [h for k, h in template.section_headings.items()
                   if k in template.required_sections and not re.search(re.escape(h), text, re.I)]
        res.add("PDF: required template sections are present", not missing,
                "OK" if not missing else "Missing: " + ", ".join(missing))
    return res
