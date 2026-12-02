from core import crew_router, work_order_service as wos
from database.db import connect
from database.seed import seed_database


def test_database_creation_has_all_tables(db):
    with connect(db) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"work_orders", "technician_crews", "assignment_history", "approvals", "audit_log"} <= tables


def test_seed_has_at_least_15_work_orders_and_5_crews(db):
    with connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] >= 15
        assert conn.execute("SELECT COUNT(*) FROM technician_crews").fetchone()[0] == 5


def test_seed_is_repeatable_without_duplicates(db):
    before = seed_database(db)
    again = seed_database(db)
    assert again["added_orders"] == 0 and again["added_crews"] == 0
    assert again["work_orders"] == before["work_orders"]


def test_work_order_retrieval(db):
    wo = wos.get_work_order("WO-1003", db)
    assert wo["machine_name"] == "Conveyor CV-07" and wo["status"] == "Open"
    assert wos.get_work_order("WO-NOPE", db) is None


def test_queue_contains_only_open_unassigned(db):
    queue = wos.list_queue(db_path=db)
    assert queue and all(o["status"] == "Open" and o["assigned_crew"] is None for o in queue)
    assert "WO-0991" not in {o["work_order_id"] for o in queue}


def test_crew_retrieval(db):
    names = {c["crew_name"] for c in crew_router.list_crews(db)}
    assert names == {"Electrical Maintenance Crew", "Mechanical Maintenance Crew", "CNC Specialist Crew",
                     "Safety Response Crew", "General Maintenance Crew"}


def test_seed_assignment_history_exists(db):
    hist = wos.list_assignment_history(db)
    assert len(hist) == 3 and all(h["approval_reference"].startswith("SEED-") for h in hist)


def test_seed_covers_all_urgency_classes_via_rules(db):
    from agent.classification import baseline_urgency
    from models.schemas import Urgency
    found = {baseline_urgency(o["description"]) for o in wos.list_queue(db_path=db)}
    assert found == set(Urgency)


def test_database_rejects_invalid_urgency(db):
    import sqlite3, pytest
    with connect(db) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE work_orders SET urgency='Whenever' WHERE work_order_id='WO-1001'")
