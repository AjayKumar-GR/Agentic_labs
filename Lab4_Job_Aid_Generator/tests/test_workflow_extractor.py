import io

import pytest
from docx import Document

from core import workflow_extractor as wx
from core.models import WorkflowError
from core.workflow_extractor import (extract_workflow_from_bytes, extract_workflow_from_path,
                                     parse_workflow)

SAMPLES = wx.Path(__file__).resolve().parent.parent / "data" / "sample_workflows"


def test_txt_extracts_all_twelve_steps_in_order(renewal_wf):
    assert [s.number for s in renewal_wf.steps] == [str(i) for i in range(1, 13)]
    assert renewal_wf.warnings == []


def test_step_details_are_captured(renewal_wf):
    s2, s4, s5, s9 = (renewal_wf.steps[i] for i in (1, 3, 4, 8))
    assert "Self Service" in s2.warnings[0]
    assert s4.screens and s4.decisions and "Title and Records" in s4.decisions[0]
    assert not s4.decisions[0].lower().startswith("decision:")      # label is stripped
    assert "Not Eligible" in s5.warnings[0]
    assert "VIN" in renewal_wf.steps[2].inputs[0]
    assert "card number" in s9.warnings[0]


def test_named_sections_are_captured(renewal_wf):
    assert len(renewal_wf.sections["prerequisites"]) == 3
    assert len(renewal_wf.sections["troubleshooting"]) == 3
    assert renewal_wf.sections["purpose"]
    assert renewal_wf.sections["audience"]


def test_numbered_list_styles_1_dot_and_1_paren():
    wf = extract_workflow_from_path(SAMPLES / "lost_sticker_workflow.txt")
    assert [s.number for s in wf.steps] == ["1", "2", "3", "4", "5", "6"]
    assert wf.steps[2].warnings          # "3)" step keeps its warning


@pytest.mark.parametrize("name", ["vehicle_renewal_workflow.docx", "vehicle_renewal_workflow.pdf"])
def test_docx_and_pdf_give_same_steps_as_txt(name, renewal_wf):
    wf = extract_workflow_from_path(SAMPLES / name)
    assert [s.number for s in wf.steps] == [s.number for s in renewal_wf.steps]
    assert [len(s.warnings) for s in wf.steps] == [len(s.warnings) for s in renewal_wf.steps]
    assert [len(s.notes) for s in wf.steps] == [len(s.notes) for s in renewal_wf.steps]


def test_docx_table_workflow():
    wf = extract_workflow_from_path(SAMPLES / "address_change_table_workflow.docx")
    assert [s.number for s in wf.steps] == ["1", "2", "3", "4"]
    assert "Do not edit the name" in wf.steps[2].warnings[0]
    assert wf.steps[3].notes


def test_docx_word_auto_numbered_list_is_numbered():
    d = Document()
    d.add_paragraph("Workflow title")
    for t in ("Open the app.", "Click Start.", "Enter the plate."):
        d.add_paragraph(t, style="List Number")
    buf = io.BytesIO()
    d.save(buf)
    wf = extract_workflow_from_bytes(buf.getvalue(), "auto.docx")
    assert [s.number for s in wf.steps] == ["1", "2", "3"]
    assert wf.steps[2].instruction == "Enter the plate."


def test_multiline_step_keeps_continuation_text():
    wf = parse_workflow(["T", "Step 1: Open the portal", "and log in.", "Step 2: Done."])
    assert wf.steps[0].instruction == "Open the portal and log in."


def test_step_on_its_own_line_then_title():
    wf = parse_workflow(["T", "Step 1", "Open the portal.", "Step 2", "Close it."])
    assert [s.instruction for s in wf.steps] == ["Open the portal.", "Close it."]


def test_gap_in_numbering_is_reported_not_hidden():
    wf = parse_workflow(["T", "1. One", "2. Two", "4. Four"])
    assert len(wf.steps) == 3
    assert any("expected 3" in w for w in wf.warnings)


def test_duplicate_numbers_are_reported():
    wf = parse_workflow(["T", "1. One", "1. Again"])
    assert any("Duplicate" in w for w in wf.warnings)


def test_text_without_steps_raises():
    with pytest.raises(WorkflowError, match="No workflow steps"):
        parse_workflow(["Just a paragraph.", "Nothing numbered here."])


def test_empty_file_raises():
    with pytest.raises(WorkflowError, match="empty"):
        extract_workflow_from_bytes(b"", "x.txt")


def test_unsupported_extension_raises():
    with pytest.raises(WorkflowError, match="Unsupported"):
        extract_workflow_from_bytes(b"data", "workflow.xlsx")


def test_corrupt_docx_raises():
    with pytest.raises(WorkflowError, match="Word file"):
        extract_workflow_from_bytes(b"this is not a zip", "bad.docx")


def test_corrupt_pdf_raises():
    with pytest.raises(WorkflowError, match="PDF"):
        extract_workflow_from_bytes(b"%PDF-garbage", "bad.pdf")


def test_missing_path_raises(tmp_path):
    with pytest.raises(WorkflowError, match="not found"):
        extract_workflow_from_path(tmp_path / "nope.txt")


def test_url_rejects_non_http():
    with pytest.raises(WorkflowError, match="http"):
        wx.extract_workflow_from_url("file:///etc/passwd")


def test_url_html_page_is_parsed(monkeypatch):
    html = b"<html><body><h1>Web workflow</h1><ol><li>Open it.</li><li>Close it.</li></ol></body></html>"
    monkeypatch.setattr(wx, "download", lambda url: (html, "text/html", "page"))
    wf = wx.extract_workflow_from_url("https://example.org/page")
    assert [s.instruction for s in wf.steps] == ["Open it.", "Close it."]


def test_url_download_failure_is_reported(monkeypatch):
    import requests

    def boom(*a, **k):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(wx.requests, "get", boom)
    with pytest.raises(WorkflowError, match="Could not download"):
        wx.extract_workflow_from_url("https://example.org/x.pdf")
