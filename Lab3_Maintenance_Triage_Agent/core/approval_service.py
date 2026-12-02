"""The APPROVAL GATE.

LEARNING NOTES
--------------
Human-in-the-Loop (HITL): the AI may *recommend*; only a human may *authorise*.
Authorisation is represented as an **approval record** in the database:

    approval_reference  random, unguessable token (secrets.token_urlsafe)
    work_order_id       the ONE work order it covers
    crew_id             the ONE crew it covers
    state               Active -> Consumed (single use)  or  Active -> Invalidated

`issue_approval()` is only called by the dashboard when a person clicks Approve.
The assignment tool (the only writer of crew assignments) calls
`validate_approval()` inside its own database transaction, so the check cannot be
bypassed by the UI, by the LLM, or by calling the MCP tool directly. The LLM is
never given a way to create approvals (there is no MCP tool for it), and it
cannot guess a valid random token.
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from core.crew_router import find_crew
from database.db import connect, log_event, transaction, utc_now

APPROVAL_TTL_MINUTES = 15   # stale approvals stop working


class ApprovalError(Exception):
    """Raised when approval evidence is missing, wrong, stale or already used."""


# ---------------------------------------------------------------------------
def issue_approval(work_order_id: str, crew: str | int, approved_by: str,
                   db_path=None, ttl_minutes: int = APPROVAL_TTL_MINUTES) -> dict:
    """Record an explicit human approval of (work order, crew).

    Rules enforced here:
      * reviewer name must be non-empty (auditable)
      * the work order must exist, be Open and unassigned, and have been triaged
      * the crew must exist, be Available, and be the CURRENT proposed crew
        (so a changed crew must be re-proposed, then approved)
      * any earlier Active approval for this work order is invalidated
    """
    if not approved_by or not approved_by.strip():
        raise ApprovalError("A reviewer name is required to approve.")
    with connect(db_path) as conn:
        with transaction(conn):
            wo = conn.execute("SELECT * FROM work_orders WHERE work_order_id = ?",
                              (work_order_id,)).fetchone()
            if wo is None:
                raise ApprovalError(f"Work order '{work_order_id}' does not exist.")
            if wo["status"] != "Open" or wo["assigned_crew"]:
                raise ApprovalError(f"{work_order_id} is already assigned; nothing to approve.")
            if not wo["recommended_crew"]:
                raise ApprovalError(f"{work_order_id} has no proposal yet; run triage first.")
            crew_row = find_crew(conn, crew)
            if crew_row is None:
                raise ApprovalError(f"Crew '{crew}' does not exist.")
            if crew_row["availability"] != "Available":
                raise ApprovalError(f"Crew '{crew_row['crew_name']}' is not available.")
            if crew_row["crew_name"] != wo["recommended_crew"]:
                raise ApprovalError(
                    f"Crew '{crew_row['crew_name']}' is not the current proposal "
                    f"('{wo['recommended_crew']}'). Propose it first, then approve.")

            invalidate_approvals(conn, work_order_id, "superseded by a newer approval")
            ref = "APR-" + secrets.token_urlsafe(16)
            now = datetime.now(timezone.utc)
            conn.execute(
                "INSERT INTO approvals (approval_reference, work_order_id, crew_id, crew_name, "
                "approved_by, approved_at, expires_at, state) VALUES (?,?,?,?,?,?,?, 'Active')",
                (ref, work_order_id, crew_row["crew_id"], crew_row["crew_name"], approved_by.strip(),
                 now.isoformat(timespec="seconds"),
                 (now + timedelta(minutes=ttl_minutes)).isoformat(timespec="seconds")))
            log_event(conn, work_order_id, "approval_issued", approved_by.strip(),
                      f"crew={crew_row['crew_name']} ref={ref}")
    return {"approval_reference": ref, "work_order_id": work_order_id,
            "crew_name": crew_row["crew_name"], "approved_by": approved_by.strip()}


def validate_approval(conn: sqlite3.Connection, approval_reference: str | None,
                      work_order_id: str, crew_id: int) -> sqlite3.Row:
    """Check approval evidence. Raises ApprovalError with a precise reason.

    Called INSIDE the assignment transaction. Does not change anything itself.
    """
    if not approval_reference or not str(approval_reference).strip():
        raise ApprovalError("Missing approval reference: assignment requires human approval.")
    row = conn.execute("SELECT * FROM approvals WHERE approval_reference = ?",
                       (str(approval_reference).strip(),)).fetchone()
    if row is None:
        raise ApprovalError("Unknown approval reference: no such human approval exists.")
    if row["work_order_id"] != work_order_id:
        raise ApprovalError(f"Approval was issued for a different work order "
                            f"({row['work_order_id']}), not {work_order_id}.")
    if row["crew_id"] != crew_id:
        raise ApprovalError(f"Approval was issued for a different crew "
                            f"({row['crew_name']}), not the requested crew.")
    if row["state"] == "Consumed":
        raise ApprovalError("Approval has already been used (approvals are single-use).")
    if row["state"] == "Invalidated":
        raise ApprovalError(f"Approval was invalidated ({row['state_reason']}); approve again.")
    if row["expires_at"] < utc_now():
        raise ApprovalError("Approval has expired; approve again.")
    return row


def invalidate_approvals(conn: sqlite3.Connection, work_order_id: str, reason: str) -> int:
    """Kill all Active approvals for a work order (call inside a transaction)."""
    cur = conn.execute(
        "UPDATE approvals SET state='Invalidated', state_changed_at=?, state_reason=? "
        "WHERE work_order_id=? AND state='Active'", (utc_now(), reason, work_order_id))
    return cur.rowcount


def reject_proposal(work_order_id: str, rejected_by: str, reason: str = "", db_path=None) -> None:
    """Human rejects the proposal. No assignment is written; the order stays visible."""
    if not rejected_by or not rejected_by.strip():
        raise ApprovalError("A reviewer name is required to reject.")
    with connect(db_path) as conn:
        with transaction(conn):
            wo = conn.execute("SELECT status, assigned_crew FROM work_orders WHERE work_order_id=?",
                              (work_order_id,)).fetchone()
            if wo is None:
                raise ApprovalError(f"Work order '{work_order_id}' does not exist.")
            if wo["status"] != "Open" or wo["assigned_crew"]:
                raise ApprovalError(f"{work_order_id} is already assigned and cannot be rejected.")
            invalidate_approvals(conn, work_order_id, "proposal rejected")
            conn.execute("UPDATE work_orders SET approval_status='Rejected' WHERE work_order_id=?",
                         (work_order_id,))
            log_event(conn, work_order_id, "proposal_rejected", rejected_by.strip(), reason)
