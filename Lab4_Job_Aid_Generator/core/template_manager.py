"""Template manager: find, load and inspect agency .docx templates.

A template tells us WHERE each part of the job aid goes. Two conventions are
understood (they can be mixed):

1. Placeholders - a paragraph containing only  {{PURPOSE}}, {{STEPS}} ...
   and inline fields such as {{TITLE}} or {{DATE}} (also in headers/footers/tables).
2. Headings - if there is no placeholder, a Heading whose text looks like
   "Purpose", "Procedure", "Troubleshooting" ... marks the section.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from core.models import TemplateError, TemplateInfo
from core.workflow_extractor import download

BASE_DIR = Path(__file__).resolve().parent.parent
APPROVED_DIR = BASE_DIR / "templates" / "approved_templates"
UPLOADED_DIR = BASE_DIR / "templates" / "uploaded"

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Z_]+)\s*\}\}")
INLINE_KEYS = ("TITLE", "DOC_TYPE", "DATE", "ORGANIZATION", "SOURCE_NAME")
SECTION_KEYS = ("PURPOSE", "AUDIENCE", "PREREQUISITES", "STEPS",
                "NOTES_WARNINGS", "TROUBLESHOOTING", "TIPS", "MISSING_INFO")

# Used when a template has no placeholder for a section (heading matching).
HEADING_KEYWORDS = {
    "PURPOSE": ("purpose", "overview", "objective", "introduction", "scope"),
    "AUDIENCE": ("audience", "who should use", "intended"),
    "PREREQUISITES": ("prerequisite", "before you begin", "before starting", "requirement", "materials",
                      "what you need", "need first", "get ready"),
    "STEPS": ("step", "procedure", "workflow", "instruction", "process"),
    "NOTES_WARNINGS": ("warning", "important", "caution", "key notes", "notes"),
    "TROUBLESHOOTING": ("troubleshoot", "common issue", "problem", "faq"),
    "TIPS": ("tip", "best practice", "hint"),
}


def is_heading(paragraph) -> bool:
    name = paragraph.style.name if paragraph.style is not None else ""
    return name.lower().startswith("heading") or name.lower() == "title"


def _is_heading_not_title(paragraph) -> bool:
    return is_heading(paragraph) and paragraph.style.name.lower() != "title"


def match_heading_key(text: str) -> str | None:
    low = text.lower()
    for key, words in HEADING_KEYWORDS.items():
        if any(w in low for w in words):
            return key
    return None


def block_placeholder_key(paragraph) -> str | None:
    """Return KEY if the paragraph consists only of {{KEY}} for a section key."""
    m = re.fullmatch(r"\s*\{\{\s*([A-Z_]+)\s*\}\}\s*", paragraph.text)
    return m.group(1) if m and m.group(1) in SECTION_KEYS else None


def _all_paragraphs(doc):
    """Body, table, header and footer paragraphs (used to find inline fields)."""
    for p in doc.paragraphs:
        yield p
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                yield from cell.paragraphs
    for sec in doc.sections:
        for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            if part is None:
                continue
            for p in part.paragraphs:
                yield p
            for t in part.tables:
                for row in t.rows:
                    for cell in row.cells:
                        yield from cell.paragraphs


def analyze_template(path: str | Path, name: str | None = None) -> TemplateInfo:
    """Open a .docx template and describe its structure."""
    path = Path(path)
    if path.suffix.lower() != ".docx":
        raise TemplateError("Templates must be Word .docx files.")
    try:
        doc = Document(str(path))
    except (PackageNotFoundError, KeyError, ValueError, OSError) as exc:
        raise TemplateError(f"'{path.name}' is not a valid Word (.docx) file.") from exc
    except Exception as exc:  # corrupt zip, bad XML ...
        raise TemplateError(f"'{path.name}' could not be opened as a Word template ({exc.__class__.__name__}).") from exc

    props = doc.core_properties
    info = TemplateInfo(
        name=name or props.title or path.stem,
        path=str(path),
        description=props.comments or "",
        fictional="fictional" in f"{props.keywords} {props.title} {path.stem}".lower(),
        organization=props.author or "",
    )

    # placeholders anywhere (counts)
    for p in _all_paragraphs(doc):
        for key in PLACEHOLDER_RE.findall(p.text):
            info.placeholders[key] = info.placeholders.get(key, 0) + 1

    # headings + section anchors (body only)
    block_keys = {block_placeholder_key(p) for p in doc.paragraphs} - {None}
    last_heading = ""
    found: dict[str, str] = {}          # section key -> heading text, in document order
    for p in doc.paragraphs:
        if _is_heading_not_title(p) and p.text.strip():
            last_heading = p.text.strip()
            info.headings.append(last_heading)
            key = match_heading_key(last_heading)
            if key and key not in block_keys and key not in found:
                found[key] = last_heading          # heading-matching (no placeholder for it)
        key = block_placeholder_key(p)
        if key and key not in found:
            found[key] = last_heading
    info.section_headings = {k: v for k, v in found.items() if v}
    info.required_sections = list(found)

    # structure facts
    for sec in doc.sections:
        if any(p.text.strip() for p in sec.header.paragraphs) or sec.header.tables:
            info.has_header = True
        if any(p.text.strip() for p in sec.footer.paragraphs) or sec.footer.tables:
            info.has_footer = True
        # page-number fields have no text but are still content
        if "fldChar" in sec.footer._element.xml or "fldSimple" in sec.footer._element.xml:
            info.has_footer = True
    info.table_count = len(doc.tables)
    info.image_count = len(doc.inline_shapes)
    for part in doc.part.package.iter_parts():       # logos in header/footer too
        if str(part.partname).startswith("/word/media/"):
            info.image_count = max(info.image_count, 1)

    try:  # accent colour for the PDF
        rgb = doc.styles["Heading 1"].font.color.rgb
        if rgb is not None:
            info.accent_color = str(rgb)
    except Exception:
        pass

    if not info.organization:
        for sec in doc.sections:
            texts = [p.text.strip() for p in sec.header.paragraphs if p.text.strip()]
            if texts:
                info.organization = texts[0]
                break
    return info


# ----------------------------------------------------------------------
# Library / upload / URL
# ----------------------------------------------------------------------
def list_approved_templates() -> list[TemplateInfo]:
    """All valid .docx files in templates/approved_templates (invalid ones are skipped)."""
    result = []
    if APPROVED_DIR.exists():
        for f in sorted(APPROVED_DIR.glob("*.docx")):
            if f.name.startswith("~$"):
                continue
            try:
                result.append(analyze_template(f))
            except TemplateError:
                continue
    return result


def get_approved_template(name: str) -> TemplateInfo:
    """Find an approved template by display name or file name."""
    for t in list_approved_templates():
        if name in (t.name, Path(t.path).name, Path(t.path).stem):
            return t
    raise TemplateError(f"Approved template '{name}' was not found.")


def _safe_name(filename: str) -> str:
    stem = re.sub(r"[^\w.\- ]", "_", Path(filename).name) or "template.docx"
    return stem if stem.lower().endswith(".docx") else stem + ".docx"


def load_template_from_bytes(data: bytes, filename: str) -> TemplateInfo:
    """Save an uploaded / downloaded template and analyse it."""
    if not data:
        raise TemplateError("The template file is empty.")
    if not filename.lower().endswith(".docx"):
        raise TemplateError("Templates must be Word .docx files.")
    try:
        Document(io.BytesIO(data))
    except Exception as exc:
        raise TemplateError(f"'{filename}' is not a valid Word (.docx) file.") from exc
    UPLOADED_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOADED_DIR / _safe_name(filename)
    target.write_bytes(data)
    return analyze_template(target, name=f"Uploaded: {Path(filename).stem}")


def load_template_from_url(url: str) -> TemplateInfo:
    from core.models import WorkflowError

    try:
        data, _ctype, name = download(url)
    except WorkflowError as exc:      # reuse the downloader, report as a template problem
        raise TemplateError(str(exc)) from exc
    if not name.lower().endswith(".docx"):
        name += ".docx"
    return load_template_from_bytes(data, name)


def describe_template(info: TemplateInfo) -> dict:
    """Human-readable summary used by the UI preview."""
    return {
        "Name": info.name,
        "Fictional sample": "Yes" if info.fictional else "No",
        "Organization": info.organization or "(not set)",
        "Sections the template provides": ", ".join(info.required_sections) or "(none detected - content will be appended)",
        "Headings": ", ".join(info.headings) or "(none)",
        "Header": "Yes" if info.has_header else "No",
        "Footer": "Yes" if info.has_footer else "No",
        "Logo / images": "Yes" if info.image_count else "No",
        "Tables": info.table_count,
    }
