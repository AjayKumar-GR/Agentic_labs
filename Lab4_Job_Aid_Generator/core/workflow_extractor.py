"""Workflow extraction: file/URL -> plain text lines -> structured Workflow.

Two stages:
  1. READ   - turn DOCX / PDF / TXT / URL into plain text lines.
  2. PARSE  - find steps and their notes, warnings, screens, inputs, decisions.

The parser is rule-based (no AI) on purpose. It gives us a trustworthy list of
"ground truth" steps that the AI output is later checked against.
Nothing is silently dropped: unrecognised lines are appended to the nearest
step or kept in the preamble / sections.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import requests
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from core.models import Step, Workflow, WorkflowError

SUPPORTED_EXTENSIONS = (".docx", ".pdf", ".txt")
MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024

# "Step 3: text", "Step 3. text", "3. text", "3) text", "3.1 text"
_STEP_PATTERNS = [
    # "Step 3: text", "Step 3. text", "Step 3 - text", "Step 3 text"
    re.compile(r"^\s*step\s*(?P<num>\d+(?:\.\d+)*)\s*[:.)\-–—]?\s+(?P<text>\S.*)$", re.I),
    # "3. text", "3) text", "3: text", "3 - text"
    re.compile(r"^\s*(?P<num>\d+)\s*[:.)\-–—]\s+(?P<text>\S.*)$"),
    # "3.1 text" (multi-level numbering)
    re.compile(r"^\s*(?P<num>\d+(?:\.\d+)+)\s+(?P<text>\S.*)$"),
]


class _StepMatcher:
    def match(self, line: str):
        for rx in _STEP_PATTERNS:
            m = rx.match(line)
            if m:
                return m
        return None


STEP_RE = _StepMatcher()
# "Step 3" alone (title on the following line)
STEP_ONLY_RE = re.compile(r"^\s*step\s*(?P<num>\d+(?:\.\d+)*)\s*[:.\-]?\s*$", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*(?:[-*•●▪]|\(?[a-z]\)|[a-z]\.)\s+(?P<text>.+)$")

LABELS = {
    "notes": re.compile(r"^\s*(?:notes?|tip)\s*[:\-]\s*(?P<t>.*)$", re.I),
    "warnings": re.compile(r"^\s*(?:warning|caution|important|alert)\s*[:\-]\s*(?P<t>.*)$", re.I),
    "screens": re.compile(r"^\s*(?:screens?|screenshot|display|screen description)\s*[:\-]\s*(?P<t>.*)$", re.I),
    "inputs": re.compile(r"^\s*(?:required inputs?|inputs?|user inputs?|enter|required data)\s*[:\-]\s*(?P<t>.*)$", re.I),
    "decisions": re.compile(r"^\s*(?:decision(?: point)?|if)\s*[:\-,]?\s+(?P<t>.*)$", re.I),
}

SECTION_HEADINGS = {
    "purpose": r"purpose|overview|objective|introduction|scope",
    "audience": r"audience|intended audience|who should use this",
    "prerequisites": r"prerequisites?|before you begin|requirements|pre-?conditions",
    "troubleshooting": r"troubleshooting|common issues|common problems|problems and solutions|faq",
    "tips": r"tips|best practices|helpful hints",
    "references": r"references|related documents|related links",
}
STEPS_HEADING_RE = re.compile(r"^\s*(?:steps|procedure|workflow steps|workflow|instructions|step-by-step(?: procedure)?)\s*:?\s*$", re.I)
SECTION_RE = {k: re.compile(rf"^\s*(?:{v})\s*:?\s*$", re.I) for k, v in SECTION_HEADINGS.items()}


# --------------------------------------------------------------------------
# Stage 1: reading
# --------------------------------------------------------------------------
def read_txt(data: bytes) -> list[str]:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            continue
    else:  # pragma: no cover - latin-1 never fails
        raise WorkflowError("Could not decode the text file.")
    return text.splitlines()


def read_pdf(data: bytes) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise WorkflowError("The PDF is password-protected and cannot be read.")
        lines: list[str] = []
        for page in reader.pages:
            lines.extend((page.extract_text() or "").splitlines())
    except WorkflowError:
        raise
    except Exception as exc:
        raise WorkflowError(f"The PDF could not be read ({exc.__class__.__name__}: {exc}).") from exc
    if not any(l.strip() for l in lines):
        raise WorkflowError("The PDF contains no extractable text (it may be a scanned image).")
    return lines


def _iter_docx_blocks(doc):
    """Yield paragraphs and tables in true document order."""
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, doc)
        elif child.tag.endswith("}tbl"):
            yield Table(child, doc)


def _table_lines(table: Table) -> list[str]:
    rows = [[c.text.strip().replace("\n", " ") for c in r.cells] for r in table.rows]
    if not rows:
        return []
    header = [h.lower() for h in rows[0]]
    step_col = next((i for i, h in enumerate(header) if h.startswith("step") or h in ("#", "no", "no.")), None)
    if step_col is None:  # ordinary table: keep every row as text
        return [" | ".join(r) for r in rows if any(r)]
    # step table: first column = number, other columns become labelled lines
    action_col = next((i for i, h in enumerate(header) if h in ("action", "instruction", "instructions", "description", "task")), None)
    lines: list[str] = []
    label_for = {"note": "Note", "notes": "Note", "warning": "Warning", "warnings": "Warning",
                 "screen": "Screen", "input": "Input", "inputs": "Input", "decision": "Decision",
                 "required input": "Input", "required inputs": "Input"}
    for r in rows[1:]:
        num = re.sub(r"(?i)^step\s*", "", r[step_col]).strip().rstrip(".:)")
        if not num:
            continue
        action = r[action_col] if action_col is not None else ""
        lines.append(f"Step {num}: {action}".rstrip(": ") if action else f"Step {num}")
        for i, cell in enumerate(r):
            if i in (step_col, action_col) or not cell:
                continue
            label = label_for.get(header[i])
            lines.append(f"{label}: {cell}" if label else f"{rows[0][i]}: {cell}")
    return lines


def read_docx(data: bytes) -> list[str]:
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise WorkflowError(f"The Word file could not be opened ({exc.__class__.__name__}). Is it a valid .docx?") from exc
    lines: list[str] = []
    counter = 0
    for block in _iter_docx_blocks(doc):
        if isinstance(block, Table):
            lines.extend(_table_lines(block))
            counter = 0
            continue
        text = block.text.strip()
        style = (block.style.name if block.style is not None else "") or ""
        if not text:
            continue
        if style.lower().startswith("list number") and not STEP_RE.match(text):
            counter += 1   # Word auto-numbering is not stored as text, so rebuild it
            lines.append(f"{counter}. {text}")
        else:
            if not style.lower().startswith("list number"):
                counter = 0
            lines.append(text)
    if not lines:
        raise WorkflowError("The Word file contains no text.")
    return lines


def _html_to_lines(html: str) -> list[str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "noscript"]):
        tag.decompose()
    for ol in soup.find_all("ol"):           # keep numbering of ordered lists
        for i, li in enumerate(ol.find_all("li", recursive=False), 1):
            text = li.get_text(" ", strip=True)
            li.clear()
            li.append(f"{i}. {text}")
    return [l.strip() for l in soup.get_text("\n").splitlines() if l.strip()]


def download(url: str) -> tuple[bytes, str, str]:
    """Download a URL. Returns (bytes, content_type, filename)."""
    if not re.match(r"^https?://", url.strip(), re.I):
        raise WorkflowError("Only http:// and https:// links are supported.")
    try:
        resp = requests.get(url.strip(), timeout=20, stream=True,
                            headers={"User-Agent": "JobAidGenerator/1.0"})
        resp.raise_for_status()
        data = resp.raw.read(MAX_DOWNLOAD_BYTES + 1, decode_content=True)
    except requests.RequestException as exc:
        raise WorkflowError(f"Could not download the link: {exc}") from exc
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise WorkflowError("The linked file is larger than 15 MB.")
    name = Path(url.split("?")[0]).name or "download"
    return data, resp.headers.get("Content-Type", "").lower(), name


def read_source(data: bytes, filename: str, content_type: str = "") -> list[str]:
    """Pick the right reader from the file name (or content type for URLs)."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf" or "application/pdf" in content_type:
        return read_pdf(data)
    if ext == ".docx" or "wordprocessingml" in content_type:
        return read_docx(data)
    if ext == ".txt" or content_type.startswith("text/plain"):
        return read_txt(data)
    if "html" in content_type or ext in (".html", ".htm"):
        return _html_to_lines(data.decode("utf-8", errors="replace"))
    raise WorkflowError(
        f"Unsupported file type '{ext or content_type or 'unknown'}'. Supported: DOCX, PDF, TXT or a web page link."
    )


# --------------------------------------------------------------------------
# Stage 2: parsing
# --------------------------------------------------------------------------
def _clean(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _classify_label(line: str):
    for key, rx in LABELS.items():
        m = rx.match(line)
        if m:
            if key == "decisions" and not re.match(r"^\s*decision", line, re.I):
                return key, _clean(line)         # "If the details do not match..." keeps its "If"
            return key, _clean(m.group("t"))
    return None, None


def parse_workflow(lines: list[str], source_name: str = "") -> Workflow:
    """Turn plain lines into a Workflow. Raises WorkflowError if no steps exist."""
    lines = [l.rstrip() for l in lines]
    raw_text = "\n".join(lines)

    title = ""
    preamble: list[str] = []
    sections: dict[str, list[str]] = {}
    steps: list[Step] = []

    current: Step | None = None
    last_field: str | None = None          # which list of the step a continuation line belongs to
    section: str | None = None             # current named section outside steps
    pending_step_num: str | None = None

    def start_step(num: str, text: str):
        nonlocal current, last_field, section
        current = Step(number=num, instruction=_clean(text))
        steps.append(current)
        last_field = "instruction"
        section = None

    for raw in lines:
        line = _clean(raw)
        if not line:
            continue

        if pending_step_num is not None:               # "Step 3" followed by its title line
            start_step(pending_step_num, line)
            pending_step_num = None
            continue

        m_only = STEP_ONLY_RE.match(line)
        if m_only:
            pending_step_num = m_only.group("num")
            continue

        # "Steps:" / "Procedure:" simply ends any open section before the numbered steps.
        if STEPS_HEADING_RE.match(line):
            section, current, last_field = None, None, None
            continue

        # A named section heading ("Troubleshooting:") ends the current step.
        sec_key = next((k for k, rx in SECTION_RE.items() if rx.match(line)), None)
        if sec_key:
            section = sec_key
            sections.setdefault(sec_key, [])
            current = None
            last_field = None
            continue

        m_step = STEP_RE.match(line)
        # "3. text" inside a section such as Troubleshooting stays in that section
        explicit = bool(re.match(r"^\s*step\s*\d", line, re.I))
        in_list_section = section in ("troubleshooting", "tips", "references", "prerequisites") and current is None
        if m_step and (explicit or not in_list_section):
            start_step(m_step.group("num"), m_step.group("text"))
            continue

        if current is not None:
            key, text = _classify_label(line)
            if key:
                getattr(current, key).append(text)
                last_field = key
                continue
            m_b = BULLET_RE.match(line)
            text = _clean(m_b.group("text")) if m_b else line
            # continuation / sub-item: attach so that nothing is lost
            if last_field == "instruction" or last_field is None:
                current.instruction += (" • " if m_b else " ") + text
            else:
                lst = getattr(current, last_field)
                if m_b:
                    lst.append(text)
                elif lst:
                    lst[-1] += " " + text
                else:
                    lst.append(text)
            continue

        # before the first step, or inside a named section after the steps
        if section:
            m_b = BULLET_RE.match(line)
            sections[section].append(_clean(m_b.group("text")) if m_b else line)
        elif not steps:
            if not title:
                title = line
            else:
                preamble.append(line)
        else:
            sections.setdefault("other", []).append(line)

    if pending_step_num is not None:
        start_step(pending_step_num, "(no description in source)")

    if not steps:
        raise WorkflowError(
            "No workflow steps were found. Steps must be numbered, for example "
            "'Step 1: ...' or '1. ...'."
        )

    wf = Workflow(title=title or Path(source_name).stem or "Workflow", steps=steps,
                  source_name=source_name, preamble=preamble, sections=sections, raw_text=raw_text)
    wf.warnings = check_numbering(steps)
    return wf


def check_numbering(steps: list[Step]) -> list[str]:
    """Report duplicate or non-sequential top-level step numbers."""
    issues: list[str] = []
    seen: set[str] = set()
    expected = 1
    for s in steps:
        if s.number in seen:
            issues.append(f"Duplicate step number {s.number} in the source.")
        seen.add(s.number)
        if "." not in s.number:
            n = int(s.number)
            if n != expected:
                issues.append(f"Step numbering jumps: expected {expected} but found {n}.")
            expected = n + 1
    return issues


# --------------------------------------------------------------------------
# Public entry points
# --------------------------------------------------------------------------
def extract_workflow_from_bytes(data: bytes, filename: str, content_type: str = "") -> Workflow:
    if not data:
        raise WorkflowError("The workflow file is empty.")
    return parse_workflow(read_source(data, filename, content_type), source_name=filename)


def extract_workflow_from_path(path: str | Path) -> Workflow:
    p = Path(path)
    if not p.exists():
        raise WorkflowError(f"File not found: {p}")
    return extract_workflow_from_bytes(p.read_bytes(), p.name)


def extract_workflow_from_url(url: str) -> Workflow:
    data, ctype, name = download(url)
    return extract_workflow_from_bytes(data, name, ctype)
