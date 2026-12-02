"""The ONLY code that writes a crew assignment.

It is called by exactly one caller: the `assign_work_order` MCP tool.

LEARNING NOTES - how the database transaction works
---------------------------------------------------
Everything below happens between BEGIN IMMEDIATE and COMMIT:

    1. validate work order, crew, availability, not-already-assigned, approval
    2. UPDATE work_orders           (assigned_crew, status, approval fields)
    3. UPDATE approvals -> Consumed (single use)
    4. INSERT assignment_history    (audit trail)
    5. INSERT audit_log

If ANY step raises (bad approval, constraint violation, crash...) we ROLLBACK:
the database looks exactly as if nothing had been attempted. There is never a
"half assigned" work order or a history row without a matching assignment.
"""
from __future__ import annotations

from core.approval_service import ApprovalError, validate_approval
from core.crew_router import find_crew
from database.db import connect, log_event, transaction, utc_now


class AssignmentError(Exception):
    pass


def assign_with_approval(work_order_id: str, crew: str | int, approval_reference: str | None,
                         db_path=None) -> dict:
    """Validate approval and write the assignment atomically.

    Never raises for business-rule failures: returns {"success": False, "error": ...}
    so the MCP tool can hand the reason back to the caller. The work order is left
    untouched (still awaiting assignment) on every failure.
    """
    attempted_by = "unknown"
    try:
        with connect(db_path) as conn:
            with transaction(conn):
                wo = conn.execute("SELECT * FROM work_orders WHERE work_order_id=?",
                                  (work_order_id,)).fetchone()
                if wo is None:
                    raise AssignmentError(f"Work order '{work_order_id}' does not exist.")
                crew_row = find_crew(conn, crew)
                if crew_row is None:
                    raise AssignmentError(f"Crew '{crew}' does not exist.")
                if crew_row["availability"] != "Available":
                    raise AssignmentError(f"Crew '{crew_row['crew_name']}' is not available.")
                if wo["status"] != "Open" or wo["assigned_crew"]:
                    raise AssignmentError(f"{work_order_id} is already assigned "
                                          f"(to '{wo['assigned_crew']}'); duplicate assignment refused.")

                # ---- THE APPROVAL GATE (backend-enforced) ----
                approval = validate_approval(conn, approval_reference, work_order_id, crew_row["crew_id"])
                attempted_by = approval["approved_by"]
                now = utc_now()

                cur = conn.execute(
                    "UPDATE work_orders SET assigned_crew=?, status='Assigned', approval_status='Approved', "
                    "approved_by=?, approved_at=? WHERE work_order_id=? AND assigned_crew IS NULL "
                    "AND status='Open'",
                    (crew_row["crew_name"], approval["approved_by"], approval["approved_at"], work_order_id))
                if cur.rowcount != 1:
                    raise AssignmentError("Work order changed during assignment; nothing was written.")
                cur = conn.execute(
                    "UPDATE approvals SET state='Consumed', state_changed_at=?, state_reason='used for assignment' "
                    "WHERE approval_reference=? AND state='Active'", (now, approval["approval_reference"]))
                if cur.rowcount != 1:
                    raise AssignmentError("Approval could not be consumed; nothing was written.")
                conn.execute(
                    "INSERT INTO assignment_history (work_order_id, assigned_crew, assigned_by, "
                    "assignment_timestamp, approval_reference) VALUES (?,?,?,?,?)",
                    (work_order_id, crew_row["crew_name"], approval["approved_by"], now,
                     approval["approval_reference"]))
                log_event(conn, work_order_id, "crew_assigned", approval["approved_by"],
                          f"crew={crew_row['crew_name']} ref={approval['approval_reference']}")
            # transaction committed here
    except (AssignmentError, ApprovalError) as exc:
        _log_denial(work_order_id, crew, attempted_by, str(exc), db_path)
        return {"success": False, "work_order_id": work_order_id, "error": str(exc),
                "message": "No assignment was written; the work order is still awaiting assignment."}
    except Exception as exc:  # DB error: the transaction has been rolled back by transaction()
        _log_denial(work_order_id, crew, attempted_by, f"database error: {type(exc).__name__}", db_path)
        return {"success": False, "work_order_id": work_order_id,
                "error": f"Database error ({type(exc).__name__}); transaction rolled back.",
                "message": "No assignment was written; the work order is still awaiting assignment."}

    # Read the row back AFTER commit: the confirmation comes from the database, not from our variables.
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT w.work_order_id, w.assigned_crew, w.status, w.approval_status, h.assignment_timestamp, "
            "h.assigned_by, h.approval_reference FROM work_orders w JOIN assignment_history h "
            "USING (work_order_id) WHERE w.work_order_id=?", (work_order_id,)).fetchone()
    if row is None:
        return {"success": False, "work_order_id": work_order_id,
                "error": "Post-commit verification failed.", "message": "Assignment could not be confirmed."}
    return {"success": True, "work_order_id": row["work_order_id"], "assigned_crew": row["assigned_crew"],
            "status": row["status"], "approval_status": row["approval_status"],
            "assigned_by": row["assigned_by"], "assignment_timestamp": row["assignment_timestamp"],
            "approval_reference": row["approval_reference"], "message": "Assignment written and confirmed."}


def _log_denial(work_order_id, crew, actor, reason, db_path) -> None:
    """Record a refused attempt (separate tiny transaction, after the failed one rolled back)."""
    try:
        with connect(db_path) as conn:
            with transaction(conn):
                exists = conn.execute("SELECT 1 FROM work_orders WHERE work_order_id=?",
                                      (work_order_id,)).fetchone()
                log_event(conn, work_order_id if exists else None, "assignment_denied", actor,
                          f"requested_crew={crew} reason={reason}"[:500])
    except Exception:
        pass  # auditing a denial must never turn into a second failure
