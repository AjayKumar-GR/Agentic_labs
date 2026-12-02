from core import work_order_service as wos
from core.approval_service import issue_approval
from core.assignment_service import assign_with_approval
from database.db import connect

MECH = "Mechanical Maintenance Crew"


def approved(db, wo="WO-1003", crew=MECH):
    with connect(db) as conn:
        conn.execute("UPDATE work_orders SET recommended_crew=? WHERE work_order_id=?", (crew, wo))
    return issue_approval(wo, crew, "Lead", db)["approval_reference"]


def test_assignment_writes_to_work_orders(db):
    ref = approved(db)
    assert assign_with_approval("WO-1003", MECH, ref, db)["success"]
    wo = wos.get_work_order("WO-1003", db)
    assert (wo["assigned_crew"], wo["status"], wo["approval_status"], wo["approved_by"]) == \
           (MECH, "Assigned", "Approved", "Lead")
    assert wo["approved_at"]


def test_assignment_history_is_recorded(db):
    ref = approved(db)
    before = len(wos.list_assignment_history(db))
    assign_with_approval("WO-1003", MECH, ref, db)
    hist = wos.list_assignment_history(db)
    assert len(hist) == before + 1
    row = next(h for h in hist if h["work_order_id"] == "WO-1003")
    assert row["assigned_crew"] == MECH and row["assigned_by"] == "Lead" and row["approval_reference"] == ref
    assert row["assignment_timestamp"]


def test_audit_log_records_approval_and_assignment(db):
    ref = approved(db)
    assign_with_approval("WO-1003", MECH, ref, db)
    events = {e["event_type"] for e in wos.list_audit_log(100, db) if e["work_order_id"] == "WO-1003"}
    assert {"approval_issued", "crew_assigned"} <= events


def test_assignment_is_transactional_rolls_back_on_failure(db):
    """Force the LAST step (history insert) to fail; everything earlier must be undone."""
    ref = approved(db)
    with connect(db) as conn:
        conn.execute("CREATE TRIGGER boom BEFORE INSERT ON assignment_history "
                     "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END")
    r = assign_with_approval("WO-1003", MECH, ref, db)
    assert not r["success"] and "rolled back" in r["error"]
    wo = wos.get_work_order("WO-1003", db)
    assert wo["assigned_crew"] is None and wo["status"] == "Open" and wo["approval_status"] == "Pending Approval"
    with connect(db) as conn:
        assert conn.execute("SELECT state FROM approvals WHERE approval_reference=?", (ref,)).fetchone()[0] == "Active"
        assert conn.execute("SELECT COUNT(*) FROM assignment_history WHERE work_order_id='WO-1003'").fetchone()[0] == 0
        conn.execute("DROP TRIGGER boom")
    # work order is still awaiting assignment and the same approval still works once the fault is gone
    assert assign_with_approval("WO-1003", MECH, ref, db)["success"]


def test_duplicate_assignment_is_prevented(db):
    ref = approved(db)
    assert assign_with_approval("WO-1003", MECH, ref, db)["success"]
    ref2_ok = False
    try:
        approved(db)       # cannot even obtain a second approval for an assigned order
    except Exception:
        ref2_ok = True
    assert ref2_ok
    r = assign_with_approval("WO-1003", MECH, ref, db)
    assert not r["success"] and "already assigned" in r["error"]
    with connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM assignment_history WHERE work_order_id='WO-1003'").fetchone()[0] == 1


def test_database_blocks_duplicate_history_row(db):
    import sqlite3, pytest
    ref = approved(db)
    assign_with_approval("WO-1003", MECH, ref, db)
    with connect(db) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO assignment_history (work_order_id, assigned_crew, assigned_by, "
                     "assignment_timestamp, approval_reference) VALUES ('WO-1003', 'x', 'y', 'z', 'w')")


def test_invalid_crew_is_rejected(db):
    ref = approved(db)
    r = assign_with_approval("WO-1003", "Imaginary Crew", ref, db)
    assert not r["success"] and "does not exist" in r["error"]
    assert wos.get_work_order("WO-1003", db)["assigned_crew"] is None


def test_nonexistent_work_order_is_rejected(db):
    r = assign_with_approval("WO-9999", MECH, "APR-x", db)
    assert not r["success"] and "does not exist" in r["error"]


def test_unavailable_crew_is_rejected(db):
    ref = approved(db)
    with connect(db) as conn:
        conn.execute("UPDATE technician_crews SET availability='Unavailable' WHERE crew_name=?", (MECH,))
    r = assign_with_approval("WO-1003", MECH, ref, db)
    assert not r["success"] and "not available" in r["error"]


def test_crew_can_be_given_by_numeric_id(db):
    ref = approved(db)
    with connect(db) as conn:
        cid = conn.execute("SELECT crew_id FROM technician_crews WHERE crew_name=?", (MECH,)).fetchone()[0]
    assert assign_with_approval("WO-1003", str(cid), ref, db)["success"]


def test_denied_attempts_are_audited(db):
    assign_with_approval("WO-1003", MECH, "APR-forged", db)
    assert any(e["event_type"] == "assignment_denied" for e in wos.list_audit_log(50, db))
