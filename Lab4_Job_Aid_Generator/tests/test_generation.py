"""Document generation, output validity, step preservation and validation."""
import copy
from pathlib import Path

import pytest
from docx import Document
from pypdf import PdfReader

from agent.document_agent import DocumentAgent
from agent.pipeline import run_pipeline
from core.document_generator import DOC_TYPES, generate_docx, generate_pdf, markdown_preview
from core.document_validator import (docx_text, validate_content, validate_docx, validate_pdf,
                                     validate_workflow)
from core.workflow_extractor import extract_workflow_from_path, parse_workflow

OFFLINE = dict(api_key="", use_ai=False)
SAMPLES = Path(__file__).resolve().parent.parent / "data" / "sample_workflows"


@pytest.fixture
def offline_content(renewal_wf):
    return DocumentAgent(**OFFLINE)._offline_content(renewal_wf, "Job Aid")


# ---------------- DOCX ----------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_docx_is_valid_and_contains_every_step(tmp_path, renewal_wf, template, doc_type):
    content = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, doc_type)
    out = tmp_path / "out.docx"
    generate_docx(content, template.path, doc_type, out, template)
    assert Document(str(out)).paragraphs                   # re-opens with python-docx
    res = validate_docx(out, renewal_wf, template)
    assert res.ok, res.problems_text()
    text = docx_text(out)
    for s in renewal_wf.steps:
        assert f"Step {s.number}:" in text


def test_template_header_footer_logo_and_styles_are_preserved(tmp_path, offline_content, template):
    out = tmp_path / "out.docx"
    generate_docx(offline_content, template.path, "Job Aid", out, template)
    src, gen = Document(template.path), Document(str(out))
    assert gen.sections[0].header.paragraphs[0].text == src.sections[0].header.paragraphs[0].text
    assert gen.sections[0].footer.paragraphs[0].text == src.sections[0].footer.paragraphs[0].text
    assert "Page" in gen.sections[0].footer.paragraphs[0].text
    media = [p for p in gen.part.package.iter_parts() if str(p.partname).startswith("/word/media/")]
    assert media, "logo image lost"
    assert len(gen.tables) >= len(src.tables)
    assert gen.styles["Heading 1"].font.color.rgb == src.styles["Heading 1"].font.color.rgb


def test_template_headings_keep_their_order(tmp_path, offline_content, template):
    out = tmp_path / "out.docx"
    generate_docx(offline_content, template.path, "Job Aid", out, template)
    src_heads = [p.text for p in Document(template.path).paragraphs if p.style.name == "Heading 1"]
    out_heads = [p.text for p in Document(str(out)).paragraphs if p.style.name == "Heading 1"]
    assert out_heads[:len(src_heads)] == src_heads
    for h in template.section_headings.values():
        assert h in out_heads


def test_inline_fields_filled_and_no_placeholders_left(tmp_path, offline_content, templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    out = tmp_path / "o.docx"
    generate_docx(offline_content, t.path, "User Manual", out, t, "src.txt")
    text = docx_text(out)
    assert "{{" not in text
    assert "User Manual" in text and "src.txt" in text


def test_section_missing_from_template_is_appended_and_reported(tmp_path, offline_content, templates):
    t = templates["County Service Bureau Standard Guide (Fictional)"]
    rep = generate_docx(offline_content, t.path, "Job Aid", tmp_path / "o.docx", t)
    assert rep["appended"] == ["TIPS"]
    assert any("no section" in n for n in rep["notes"])


def test_guidance_text_removed_from_filled_sections(tmp_path, offline_content, templates):
    t = templates["County Service Bureau Standard Guide (Fictional)"]
    generate_docx(offline_content, t.path, "Job Aid", tmp_path / "o.docx", t)
    assert "[Insert the numbered steps here.]" not in docx_text(tmp_path / "o.docx")


def test_template_without_any_sections_still_gets_every_step(tmp_path, renewal_wf, offline_content):
    from core.template_manager import analyze_template

    d = Document()
    d.add_paragraph("Plain agency letterhead")
    p = tmp_path / "plain.docx"
    d.save(p)
    t = analyze_template(p)
    out = tmp_path / "o.docx"
    rep = generate_docx(offline_content, p, "Job Aid", out, t)
    assert "STEPS" in rep["appended"]
    assert validate_docx(out, renewal_wf, t).ok


def test_special_and_control_characters_do_not_break_docx(tmp_path, renewal_wf, templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    c = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, "Job Aid")
    c["steps"][0]["instruction"] = "Open the app \x00\x0b <b>&amp;</b> é中"
    generate_docx(c, t.path, "Job Aid", tmp_path / "o.docx", t)
    assert Document(str(tmp_path / "o.docx"))


# ---------------- PDF ----------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_pdf_generation_and_step_validation(tmp_path, renewal_wf, template, doc_type):
    content = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, doc_type)
    out = tmp_path / "o.pdf"
    generate_pdf(content, template, doc_type, out)
    assert len(PdfReader(str(out)).pages) >= 1
    res = validate_pdf(out, renewal_wf, template)
    assert res.ok, res.problems_text()


# ---------------- validation catches problems ----------------
def test_validator_detects_missing_step_in_content(renewal_wf, offline_content):
    c = copy.deepcopy(offline_content)
    del c["steps"][6]
    res = validate_content(renewal_wf, c)
    assert not res.ok and res.missing_steps == ["7"]


def test_validator_detects_reordered_steps(renewal_wf, offline_content):
    c = copy.deepcopy(offline_content)
    c["steps"][1], c["steps"][2] = c["steps"][2], c["steps"][1]
    res = validate_content(renewal_wf, c)
    assert any("order" in x.name and not x.passed for x in res.checks)


def test_validator_detects_invented_step(renewal_wf, offline_content):
    c = copy.deepcopy(offline_content)
    c["steps"].append({"number": "13", "title": "x", "instruction": "Invented step"})
    assert not validate_content(renewal_wf, c).ok


def test_validator_detects_dropped_warning(renewal_wf, offline_content):
    c = copy.deepcopy(offline_content)
    c["steps"][1]["warnings"] = []
    res = validate_content(renewal_wf, c)
    assert not res.ok and "2" in res.weak_steps


def _one_step_wf(warning):
    return parse_workflow(["Title", "Step 1: Open the address form", f"Warning: {warning}"])


def _one_step_content(wf, warning):
    c = DocumentAgent(**OFFLINE)._offline_content(wf, "Job Aid")
    c["steps"][0]["warnings"] = [warning]
    return c


@pytest.mark.parametrize("source, output", [
    ("Do not edit the name on this form.", "Do edit the name on this form."),
    ("Do not edit the name on this form.", "Edit the name on this form."),
    ("Never share the password.", "Share the password."),
    ("Don't close the window.", "Close the window."),
    ("Edit the name on this form.", "Do not edit the name on this form."),
    ("Do not edit the name. Edit only the address.", "Edit the name. Do not edit the address."),
])
def test_validator_detects_dropped_or_added_negation(source, output):
    wf = _one_step_wf(source)
    res = validate_content(wf, _one_step_content(wf, output))
    assert not res.ok and res.weak_steps == ["1"], res.problems_text()


@pytest.mark.parametrize("source, output", [
    ("Do not edit the name on this form.", "Never edit the name on this form."),
    ("Don't close the window.", "Do not close the window."),
    ("Don’t close the window.", "Don't close the window."),
])
def test_validator_accepts_equivalent_negation(source, output):
    wf = _one_step_wf(source)
    res = validate_content(wf, _one_step_content(wf, output))
    assert res.ok, res.problems_text()


@pytest.mark.parametrize("sample", sorted(p.name for p in SAMPLES.iterdir()))
def test_source_wording_never_trips_the_negation_check(tmp_path, template, sample):
    wf = extract_workflow_from_path(SAMPLES / sample)
    r = run_pipeline(wf, "Job Aid", template, agent=DocumentAgent(**OFFLINE), out_dir=tmp_path)
    assert r.all_steps_confirmed, r.validation.problems_text()


@pytest.mark.parametrize("generate, validate, ext", [(generate_docx, validate_docx, "docx"),
                                                     (generate_pdf, validate_pdf, "pdf")])
def test_validator_detects_negation_lost_in_saved_file(tmp_path, templates, generate, validate, ext):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    wf = _one_step_wf("Do not edit the name on this form.")
    c = _one_step_content(wf, "Do edit the name on this form.")
    out = tmp_path / f"o.{ext}"
    if ext == "docx":
        generate(c, t.path, "Job Aid", out, t)
    else:
        generate(c, t, "Job Aid", out)
    res = validate(out, wf, t)
    assert res.weak_steps == ["1"], res.problems_text()


def test_validator_detects_step_missing_from_saved_docx(tmp_path, renewal_wf, templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    c = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, "Job Aid")
    del c["steps"][4]
    generate_docx(c, t.path, "Job Aid", tmp_path / "o.docx", t)
    res = validate_docx(tmp_path / "o.docx", renewal_wf, t)
    assert not res.ok and res.missing_steps == ["5"]


def test_validator_detects_step_missing_from_saved_pdf(tmp_path, renewal_wf, templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    c = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, "Job Aid")
    del c["steps"][-1]
    generate_pdf(c, t, "Job Aid", tmp_path / "o.pdf")
    res = validate_pdf(tmp_path / "o.pdf", renewal_wf, t)
    assert not res.ok and res.missing_steps == ["12"]


def test_validator_flags_missing_template_section(tmp_path, renewal_wf, templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    c = DocumentAgent(**OFFLINE)._offline_content(renewal_wf, "Job Aid")
    out = tmp_path / "o.docx"
    generate_docx(c, t.path, "Job Aid", out, t)
    d = Document(str(out))
    for p in d.paragraphs:
        if p.text == "Troubleshooting":
            p.text = "Renamed"
    d.save(str(out))
    res = validate_docx(out, renewal_wf, t)
    assert any("template sections" in x.name and not x.passed for x in res.checks)


def test_validator_handles_corrupt_and_missing_files(tmp_path, renewal_wf):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"junk")
    assert not validate_docx(bad, renewal_wf).ok
    assert not validate_docx(tmp_path / "none.docx", renewal_wf).ok
    badp = tmp_path / "bad.pdf"
    badp.write_bytes(b"junk")
    assert not validate_pdf(badp, renewal_wf).ok
    assert not validate_pdf(tmp_path / "none.pdf", renewal_wf).ok


def test_validate_workflow_ok(renewal_wf):
    assert validate_workflow(renewal_wf).ok


# ---------------- end-to-end (offline) ----------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_pipeline_offline_end_to_end(tmp_path, renewal_wf, template, doc_type):
    r = run_pipeline(renewal_wf, doc_type, template, agent=DocumentAgent(**OFFLINE), out_dir=tmp_path)
    assert r.agent.mode == "offline"
    assert r.all_steps_confirmed, r.validation.problems_text()
    assert r.docx_path.exists() and r.pdf_path.exists()
    assert any("OFFLINE" in line for line in r.log)


def test_document_types_differ(renewal_wf):
    a = DocumentAgent(**OFFLINE)
    ja = markdown_preview(a._offline_content(renewal_wf, "Job Aid"), "Job Aid")
    um = markdown_preview(a._offline_content(renewal_wf, "User Manual"), "User Manual")
    td = markdown_preview(a._offline_content(renewal_wf, "Training Document"), "Training Document")
    assert "What you will see" in um and "What you will see" not in ja
    assert "Learning objectives" in td and "Learning objectives" not in ja
    for md in (ja, um, td):
        assert all(f"Step {i}" in md for i in range(1, 13))
