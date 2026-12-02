"""Lab 4 - Citizen Service Job Aid Generator, as a JSON API.

Workflows and templates loaded by the UI are kept in memory under an id, so the
browser only passes ids to /generate. Generation runs as a background job whose
log the UI polls, mirroring the live progress of the Streamlit version.
"""
from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path

from dotenv import load_dotenv

from _common import Api, ApiError, FileResponse, enter_lab, require, safe_file, serve

LAB = enter_lab("Lab4_Job_Aid_Generator")
load_dotenv(LAB / ".env")

from agent.document_agent import AgentError, DocumentAgent  # noqa: E402
from agent.pipeline import OUTPUT_DIR, run_pipeline  # noqa: E402
from core.document_generator import DOC_TYPES, markdown_preview  # noqa: E402
from core.document_validator import validate_workflow  # noqa: E402
from core.models import TemplateError, WorkflowError  # noqa: E402
from core.template_manager import (describe_template, list_approved_templates,  # noqa: E402
                                   load_template_from_bytes, load_template_from_url)
from core.workflow_extractor import (SUPPORTED_EXTENSIONS, extract_workflow_from_bytes,  # noqa: E402
                                     extract_workflow_from_url)

SAMPLES_DIR = LAB / "data" / "sample_workflows"
DOC_TYPE_HINTS = {
    "Job Aid": "Short, scannable quick reference",
    "User Manual": "Complete, explanatory guide",
    "Training Document": "Teaching document with learning objectives",
}

api = Api("lab4")
WORKFLOWS: dict[str, object] = {}
TEMPLATES: dict[str, object] = {}
JOBS: dict[str, dict] = {}


def _api_key() -> str:
    return os.getenv("ANTHROPIC_API_KEY", "").strip()


def _model() -> str:
    return os.getenv("ANTHROPIC_MODEL", "").strip() or "claude-sonnet-5-5"


@api.get("/status")
def status(_b, _r):
    return {
        "api_key": bool(_api_key()), "model": _model(),
        "doc_types": [{"name": t, "hint": DOC_TYPE_HINTS.get(t, "")} for t in DOC_TYPES],
        "samples": sorted(p.name for p in SAMPLES_DIR.glob("*") if p.suffix.lower() in SUPPORTED_EXTENSIONS),
        "extensions": list(SUPPORTED_EXTENSIONS),
    }


def _workflow_payload(wf) -> dict:
    wid = uuid.uuid4().hex[:12]
    WORKFLOWS[wid] = wf
    data = wf.to_dict()
    data.pop("raw_text", None)
    return {"id": wid, "workflow": data,
            "checks": validate_workflow(wf).checks}


@api.post("/workflow/sample")
def workflow_sample(body, _r):
    (name,) = require(body, "name")
    path = safe_file(SAMPLES_DIR, name)
    try:
        return _workflow_payload(extract_workflow_from_bytes(path.read_bytes(), path.name))
    except WorkflowError as exc:
        raise ApiError(str(exc))


@api.post("/workflow/upload")
def workflow_upload(body, _r):
    f = body.get("file")
    if not isinstance(f, dict):
        raise ApiError("Attach a workflow file (DOCX, PDF or TXT).")
    try:
        return _workflow_payload(extract_workflow_from_bytes(f["data"], f["filename"]))
    except WorkflowError as exc:
        raise ApiError(str(exc))


@api.post("/workflow/url")
def workflow_url(body, _r):
    (url,) = require(body, "url")
    try:
        return _workflow_payload(extract_workflow_from_url(url.strip()))
    except WorkflowError as exc:
        raise ApiError(str(exc))


def _template_payload(tid: str, info) -> dict:
    TEMPLATES[tid] = info
    return {"id": tid, "name": info.name, "fictional": info.fictional,
            "description": info.description, "details": {k: str(v) for k, v in describe_template(info).items()}}


@api.get("/templates")
def templates(_b, _r):
    return [_template_payload("approved:" + Path(t.path).name, t) for t in list_approved_templates()]


@api.post("/templates/upload")
def template_upload(body, _r):
    f = body.get("file")
    if not isinstance(f, dict):
        raise ApiError("Attach a Word (.docx) template.")
    try:
        return _template_payload(uuid.uuid4().hex[:12], load_template_from_bytes(f["data"], f["filename"]))
    except TemplateError as exc:
        raise ApiError(str(exc))


@api.post("/templates/url")
def template_url(body, _r):
    (url,) = require(body, "url")
    try:
        return _template_payload(uuid.uuid4().hex[:12], load_template_from_url(url.strip()))
    except (TemplateError, WorkflowError) as exc:
        raise ApiError(str(exc))


def _run_job(job: dict, wf, doc_type: str, template, use_ai: bool):
    try:
        agent = DocumentAgent(api_key=_api_key(), model=_model(), use_ai=use_ai and bool(_api_key()))
        result = run_pipeline(wf, doc_type, template, agent=agent, progress=job["log"].append)
        job["result"] = {
            "mode": result.agent.mode,
            "all_steps_confirmed": result.all_steps_confirmed,
            "step_count": len(result.content.get("steps", [])),
            "repaired_steps": result.agent.repaired_steps,
            "notes": result.placement.get("notes", []),
            "placed": result.placement.get("placed", {}),
            "docx": result.docx_path.name,
            "pdf": result.pdf_path.name,
            "output_dir": str(result.docx_path.parent),
            "preview": markdown_preview(result.content, doc_type),
            "checks": result.validation.checks,
            "log": result.log,
            "doc_type": doc_type,
            "title": wf.title,
        }
    except AgentError as exc:
        job["error"] = str(exc)
    except Exception as exc:
        job["error"] = f"Unexpected error: {exc.__class__.__name__}: {exc}"
    finally:
        job["running"] = False


@api.post("/generate")
def generate(body, _r):
    wid, tid, doc_type = require(body, "workflow_id", "template_id", "doc_type")
    wf, template = WORKFLOWS.get(wid), TEMPLATES.get(tid)
    if wf is None:
        raise ApiError("The workflow is no longer loaded. Load it again.")
    if template is None:
        if tid.startswith("approved:"):
            templates(None, None)
            template = TEMPLATES.get(tid)
        if template is None:
            raise ApiError("The template is no longer loaded. Select it again.")
    if doc_type not in DOC_TYPES:
        raise ApiError(f"Unknown document type '{doc_type}'.")
    job_id = uuid.uuid4().hex[:12]
    job = JOBS[job_id] = {"id": job_id, "running": True, "log": [], "result": None, "error": None}
    threading.Thread(target=_run_job, args=(job, wf, doc_type, template, bool(body.get("use_ai", True))),
                     daemon=True).start()
    return job


@api.get("/jobs/{job_id}")
def job_status(_b, request):
    job = JOBS.get(request.path_params["job_id"])
    if not job:
        raise ApiError("Unknown job.", 404)
    return job


@api.get("/files/{name}")
def download(_b, request):
    path = safe_file(Path(OUTPUT_DIR), request.path_params["name"])
    return FileResponse(path, filename=path.name)


@api.get("/documents")
def documents(_b, _r):
    out = Path(OUTPUT_DIR)
    files = sorted(out.glob("*.docx"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"docx": f.name, "pdf": f.with_suffix(".pdf").name if f.with_suffix(".pdf").exists() else None,
             "modified": f.stat().st_mtime} for f in files]


app = api.app()

if __name__ == "__main__":
    serve(app, 8104)
