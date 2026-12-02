"""Lab 3 - Maintenance Work Order Triage, as a JSON API.

As in the Streamlit dashboard, this layer holds no business rules: it calls the
lab's work order service, triage agent and approval service, and the backend
decides what is allowed (assignment needs single-use human approval evidence).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from dotenv import load_dotenv

from _common import Api, ApiError, enter_lab, require, serve

LAB = enter_lab("Lab3_Maintenance_Triage_Agent")
load_dotenv(LAB / ".env")

from agent.triage_agent import TriageAgent, api_key_configured  # noqa: E402
from core import crew_router, work_order_service as wos  # noqa: E402
from core.approval_service import ApprovalError, reject_proposal  # noqa: E402
from database.db import resolve_db_path  # noqa: E402
from database.seed import seed_database  # noqa: E402

api = Api("lab3")
_job_lock = threading.Lock()
_job = {"running": False, "done": 0, "total": 0, "message": "", "kind": None}


def _order(o: dict) -> dict:
    o = dict(o)
    try:
        o["safety_keywords"] = json.loads(o.get("safety_keywords") or "[]")
    except json.JSONDecodeError:
        o["safety_keywords"] = []
    o["safety_flag"] = bool(o.get("safety_flag"))
    return o


@api.get("/status")
def status(_b, _r):
    import os
    return {"api_key": api_key_configured(),
            "model": os.environ.get("ANTHROPIC_MODEL", "").strip() or "claude-haiku-5-5",
            "database": str(resolve_db_path())}


@api.get("/dashboard")
def dashboard(_b, _r):
    crews = crew_router.list_crews()
    return {
        "metrics": wos.dashboard_metrics(),
        "queue": [_order(o) for o in wos.list_queue()],
        "assigned": [_order(o) for o in wos.list_assigned()],
        "crews": crews,
        "audit": wos.list_audit_log(50),
        "job": dict(_job),
    }


def _run_triage():
    def progress(done, total):
        _job.update(done=done, total=total, message=f"Analysed {done}/{total}")
    try:
        proposals = TriageAgent().triage(only_untriaged=True, progress=progress)
        _job.update(kind="success", message=f"Triage complete: {len(proposals)} proposal(s) created. "
                                            "Nothing has been assigned - review and approve below.")
    except Exception as exc:
        _job.update(kind="error", message=f"Triage failed: {type(exc).__name__}: {str(exc)[:200]}")
    finally:
        _job["running"] = False


@api.post("/triage")
def triage(_b, _r):
    with _job_lock:
        if _job["running"]:
            raise ApiError("Triage is already running.", 409)
        _job.update(running=True, done=0, total=0, kind=None, message="Calling MCP get_work_order_queue ...")
        threading.Thread(target=_run_triage, daemon=True).start()
    return dict(_job)


@api.get("/triage")
def triage_status(_b, _r):
    return dict(_job)


@api.post("/retriage")
def retriage(_b, _r):
    n = wos.reset_triage()
    return {"message": f"{n} open work order(s) marked for re-triage. Run triage to create new proposals."}


@api.post("/work-orders")
def create(body, _r):
    (description,) = require(body, "description")
    try:
        wid = wos.create_work_order(body.get("machine_name", ""), body.get("machine_type", ""),
                                    body.get("location", ""), description, body.get("submitted_by", "Operator"))
    except ValueError as exc:
        raise ApiError(str(exc))
    return {"work_order_id": wid, "message": f"{wid} submitted. Run triage to get a proposal."}


def _reviewer(body) -> str:
    reviewer = (body.get("reviewer") or "").strip()
    if not reviewer:
        raise ApiError("Enter your reviewer name first - it is recorded in the audit trail.")
    return reviewer


@api.post("/work-orders/{wid}/approve")
def approve(body, request):
    """Human clicked Approve -> backend approval -> MCP assignment -> confirm from the DB."""
    wid, reviewer = request.path_params["wid"], _reviewer(body)
    order = wos.get_work_order(wid)
    if not order:
        raise ApiError(f"Work order '{wid}' does not exist.", 404)
    if not order["triaged_at"] or not order["recommended_crew"]:
        raise ApiError("Run triage on this work order before approving it.")
    try:
        result = TriageAgent().assign_after_approval(wid, order["recommended_crew"], reviewer)
    except ApprovalError as exc:
        raise ApiError(f"Approval refused: {exc}")
    if not result.get("success"):
        raise ApiError(f"Not assigned: {result.get('error')}")
    row = wos.get_work_order(wid)  # independent read-back from SQLite
    if row and row["assigned_crew"] == result["assigned_crew"] and row["status"] == "Assigned":
        return {"message": f"{wid} assigned to {row['assigned_crew']} "
                           f"(confirmed in database, approved by {row['approved_by']})."}
    raise ApiError("The tool reported success but the database does not confirm it. Check the audit trail.", 500)


@api.post("/work-orders/{wid}/crew")
def change_crew(body, request):
    wid, reviewer = request.path_params["wid"], _reviewer(body)
    (crew,) = require(body, "crew")
    try:
        new = wos.change_proposed_crew(wid, crew, reviewer)
    except ApprovalError as exc:
        raise ApiError(str(exc))
    return {"message": f"{wid}: proposal changed to {new}. Not assigned yet - approve to assign."}


@api.post("/work-orders/{wid}/reject")
def reject(body, request):
    wid, reviewer = request.path_params["wid"], _reviewer(body)
    try:
        reject_proposal(wid, reviewer, body.get("reason") or "Rejected from dashboard")
    except ApprovalError as exc:
        raise ApiError(str(exc))
    return {"message": f"{wid}: proposal rejected. No assignment written; the work order stays in the queue."}


@api.post("/reset")
def reset(body, _r):
    if body.get("confirm") is not True:
        raise ApiError("Confirm that all current data will be deleted.")
    if _job["running"]:
        raise ApiError("Wait for triage to finish first.", 409)
    p = Path(resolve_db_path())
    if p.exists():
        p.unlink()
    seed_database()
    return {"message": "Demo database reset to the original seed data."}


app = api.app(on_startup=seed_database)  # idempotent: creates tables and fills missing sample data

if __name__ == "__main__":
    serve(app, 8103)
