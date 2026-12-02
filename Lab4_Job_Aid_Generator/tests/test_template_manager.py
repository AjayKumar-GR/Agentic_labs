import pytest
from docx import Document

from core import template_manager as tm
from core.models import TemplateError


def test_library_has_at_least_two_fictional_templates(templates):
    assert len(templates) >= 2
    assert all(t.fictional for t in templates.values())


def test_placeholder_template_is_analyzed(templates):
    t = templates["Motor Services Job Aid Template (Fictional)"]
    assert t.required_sections == ["PURPOSE", "AUDIENCE", "PREREQUISITES", "STEPS", "NOTES_WARNINGS",
                                   "TROUBLESHOOTING", "TIPS", "MISSING_INFO"]
    assert t.section_headings["STEPS"] == "Step-by-Step Procedure"
    assert t.has_header and t.has_footer and t.image_count >= 1 and t.table_count == 1
    assert {"TITLE", "DATE", "DOC_TYPE"} <= set(t.placeholders)


def test_heading_template_is_analyzed(templates):
    t = templates["County Service Bureau Standard Guide (Fictional)"]
    assert t.section_headings["STEPS"] == "4. Procedure"
    assert t.section_headings["PREREQUISITES"] == "3. What You Need First"
    assert "TIPS" not in t.required_sections
    assert t.accent_color == "1E6B52"


def test_select_template_by_name_and_filename(templates):
    by_name = tm.get_approved_template("Motor Services Job Aid Template (Fictional)")
    by_file = tm.get_approved_template("Motor_Services_Job_Aid_Template_FICTIONAL.docx")
    assert by_name.path == by_file.path


def test_unknown_template_raises():
    with pytest.raises(TemplateError, match="not found"):
        tm.get_approved_template("Nonexistent")


def test_upload_valid_template(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "UPLOADED_DIR", tmp_path)
    d = Document()
    d.add_heading("Purpose", 1)
    d.add_heading("Procedure", 1)
    p = tmp_path / "src.docx"
    d.save(p)
    info = tm.load_template_from_bytes(p.read_bytes(), "My Template.docx")
    assert info.required_sections == ["PURPOSE", "STEPS"]
    assert (tmp_path / "My Template.docx").exists()


def test_upload_rejects_non_docx_extension(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "UPLOADED_DIR", tmp_path)
    with pytest.raises(TemplateError, match=".docx"):
        tm.load_template_from_bytes(b"x", "template.pdf")


def test_upload_rejects_corrupt_docx(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "UPLOADED_DIR", tmp_path)
    with pytest.raises(TemplateError, match="not a valid"):
        tm.load_template_from_bytes(b"not a zip file", "t.docx")


def test_upload_rejects_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "UPLOADED_DIR", tmp_path)
    with pytest.raises(TemplateError, match="empty"):
        tm.load_template_from_bytes(b"", "t.docx")


def test_template_url(monkeypatch, tmp_path, templates):
    monkeypatch.setattr(tm, "UPLOADED_DIR", tmp_path)
    data = open(templates["Motor Services Job Aid Template (Fictional)"].path, "rb").read()
    monkeypatch.setattr(tm, "download", lambda url: (data, "application/octet-stream", "t.docx"))
    info = tm.load_template_from_url("https://example.org/t.docx")
    assert "STEPS" in info.required_sections


def test_template_url_failure_becomes_template_error(monkeypatch):
    from core.models import WorkflowError

    def boom(url):
        raise WorkflowError("Could not download the link: x")

    monkeypatch.setattr(tm, "download", boom)
    with pytest.raises(TemplateError, match="Could not download"):
        tm.load_template_from_url("https://example.org/t.docx")


def test_analyze_missing_file(tmp_path):
    with pytest.raises(TemplateError):
        tm.analyze_template(tmp_path / "missing.docx")
