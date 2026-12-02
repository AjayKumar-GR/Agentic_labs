"""Approval gate tests. `propose()` simulates the agent having stored a proposal."""
import pytest

from core import work_order_service as wos
from core.approval_service import ApprovalError, issue_approval, reject_proposal
from core.assignment_service import assign_with_approval
from database.db import connect

MECH, ELEC, SAFETY = "Mechanical Maintenance Crew", "Electrical Maintenance Crew", "Safety Response Crew"


def propose(db, wo, crew):
    with connect(db) as conn:
        conn.execute("UPDATE work_orders SET recommended_crew=?, triaged_at='2025-01-01T00:00:00+00:00' "
                     "WHERE work_order_id=?", (crew, wo))


def assigned_crew(db, wo):
    return wos.get_work_order(wo, db)["assigned_crew"]


def test_unapproved_assignment_is_rejected(db):
    propose(db, "WO-1003", MECH)
    r = assign_with_approval("WO-1003", MECH, "APR-not-a-real-reference", db)
    assert not r["success"] and "Unknown approval" in r["error"]
    assert assigned_crew(db, "WO-1003") is None


def test_missing_approval_reference_is_rejected(db):
    propose(db, "WO-1003", MECH)
    for ref in (None, "", "   "):
        r = assign_with_approval("WO-1003", MECH, ref, db)
        assert not r["success"] and "Missing approval" in r["error"]
    assert assigned_crew(db, "WO-1003") is None


def test_approval_for_wrong_work_order_is_rejected(db):
    propose(db, "WO-1003", MECH); propose(db, "WO-1016", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    r = assign_with_approval("WO-1016", MECH, a["approval_reference"], db)
    assert not r["success"] and "different work order" in r["error"]
    assert assigned_crew(db, "WO-1016") is None and assigned_crew(db, "WO-1003") is None


def test_approval_for_wrong_crew_is_rejected(db):
    propose(db, "WO-1003", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    r = assign_with_approval("WO-1003", ELEC, a["approval_reference"], db)
    assert not r["success"] and "different crew" in r["error"]
    assert assigned_crew(db, "WO-1003") is None


def test_approval_is_single_use(db):
    propose(db, "WO-1003", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    assert assign_with_approval("WO-1003", MECH, a["approval_reference"], db)["success"]
    again = assign_with_approval("WO-1003", MECH, a["approval_reference"], db)
    assert not again["success"]          # refused (already assigned / approval consumed)
    with connect(db) as conn:
        assert conn.execute("SELECT state FROM approvals WHERE approval_reference=?",
                            (a["approval_reference"],)).fetchone()[0] == "Consumed"


def test_consumed_approval_cannot_be_reused_on_another_order_either(db):
    propose(db, "WO-1003", MECH); propose(db, "WO-1016", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    assign_with_approval("WO-1003", MECH, a["approval_reference"], db)
    assert not assign_with_approval("WO-1016", MECH, a["approval_reference"], db)["success"]


def test_changed_crew_requires_new_approval(db):
    propose(db, "WO-1003", MECH)
    old = issue_approval("WO-1003", MECH, "Lead", db)
    wos.change_proposed_crew("WO-1003", ELEC, "Lead", db)           # proposal changes
    # old approval is invalidated and could never authorise Electrical anyway
    r = assign_with_approval("WO-1003", ELEC, old["approval_reference"], db)
    assert not r["success"]
    r2 = assign_with_approval("WO-1003", MECH, old["approval_reference"], db)
    assert not r2["success"] and "invalidated" in r2["error"]
    assert assigned_crew(db, "WO-1003") is None                     # change alone assigned nothing
    new = issue_approval("WO-1003", ELEC, "Lead", db)               # explicit second approval
    ok = assign_with_approval("WO-1003", ELEC, new["approval_reference"], db)
    assert ok["success"] and ok["assigned_crew"] == ELEC            # the CHANGED crew is what is assigned


def test_cannot_approve_crew_that_is_not_the_current_proposal(db):
    propose(db, "WO-1003", MECH)
    with pytest.raises(ApprovalError, match="not the current proposal"):
        issue_approval("WO-1003", ELEC, "Lead", db)


def test_reviewer_name_required(db):
    propose(db, "WO-1003", MECH)
    with pytest.raises(ApprovalError):
        issue_approval("WO-1003", MECH, "  ", db)


def test_rejected_proposal_does_not_result_in_assignment(db):
    propose(db, "WO-1003", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    reject_proposal("WO-1003", "Lead", "wrong crew", db)
    r = assign_with_approval("WO-1003", MECH, a["approval_reference"], db)
    assert not r["success"] and "invalidated" in r["error"]
    wo = wos.get_work_order("WO-1003", db)
    assert wo["assigned_crew"] is None and wo["approval_status"] == "Rejected" and wo["status"] == "Open"
    assert "WO-1003" in {o["work_order_id"] for o in wos.list_queue(db_path=db)}   # still visible


def test_rejected_order_can_be_reviewed_and_approved_again(db):
    propose(db, "WO-1003", MECH)
    reject_proposal("WO-1003", "Lead", "", db)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    assert assign_with_approval("WO-1003", MECH, a["approval_reference"], db)["success"]


def test_retriage_invalidates_previous_approval(db):
    from models.schemas import TriageProposal, Urgency
    propose(db, "WO-1003", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db)
    wos.save_proposal(TriageProposal(work_order_id="WO-1003", machine_name="x", description="d",
                                     urgency=Urgency.PRODUCTION_STOPPING, safety_flag=False,
                                     recommended_crew=MECH, reasoning="r"), db)
    assert not assign_with_approval("WO-1003", MECH, a["approval_reference"], db)["success"]


def test_expired_approval_is_rejected(db):
    propose(db, "WO-1003", MECH)
    a = issue_approval("WO-1003", MECH, "Lead", db, ttl_minutes=-1)
    r = assign_with_approval("WO-1003", MECH, a["approval_reference"], db)
    assert not r["success"] and "expired" in r["error"]


def test_approved_assignment_succeeds(db):
    propose(db, "WO-1005", SAFETY)
    a = issue_approval("WO-1005", SAFETY, "Lead", db)
    r = assign_with_approval("WO-1005", SAFETY, a["approval_reference"], db)
    assert r["success"] and r["assigned_crew"] == SAFETY and r["approval_status"] == "Approved"
    assert assigned_crew(db, "WO-1005") == SAFETY
