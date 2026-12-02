"""Work order reads, queue sorting, proposal storage and dashboard metrics.

Nothing in this module can assign a crew. Assignment lives ONLY in
assignment_service.py (and is reachable only through the approval gate).
"""
from __future__ import annotations

import json
import re

from agent.classification import detect_safety
from core.approval_service import ApprovalError, invalidate_approvals
from core.crew_router import find_crew
from database.db import connect, log_event, transaction, utc_now
from models.schemas import URGENCY_RANK, TriageProposal, Urgency

UNTRIAGED_RANK = 1.5   # see priority_rank()


# ---------------------------------------------------------------- reading ----
def get_work_order(work_order_id: str, db_path=None) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM work_orders WHERE work_order_id=?", (work_order_id,)).fetchone()
        return dict(row) if row else None


def priority_rank(order: dict) -> float:
    """Sort rank: 0 Safety Critical, 1 Production Stopping, 2 Routine.

    * safety_flag=1 ALWAYS ranks 0, whatever the `urgency` column says
      (defence in depth against a bad write).
    * Not-yet-triaged, non-safety orders rank 1.5: they might be production
      stopping, so they sit above Routine rather than being buried.
    """
    if order.get("safety_flag") or order.get("urgency") == Urgency.SAFETY_CRITICAL.value:
        return 0
    if not order.get("urgency"):
        return UNTRIAGED_RANK
    return URGENCY_RANK[Urgency(order["urgency"])]


def sort_queue(orders: list[dict]) -> list[dict]:
    """PRIORITY RULE: (1) urgency rank, (2) oldest submission first, (3) id.

    The key is fixed: there is no user-selectable sort, so safety-critical
    items can never be demoted or hidden.
    """
    return sorted(orders, key=lambda o: (priority_rank(o), o["created_at"], o["work_order_id"]))


def list_queue(status: str = "Open", include_triaged: bool = True, limit: int = 100,
               db_path=None) -> list[dict]:
    """Unassigned work orders in priority order (what get_work_order_queue returns)."""
    sql = "SELECT * FROM work_orders WHERE assigned_crew IS NULL AND status = ?"
    if not include_triaged:
        sql += " AND triaged_at IS NULL"
    with connect(db_path) as conn:
        rows = [dict(r) for r in conn.execute(sql, (status,))]
    return sort_queue(rows)[: max(1, int(limit))]


def list_assigned(db_path=None) -> list[dict]:
    """Work orders that have a crew, joined with the audit record of the assignment."""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT w.*, h.assignment_timestamp, h.assigned_by, h.approval_reference "
            "FROM work_orders w LEFT JOIN assignment_history h USING (work_order_id) "
            "WHERE w.assigned_crew IS NOT NULL ORDER BY h.assignment_timestamp DESC")
        return [dict(r) for r in rows]


def list_assignment_history(db_path=None) -> list[dict]:
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM assignment_history ORDER BY assignment_timestamp DESC, assignment_id DESC")]


def list_audit_log(limit: int = 50, db_path=None) -> list[dict]:
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM audit_log ORDER BY event_id DESC LIMIT ?", (limit,))]


def dashboard_metrics(db_path=None) -> dict:
    with connect(db_path) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM work_orders")]
    open_orders = [r for r in rows if r["status"] == "Open" and not r["assigned_crew"]]

    def n(u: Urgency) -> int:
        return sum(1 for r in open_orders if priority_rank(r) == URGENCY_RANK[u])

    return {
        "total_open": len(open_orders),
        "safety_critical": n(Urgency.SAFETY_CRITICAL),
        "production_stopping": n(Urgency.PRODUCTION_STOPPING),
        "routine": n(Urgency.ROUTINE),
        "untriaged": sum(1 for r in open_orders if not r["triaged_at"]),
        "awaiting_approval": sum(1 for r in open_orders if r["approval_status"] == "Pending Approval"),
        "assigned": sum(1 for r in rows if r["assigned_crew"]),
    }


# ----------------------------------------------------------------- writing ---
def create_work_order(machine_name: str, machine_type: str, location: str, description: str,
                      submitted_by: str, db_path=None, created_at: str | None = None) -> str:
    """Operator submits a work order. A deterministic safety PRE-SCREEN runs at intake,
    so a hazardous request is already flagged Safety Critical before any AI has looked."""
    if not description or not description.strip():
        raise ValueError("Description is required.")
    screen = detect_safety(description)
    with connect(db_path) as conn:
        with transaction(conn):
            nums = [int(m.group(1)) for (wid,) in conn.execute("SELECT work_order_id FROM work_orders")
                    if (m := re.fullmatch(r"WO-(\d+)", wid))]
            wo_id = f"WO-{(max(nums) + 1) if nums else 1001}"
            conn.execute(
                "INSERT INTO work_orders (work_order_id, machine_name, machine_type, location, "
                "description, submitted_by, created_at, status, urgency, safety_flag, safety_keywords) "
                "VALUES (?,?,?,?,?,?,?, 'Open', ?, ?, ?)",
                (wo_id, machine_name.strip() or "Unknown", machine_type.strip() or "Unknown",
                 location.strip() or "Unknown", description.strip(), submitted_by.strip() or "Operator",
                 created_at or utc_now(),
                 Urgency.SAFETY_CRITICAL.value if screen.flagged else None,
                 1 if screen.flagged else 0, json.dumps(screen.matches)))
            log_event(conn, wo_id, "work_order_created", submitted_by or "Operator",
                      "safety pre-screen: " + ("FLAGGED " + ", ".join(screen.matches) if screen.flagged else "clear"))
    return wo_id


def apply_safety_prescreen(db_path=None) -> int:
    """Flag any open, untriaged order whose text trips the safety screen. Idempotent."""
    changed = 0
    with connect(db_path) as conn:
        with transaction(conn):
            for r in conn.execute("SELECT work_order_id, description FROM work_orders "
                                  "WHERE status='Open' AND assigned_crew IS NULL AND safety_flag=0").fetchall():
                s = detect_safety(r["description"])
                if s.flagged:
                    conn.execute("UPDATE work_orders SET safety_flag=1, urgency='Safety Critical', "
                                 "safety_keywords=? WHERE work_order_id=?",
                                 (json.dumps(s.matches), r["work_order_id"]))
                    changed += 1
    return changed


def save_proposal(p: TriageProposal, db_path=None, actor: str = "triage-agent") -> None:
    """Store the agent's proposal. This is NOT an assignment: it only fills the
    'proposal' columns and sets approval_status back to Pending. Any earlier approval
    is invalidated because the proposal changed."""
    with connect(db_path) as conn:
        with transaction(conn):
            cur = conn.execute(
                "UPDATE work_orders SET urgency=?, safety_flag=?, recommended_crew=?, ai_reasoning=?, "
                "production_impact=?, confidence=?, triage_source=?, triaged_at=?, safety_keywords=?, "
                "approval_status='Pending Approval', proposal_modified_by=NULL "
                "WHERE work_order_id=? AND status='Open' AND assigned_crew IS NULL",
                (p.urgency.value, 1 if p.safety_flag else 0, p.recommended_crew, p.reasoning,
                 p.production_impact, p.confidence, p.triage_source, utc_now(),
                 json.dumps(p.safety_keywords), p.work_order_id))
            if cur.rowcount != 1:
                raise ValueError(f"{p.work_order_id} is not an open, unassigned work order.")
            invalidate_approvals(conn, p.work_order_id, "proposal changed (re-triage)")
            log_event(conn, p.work_order_id, "triaged", actor,
                      f"urgency={p.urgency.value} crew={p.recommended_crew} source={p.triage_source}")


def reset_triage(db_path=None) -> int:
    """Mark all open orders as untriaged so the agent re-processes them (keeps safety flags)."""
    with connect(db_path) as conn:
        with transaction(conn):
            cur = conn.execute("UPDATE work_orders SET triaged_at=NULL WHERE status='Open' AND assigned_crew IS NULL")
            return cur.rowcount


def change_proposed_crew(work_order_id: str, crew: str | int, changed_by: str, db_path=None) -> str:
    """Human picks a different crew. This ONLY changes the proposal.

    It does not assign anything, and it invalidates any earlier approval - a new
    explicit Approve click is required before the assignment tool will accept it.
    """
    if not changed_by or not changed_by.strip():
        raise ApprovalError("A reviewer name is required to change the proposal.")
    with connect(db_path) as conn:
        with transaction(conn):
            wo = conn.execute("SELECT * FROM work_orders WHERE work_order_id=?", (work_order_id,)).fetchone()
            if wo is None:
                raise ApprovalError(f"Work order '{work_order_id}' does not exist.")
            if wo["status"] != "Open" or wo["assigned_crew"]:
                raise ApprovalError(f"{work_order_id} is already assigned.")
            crew_row = find_crew(conn, crew)
            if crew_row is None:
                raise ApprovalError(f"Crew '{crew}' does not exist.")
            if crew_row["availability"] != "Available":
                raise ApprovalError(f"Crew '{crew_row['crew_name']}' is not available.")
            conn.execute("UPDATE work_orders SET recommended_crew=?, approval_status='Pending Approval', "
                         "proposal_modified_by=? WHERE work_order_id=?",
                         (crew_row["crew_name"], changed_by.strip(), work_order_id))
            invalidate_approvals(conn, work_order_id, "proposal changed by reviewer")
            log_event(conn, work_order_id, "proposal_changed", changed_by.strip(),
                      f"{wo['recommended_crew']} -> {crew_row['crew_name']}")
    return crew_row["crew_name"]
