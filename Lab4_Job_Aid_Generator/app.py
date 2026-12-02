"""Citizen Service Job Aid Generator - Streamlit UI.

Run with:   python -m streamlit run app.py

The page is a guided 6-step flow. All real work happens in agent/ and core/;
this file only collects inputs, shows progress and displays results.
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

from agent.document_agent import AgentError, DocumentAgent          # noqa: E402
from agent.pipeline import run_pipeline                              # noqa: E402
from core.document_generator import DOC_TYPES, markdown_preview      # noqa: E402
from core.document_validator import validate_workflow                # noqa: E402
from core.models import TemplateError, WorkflowError                 # noqa: E402
from core.template_manager import (analyze_template, describe_template, list_approved_templates,  # noqa: E402
                                   load_template_from_bytes, load_template_from_url)
from core.workflow_extractor import (SUPPORTED_EXTENSIONS, extract_workflow_from_bytes,  # noqa: E402
                                     extract_workflow_from_url)

SAMPLES_DIR = BASE / "data" / "sample_workflows"

st.set_page_config(page_title="Citizen Service Job Aid Generator", page_icon="📄", layout="wide")

st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; max-width: 1150px;}
    h1 {color:#1F3864;}
    .stepbadge {background:#1F3864;color:white;border-radius:50%;padding:2px 10px;margin-right:8px;font-weight:700;}
    </style>
    """,
    unsafe_allow_html=True,
)


def step_header(n: int, text: str):
    st.markdown(f"<h3><span class='stepbadge'>{n}</span>{text}</h3>", unsafe_allow_html=True)


# ----------------------------------------------------------------------
# Sidebar: configuration status
# ----------------------------------------------------------------------
api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
model = os.getenv("ANTHROPIC_MODEL", "").strip() or "claude-sonnet-5-5"
with st.sidebar:
    st.header("Settings")
    if api_key:
        st.success(f"API key found.\nModel: {model}")
        use_ai = st.checkbox("Use Claude AI to write the document", value=True)
    else:
        st.warning("No ANTHROPIC_API_KEY found in .env.\n\nThe app runs in **offline mode**: the workflow is "
                   "formatted into the template without AI writing. Add your key to `.env` and restart for AI mode.")
        use_ai = False
    st.caption("Source steps are always validated against the generated Word and PDF files.")
    st.divider()
    st.caption("Sample templates are **fictional** and for demonstration only.")

st.title("📄 Citizen Service Job Aid Generator")
st.write("Turn a **tested workflow** into a professional document for counter staff, "
         "built on your agency's **official template**.")

# ----------------------------------------------------------------------
# Step 1 - workflow
# ----------------------------------------------------------------------
step_header(1, "Upload or select the tested workflow")
workflow, workflow_error = None, None
src_mode = st.radio("Workflow source", ["Upload a file", "Use a sample workflow", "Link (URL)"], horizontal=True)

if src_mode == "Upload a file":
    up = st.file_uploader("Workflow document (DOCX, PDF or TXT)", type=[e.strip(".") for e in SUPPORTED_EXTENSIONS], key="wf_upload")
    if up is not None:
        try:
            workflow = extract_workflow_from_bytes(up.getvalue(), up.name)
        except WorkflowError as exc:
            workflow_error = str(exc)
elif src_mode == "Use a sample workflow":
    samples = sorted(p.name for p in SAMPLES_DIR.glob("*") if p.suffix.lower() in SUPPORTED_EXTENSIONS)
    choice = st.selectbox("Sample workflows (fictional)", samples)
    if choice:
        try:
            workflow = extract_workflow_from_bytes((SAMPLES_DIR / choice).read_bytes(), choice)
        except WorkflowError as exc:
            workflow_error = str(exc)
else:
    url = st.text_input("Workflow URL (DOCX, PDF, TXT or a web page)", key="wf_url")
    if st.button("Load workflow from link") and url:
        try:
            with st.spinner("Downloading..."):
                st.session_state["wf_url_result"] = (url, extract_workflow_from_url(url))
        except WorkflowError as exc:
            st.session_state["wf_url_result"] = (url, str(exc))
    cached = st.session_state.get("wf_url_result")
    if cached and cached[0] == url:
        if isinstance(cached[1], str):
            workflow_error = cached[1]
        else:
            workflow = cached[1]

if workflow_error:
    st.error(f"❌ {workflow_error}")
elif workflow:
    st.success(f"✅ Read **{workflow.source_name}** - {len(workflow.steps)} step(s) extracted.")

# ----------------------------------------------------------------------
# Step 2 - document type
# ----------------------------------------------------------------------
step_header(2, "Choose the document type")
doc_type = st.radio("Document type", DOC_TYPES, horizontal=True,
                    captions=["Short, scannable quick reference", "Complete, explanatory guide", "Teaching document with learning objectives"])

# ----------------------------------------------------------------------
# Step 3 - template
# ----------------------------------------------------------------------
step_header(3, "Select the agency template")
template, template_error = None, None
tpl_mode = st.radio("Template source", ["Approved template library", "Template URL", "Upload a template"], horizontal=True)

if tpl_mode == "Approved template library":
    library = list_approved_templates()
    if not library:
        template_error = "No approved templates were found in templates/approved_templates."
    else:
        names = [t.name + ("  [fictional sample]" if t.fictional else "") for t in library]
        idx = st.selectbox("Approved templates", range(len(library)), format_func=lambda i: names[i])
        template = library[idx]
elif tpl_mode == "Template URL":
    turl = st.text_input("Template URL (a .docx file)", key="tpl_url")
    if st.button("Load template from link") and turl:
        try:
            with st.spinner("Downloading..."):
                st.session_state["tpl_url_result"] = (turl, load_template_from_url(turl))
        except (TemplateError, WorkflowError) as exc:
            st.session_state["tpl_url_result"] = (turl, str(exc))
    cached = st.session_state.get("tpl_url_result")
    if cached and cached[0] == turl:
        if isinstance(cached[1], str):
            template_error = cached[1]
        else:
            template = cached[1]
else:
    tup = st.file_uploader("Template (.docx)", type=["docx"], key="tpl_upload")
    if tup is not None:
        try:
            template = load_template_from_bytes(tup.getvalue(), tup.name)
        except TemplateError as exc:
            template_error = str(exc)

if template_error:
    st.error(f"❌ {template_error}")
elif template is None:
    st.info("Select a template to continue.")

# ----------------------------------------------------------------------
# Step 4 - preview
# ----------------------------------------------------------------------
step_header(4, "Preview the extracted workflow and template")
left, right = st.columns(2)
with left:
    st.subheader("Extracted workflow")
    if workflow:
        st.caption(f"**{workflow.title}**")
        rows = [{"Step": s.number, "Instruction": s.instruction, "Screens": len(s.screens), "Inputs": len(s.inputs),
                 "Decisions": len(s.decisions), "Notes": len(s.notes), "Warnings": len(s.warnings)} for s in workflow.steps]
        st.dataframe(rows, hide_index=True, width="stretch")
        for chk in validate_workflow(workflow).checks:
            (st.write if chk.passed else st.warning)(f"{'✅' if chk.passed else '⚠️'} {chk.name} - {chk.detail}")
        with st.expander("Step details, notes and warnings"):
            for s in workflow.steps:
                st.markdown(f"**Step {s.number}** - {s.instruction}")
                for label, items in (("Screen", s.screens), ("Input", s.inputs), ("Decision", s.decisions),
                                     ("Note", s.notes), ("⚠️ Warning", s.warnings)):
                    for it in items:
                        st.markdown(f"- *{label}:* {it}")
        for name, items in workflow.sections.items():
            if items:
                with st.expander(f"Source section: {name}"):
                    st.write("\n".join(f"- {i}" for i in items))
    else:
        st.info("No workflow loaded yet.")
with right:
    st.subheader("Selected template")
    if template:
        st.table({"Value": {k: str(v) for k, v in describe_template(template).items()}})   # one row per field
        if template.fictional:
            st.caption("This template is a fictional sample created for the demo.")
    else:
        st.info("No template selected yet.")

# ----------------------------------------------------------------------
# Step 5 - generate
# ----------------------------------------------------------------------
step_header(5, "Generate the document")
ready = workflow is not None and template is not None
if not ready:
    missing = [n for n, ok in (("a readable workflow", workflow is not None), ("a template", template is not None)) if not ok]
    st.warning("Please provide " + " and ".join(missing) + " first.")

if st.button("⚙️ Generate document", type="primary", disabled=not ready):
    st.session_state.pop("result", None)
    st.session_state.pop("run_error", None)
    agent = DocumentAgent(api_key=api_key, model=model, use_ai=use_ai)
    with st.status("Generating...", expanded=True) as status:
        try:
            result = run_pipeline(workflow, doc_type, template, agent=agent, progress=lambda m: st.write(m))
            st.session_state["result"] = (result, doc_type, workflow.title)
            status.update(label="Finished", state="complete")
        except AgentError as exc:
            st.session_state["run_error"] = str(exc)
            status.update(label="Failed", state="error")
        except Exception as exc:   # show anything unexpected instead of a stack trace
            st.session_state["run_error"] = f"Unexpected error: {exc.__class__.__name__}: {exc}"
            status.update(label="Failed", state="error")

if st.session_state.get("run_error"):
    st.error(f"❌ {st.session_state['run_error']}")

# ----------------------------------------------------------------------
# Step 6 - result
# ----------------------------------------------------------------------
step_header(6, "Preview and download")
stored = st.session_state.get("result")
if not stored:
    st.info("The generated document will appear here.")
else:
    result, used_type, wf_title = stored
    n_steps = len(result.content.get("steps", []))
    if result.agent.mode == "offline":
        st.info("Generated in **offline mode** (no AI). The text is the source wording formatted into the template.")
    if result.all_steps_confirmed:
        st.success(f"✅ Validation confirmed: all {n_steps} source steps are present, in order, in the Word and PDF files, "
                   "and the required template sections are present.")
    else:
        st.error("❌ Validation did NOT fully pass. Do not publish this document before reviewing the problems below.")
    if result.agent.repaired_steps:
        st.warning("Step(s) " + ", ".join(result.agent.repaired_steps) +
                   " were restored word-for-word from the source because the AI text did not preserve all details.")
    for note in result.placement.get("notes", []):
        st.warning(note)

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download Word (.docx)", result.docx_path.read_bytes(), file_name=result.docx_path.name,
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    c2.download_button("⬇️ Download PDF", result.pdf_path.read_bytes(), file_name=result.pdf_path.name, mime="application/pdf")
    st.caption(f"Saved in: {result.docx_path.parent}")

    tab1, tab2, tab3 = st.tabs(["Document preview", "Validation report", "Agent log"])
    with tab1:
        st.markdown(markdown_preview(result.content, used_type))
    with tab2:
        for c in result.validation.checks:
            st.write(f"{'✅' if c.passed else '❌'} **{c.name}** - {c.detail}")
    with tab3:
        st.code("\n".join(result.log), language="text")
        st.caption("Template placement: " + ", ".join(f"{k}→{v}" for k, v in result.placement.get("placed", {}).items()))
