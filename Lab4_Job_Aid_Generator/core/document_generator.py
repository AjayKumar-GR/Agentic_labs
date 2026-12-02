"""Document generator: structured content + template -> DOCX and PDF.

Design (important for understanding the project):

    content (dict from the agent)
         |
         v
    build_sections()  ->  {"PURPOSE": [block, block...], "STEPS": [...], ...}
         |                      (a neutral list of "blocks": paragraph, bullet,
         |                       step heading, labelled line ...)
         +--> generate_docx()  opens the TEMPLATE and pours the blocks into it
         +--> generate_pdf()   draws the same blocks with ReportLab

Because DOCX and PDF come from the same blocks they always contain the same text.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_BREAK
from docx.shared import Pt, RGBColor, Inches

from core.models import TemplateInfo
from core.template_manager import (
    INLINE_KEYS, PLACEHOLDER_RE, SECTION_KEYS, _all_paragraphs, _is_heading_not_title,
    block_placeholder_key, is_heading, match_heading_key,
)

DOC_TYPES = ("Job Aid", "User Manual", "Training Document")

DEFAULT_HEADINGS = {
    "PURPOSE": "Purpose",
    "AUDIENCE": "Audience",
    "PREREQUISITES": "Prerequisites",
    "STEPS": "Step-by-Step Procedure",
    "NOTES_WARNINGS": "Key Notes and Warnings",
    "TROUBLESHOOTING": "Troubleshooting",
    "TIPS": "Tips",
    "MISSING_INFO": "Information Not Provided in the Source Workflow",
}

# Labels used in front of each step detail. They differ per document type.
LABELS = {
    "Job Aid":           {"screens": "Screen", "inputs": "Enter", "decisions": "Decision", "notes": "Note", "warnings": "WARNING"},
    "User Manual":       {"screens": "What you will see", "inputs": "Information needed", "decisions": "Decision point", "notes": "Note", "warnings": "WARNING"},
    "Training Document": {"screens": "On screen", "inputs": "Input required", "decisions": "Decision point", "notes": "Note", "warnings": "WARNING"},
}

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _t(value) -> str:
    """Make any value safe to put in a Word/PDF file."""
    return _CTRL_RE.sub("", str(value if value is not None else "")).strip()


def _as_list(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [_t(value)]
    return [_t(v) for v in value if _t(v)]


# ----------------------------------------------------------------------
# Step 1: content -> neutral blocks
# ----------------------------------------------------------------------
def build_sections(content: dict, doc_type: str = "Job Aid") -> dict[str, list[dict]]:
    """Convert the agent's content dict into display blocks, one list per section key."""
    labels = LABELS.get(doc_type, LABELS["Job Aid"])
    s: dict[str, list[dict]] = {k: [] for k in SECTION_KEYS}

    if _t(content.get("purpose")):
        s["PURPOSE"].append({"kind": "para", "text": _t(content["purpose"])})
    objectives = _as_list(content.get("learning_objectives"))
    if objectives and doc_type == "Training Document":
        s["PURPOSE"].append({"kind": "subheading", "text": "Learning objectives"})
        s["PURPOSE"] += [{"kind": "bullet", "text": o} for o in objectives]

    if _t(content.get("audience")):
        s["AUDIENCE"].append({"kind": "para", "text": _t(content["audience"])})

    s["PREREQUISITES"] = [{"kind": "bullet", "text": p} for p in _as_list(content.get("prerequisites"))]

    all_warnings: list[tuple[str, str]] = []
    all_notes: list[tuple[str, str]] = []
    for st in content.get("steps", []):
        num = _t(st.get("number"))
        title = _t(st.get("title"))
        instruction = _t(st.get("instruction"))
        s["STEPS"].append({"kind": "step", "number": num, "title": title or instruction[:80]})
        if instruction and instruction.rstrip(". ").lower() != title.rstrip(". ").lower():
            s["STEPS"].append({"kind": "indent", "text": instruction})
        for key, tone in (("screens", "normal"), ("inputs", "normal"), ("decisions", "normal"),
                          ("notes", "note"), ("warnings", "warning")):
            for text in _as_list(st.get(key)):
                s["STEPS"].append({"kind": "label", "label": labels[key], "text": text, "tone": tone})
                if key == "warnings":
                    all_warnings.append((num, text))
                elif key == "notes":
                    all_notes.append((num, text))

    # Consolidated list is built mechanically from the steps - never invented.
    for num, text in all_warnings:
        s["NOTES_WARNINGS"].append({"kind": "label", "label": f"WARNING (Step {num})", "text": text, "tone": "warning", "flat": True})
    for num, text in all_notes:
        s["NOTES_WARNINGS"].append({"kind": "label", "label": f"Note (Step {num})", "text": text, "tone": "note", "flat": True})

    for item in content.get("troubleshooting", []) or []:
        if isinstance(item, dict):
            issue, res = _t(item.get("issue")), _t(item.get("resolution"))
            if issue or res:
                s["TROUBLESHOOTING"].append({"kind": "label", "label": issue or "Issue", "text": res, "tone": "normal", "flat": True})
        elif _t(item):
            s["TROUBLESHOOTING"].append({"kind": "bullet", "text": _t(item)})

    s["TIPS"] = [{"kind": "bullet", "text": t} for t in _as_list(content.get("tips"))]
    s["MISSING_INFO"] = [{"kind": "bullet", "text": t} for t in _as_list(content.get("missing_information"))]
    return s


EMPTY_TEXT = {
    "PREREQUISITES": "No prerequisites were stated in the tested workflow.",
    "NOTES_WARNINGS": "No notes or warnings were stated in the tested workflow.",
    "TROUBLESHOOTING": "No troubleshooting information was provided in the tested workflow.",
    "TIPS": "No tips were provided in the tested workflow.",
    "MISSING_INFO": "None identified.",
    "PURPOSE": "Not stated in the tested workflow.",
    "AUDIENCE": "Not stated in the tested workflow.",
}


def inline_values(content: dict, doc_type: str, template: TemplateInfo, source_name: str = "") -> dict[str, str]:
    return {
        "TITLE": _t(content.get("title")) or "Untitled",
        "DOC_TYPE": doc_type,
        "DATE": dt.date.today().strftime("%B %d, %Y").replace(" 0", " "),
        "ORGANIZATION": template.organization,
        "SOURCE_NAME": source_name,
    }


def markdown_preview(content: dict, doc_type: str = "Job Aid") -> str:
    """Readable preview for the Streamlit UI (same blocks as the files)."""
    secs = build_sections(content, doc_type)
    out = [f"# {_t(content.get('title'))}", f"*{doc_type}*", ""]
    for key in SECTION_KEYS:
        blocks = secs[key]
        if not blocks and key in ("TIPS", "MISSING_INFO", "TROUBLESHOOTING", "PREREQUISITES", "NOTES_WARNINGS"):
            continue
        out.append(f"## {DEFAULT_HEADINGS[key]}")
        for b in blocks or [{"kind": "para", "text": EMPTY_TEXT.get(key, "")}]:
            k = b["kind"]
            if k == "para":
                out.append(b["text"] + "\n")
            elif k == "subheading":
                out.append(f"**{b['text']}**\n")
            elif k == "bullet":
                out.append(f"- {b['text']}")
            elif k == "step":
                out.append(f"\n**Step {b['number']} — {b['title']}**\n")
            elif k == "indent":
                out.append(f"> {b['text']}\n")
            elif k == "label":
                mark = "⚠️ " if b["tone"] == "warning" else ""
                out.append(f"> {mark}**{b['label']}:** {b['text']}\n")
        out.append("")
    return "\n".join(out)


# ----------------------------------------------------------------------
# Step 2a: DOCX - pour the blocks into the template
# ----------------------------------------------------------------------
def _style_exists(doc, name: str) -> bool:
    try:
        doc.styles[name]
        return True
    except KeyError:
        return False


def _replace_inline(paragraph, values: dict[str, str]) -> None:
    """Replace {{TITLE}}-style fields, keeping run formatting where possible."""
    if "{{" not in paragraph.text:
        return

    def sub(text: str) -> str:
        return PLACEHOLDER_RE.sub(lambda m: _t(values[m.group(1)]) if m.group(1) in values else m.group(0), text)

    for run in paragraph.runs:
        if "{{" in run.text:
            run.text = sub(run.text)
    full = paragraph.text
    new = sub(full)
    if new != full and paragraph.runs:          # placeholder was split across runs
        paragraph.runs[0].text = new
        for r in paragraph.runs[1:]:
            r.text = ""


class _Writer:
    """Inserts paragraphs just before an anchor paragraph (or at the end of the document)."""

    def __init__(self, doc, before=None):
        self.doc, self.before = doc, before

    def para(self, style: str | None = None):
        use = style if style and _style_exists(self.doc, style) else None
        if self.before is not None:
            return self.before.insert_paragraph_before("", style=use)
        return self.doc.add_paragraph("", style=use)

    def heading(self, text: str):
        if _style_exists(self.doc, "Heading 1"):
            p = self.para("Heading 1")
            p.add_run(text)
        else:
            p = self.para()
            r = p.add_run(text)
            r.bold = True
            r.font.size = Pt(14)
        return p

    def blocks(self, blocks: list[dict]) -> None:
        for b in blocks:
            k = b["kind"]
            if k == "para":
                self.para().add_run(b["text"])
            elif k == "subheading":
                p = self.para()
                p.add_run(b["text"]).bold = True
                p.paragraph_format.keep_with_next = True
            elif k == "bullet":
                has = _style_exists(self.doc, "List Bullet")
                p = self.para("List Bullet" if has else None)
                p.add_run(b["text"] if has else "\u2022 " + b["text"])
            elif k == "step":
                p = self.para()
                p.paragraph_format.space_before = Pt(10)
                p.paragraph_format.keep_with_next = True
                r = p.add_run(f"Step {b['number']}: {b['title']}")
                r.bold = True
                r.font.size = Pt(12)
            elif k == "indent":
                p = self.para()
                p.paragraph_format.left_indent = Inches(0.3)
                p.add_run(b["text"])
            elif k == "label":
                p = self.para()
                if not b.get("flat"):
                    p.paragraph_format.left_indent = Inches(0.3)
                lab = p.add_run(f"{b['label']}: ")
                lab.bold = True
                if b["tone"] == "warning":
                    lab.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
                elif b["tone"] == "note":
                    lab.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
                p.add_run(b["text"])


def _remove(paragraph) -> None:
    el = paragraph._element
    el.getparent().remove(el)


def _is_guidance(paragraph) -> bool:
    """Template instruction text such as '[Describe the purpose here]'."""
    t = paragraph.text.strip()
    return bool(t) and ((t.startswith("[") and t.endswith("]")) or (t.startswith("<") and t.endswith(">")))


def generate_docx(content: dict, template_path: str | Path, doc_type: str,
                  out_path: str | Path, template: TemplateInfo | None = None,
                  source_name: str = "") -> dict:
    """Fill the agency template with the content and save it. Returns a placement report."""
    from core.template_manager import analyze_template

    template = template or analyze_template(template_path)
    doc = Document(str(template_path))
    report: dict = {"placed": {}, "appended": [], "notes": []}
    secs = build_sections(content, doc_type)
    values = inline_values(content, doc_type, template, source_name)

    # 1) inline fields (title, date ...) everywhere, including header/footer/tables
    for p in _all_paragraphs(doc):
        _replace_inline(p, values)

    # 2) find anchors BEFORE changing the document
    paras = list(doc.paragraphs)
    block_anchor: dict[str, object] = {}
    for p in paras:
        key = block_placeholder_key(p)
        if key and key not in block_anchor:
            block_anchor[key] = p
    heading_anchor: dict[str, tuple] = {}
    for i, p in enumerate(paras):
        if _is_heading_not_title(p) and p.text.strip():
            key = match_heading_key(p.text)
            if key and key not in block_anchor and key not in heading_anchor:
                j = i + 1
                body = []
                while j < len(paras) and not is_heading(paras[j]):
                    body.append(paras[j])
                    j += 1
                heading_anchor[key] = (p, body, paras[j] if j < len(paras) else None)

    # 3) fill each section
    title_set = "TITLE" in template.placeholders
    for key in SECTION_KEYS:
        blocks = secs[key]
        if key in block_anchor:
            anchor = block_anchor[key]
            w = _Writer(doc, anchor)
            w.blocks(blocks or [{"kind": "para", "text": EMPTY_TEXT.get(key, "")}])
            _remove(anchor)
            report["placed"][key] = "placeholder"
        elif key in heading_anchor:
            _h, body, nxt = heading_anchor[key]
            for b in body:
                if _is_guidance(b):
                    _remove(b)
            _Writer(doc, nxt).blocks(blocks or [{"kind": "para", "text": EMPTY_TEXT.get(key, "")}])
            report["placed"][key] = "heading"
        elif blocks:        # content exists but the template has no place for it
            w = _Writer(doc, None)
            w.heading(template.section_headings.get(key) or DEFAULT_HEADINGS[key])
            w.blocks(blocks)
            report["appended"].append(key)
            report["placed"][key] = "appended"

    if report["appended"]:
        report["notes"].append(
            "The template has no section for: " + ", ".join(report["appended"]) +
            ". These were appended at the end using the template's heading style."
        )

    # 4) title when the template has no {{TITLE}} field
    if not title_set:
        title_para = next((p for p in doc.paragraphs if p.style is not None and p.style.name.lower() == "title"), None)
        if title_para is not None and title_para.runs:
            title_para.runs[0].text = values["TITLE"]
            for r in title_para.runs[1:]:
                r.text = ""
        elif title_para is not None:
            title_para.add_run(values["TITLE"])
        else:
            first = doc.paragraphs[0] if doc.paragraphs else None
            w = _Writer(doc, first)
            tp = w.para("Title" if _style_exists(doc, "Title") else None)
            tp.add_run(values["TITLE"]).bold = True
            report["notes"].append("The template has no title field; a title paragraph was added at the top.")

    leftover = sorted({k for p in _all_paragraphs(doc) for k in PLACEHOLDER_RE.findall(p.text)})
    if leftover:
        report["notes"].append("Unfilled template fields remain: " + ", ".join(leftover))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.core_properties.title = values["TITLE"]
    doc.save(str(out_path))
    return report


# ----------------------------------------------------------------------
# Step 2b: PDF - draw the same blocks with ReportLab
# ----------------------------------------------------------------------
def _register_fonts() -> tuple[str, str, str]:
    """Use Arial (Unicode-friendly) if Windows has it, else the built-in Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    fonts = Path("C:/Windows/Fonts")
    files = {"JA-Regular": "arial.ttf", "JA-Bold": "arialbd.ttf", "JA-Italic": "ariali.ttf"}
    try:
        if all((fonts / f).exists() for f in files.values()):
            for name, f in files.items():
                if name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(name, str(fonts / f)))
            return "JA-Regular", "JA-Bold", "JA-Italic"
    except Exception:
        pass
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


def _template_logo(template_path: str | Path):
    """Return PNG/JPEG bytes of the first image stored in the template, if any."""
    try:
        doc = Document(str(template_path))
        for part in doc.part.package.iter_parts():
            if str(part.partname).startswith("/word/media/") and part.content_type in ("image/png", "image/jpeg"):
                return part.blob
    except Exception:
        pass
    return None


def generate_pdf(content: dict, template: TemplateInfo, doc_type: str, out_path: str | Path,
                 source_name: str = "") -> None:
    """Render the content as a PDF styled with the template's name, logo, colour and headings."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    regular, bold, italic = _register_fonts()
    accent = colors.HexColor("#" + (template.accent_color or "1F3864"))
    secs = build_sections(content, doc_type)
    values = inline_values(content, doc_type, template, source_name)

    base = ParagraphStyle("base", fontName=regular, fontSize=10.5, leading=14.5, spaceAfter=4)
    st = {
        "title": ParagraphStyle("t", parent=base, fontName=bold, fontSize=22, leading=26, textColor=accent, spaceAfter=2),
        "meta": ParagraphStyle("m", parent=base, fontName=italic, fontSize=10, textColor=colors.HexColor("#555555"), spaceAfter=10),
        "h1": ParagraphStyle("h1", parent=base, fontName=bold, fontSize=14.5, leading=18, textColor=accent, spaceBefore=14, spaceAfter=6),
        "sub": ParagraphStyle("sub", parent=base, fontName=bold, spaceBefore=4),
        "bullet": ParagraphStyle("b", parent=base, leftIndent=16, bulletIndent=4),
        "step": ParagraphStyle("s", parent=base, fontName=bold, fontSize=12, leading=15, spaceBefore=10, spaceAfter=2, keepWithNext=1),
        "indent": ParagraphStyle("i", parent=base, leftIndent=18),
    }

    def header_footer(canvas, pdf):
        canvas.saveState()
        canvas.setFont(bold, 9)
        canvas.setFillColor(accent)
        org = template.organization or template.name
        canvas.drawString(0.8 * inch, letter[1] - 0.5 * inch, org)
        canvas.setStrokeColor(accent)
        canvas.line(0.8 * inch, letter[1] - 0.56 * inch, letter[0] - 0.8 * inch, letter[1] - 0.56 * inch)
        canvas.setFont(regular, 8.5)
        canvas.setFillColor(colors.HexColor("#555555"))
        foot = f"{values['TITLE'][:70]}  |  {doc_type}"
        canvas.drawString(0.8 * inch, 0.5 * inch, foot)
        if template.fictional:
            canvas.setFillColor(colors.HexColor("#C00000"))
            canvas.drawString(0.8 * inch, 0.35 * inch, "FICTIONAL SAMPLE - NOT AN OFFICIAL DOCUMENT")
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawRightString(letter[0] - 0.8 * inch, 0.5 * inch, f"Page {pdf.page}")
        canvas.restoreState()

    flow = []
    logo = _template_logo(template.path)
    if logo:
        try:
            iw, ih = ImageReader(io.BytesIO(logo)).getSize()
            w = 1.1 * inch
            img = Image(io.BytesIO(logo), width=w, height=w * ih / iw)
            img.hAlign = "LEFT"
            flow += [img, Spacer(1, 6)]
        except Exception:
            pass
    flow.append(Paragraph(escape(values["TITLE"]), st["title"]))
    flow.append(Paragraph(escape(f"{doc_type}  |  {values['DATE']}"), st["meta"]))

    ordered = [k for k in template.required_sections if k in SECTION_KEYS] or []
    for k in SECTION_KEYS:                       # sections the template lacks go last
        if k not in ordered and secs[k]:
            ordered.append(k)
    for key in ordered:
        flow.append(Paragraph(escape(template.section_headings.get(key) or DEFAULT_HEADINGS[key]), st["h1"]))
        for b in secs[key] or [{"kind": "para", "text": EMPTY_TEXT.get(key, "")}]:
            k = b["kind"]
            if k == "para":
                flow.append(Paragraph(escape(b["text"]), base))
            elif k == "subheading":
                flow.append(Paragraph(escape(b["text"]), st["sub"]))
            elif k == "bullet":
                flow.append(Paragraph(escape(b["text"]), st["bullet"], bulletText="\u2022"))
            elif k == "step":
                flow.append(Paragraph(escape(f"Step {b['number']}: {b['title']}"), st["step"]))
            elif k == "indent":
                flow.append(Paragraph(escape(b["text"]), st["indent"]))
            elif k == "label":
                col = "#C00000" if b["tone"] == "warning" else ("#1F4E79" if b["tone"] == "note" else "#000000")
                style = base if b.get("flat") else st["indent"]
                flow.append(Paragraph(f'<font name="{bold}" color="{col}">{escape(b["label"])}:</font> {escape(b["text"])}', style))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = SimpleDocTemplate(str(out_path), pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                            topMargin=0.9 * inch, bottomMargin=0.8 * inch, title=values["TITLE"],
                            author=template.organization or "")
    pdf.build(flow, onFirstPage=header_footer, onLaterPages=header_footer)
