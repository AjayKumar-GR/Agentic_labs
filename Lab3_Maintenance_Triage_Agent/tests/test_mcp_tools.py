"""MCP tool tests: in-process calls of the tool functions + a REAL stdio client/server round trip."""
from agent.mcp_client import MaintenanceMCPClient
from core import work_order_service as wos
from core.approval_service import issue_approval
from database.db import connect
from mcp_server import maintenance_server as srv

MECH = "Mechanical Maintenance Crew"


def propose(db, wo, crew):
    with connect(db) as conn:
        conn.execute("UPDATE work_orders SET recommended_crew=? WHERE work_order_id=?", (crew, wo))


def test_get_work_order_queue_retrieves_real_data(db):
    res = srv.get_work_order_queue()
    assert res["success"] and res["count"] == 18
    ids = {o["work_order_id"] for o in res["work_orders"]}
    assert "WO-1003" in ids and "WO-0991" not in ids          # assigned seed orders are not in the queue
    first = res["work_orders"][0]
    assert first["safety_flag"] == 1                           # safety first
    assert {"machine_name", "description", "location", "created_at", "status"} <= set(first)


def test_get_work_order_queue_reflects_database_changes(db):
    wos.create_work_order("Test Lathe", "Lathe", "Bay 9", "Spindle not turning", "Tester", db)
    assert srv.get_work_order_queue()["count"] == 19


def test_get_work_order_queue_only_untriaged_filter(db):
    with connect(db) as conn:
        conn.execute("UPDATE work_orders SET triaged_at='2025-01-01' WHERE work_order_id='WO-1003'")
    ids = {o["work_order_id"] for o in srv.get_work_order_queue(include_triaged=False)["work_orders"]}
    assert "WO-1003" not in ids


def test_invalid_status_filter_is_rejected(db):
    assert not srv.get_work_order_queue(status="Bogus")["success"]


def test_assign_work_order_refuses_unauthorized_write(db):
    propose(db, "WO-1003", MECH)
    res = srv.assign_work_order("WO-1003", MECH, "APR-made-up-by-an-llm")
    assert not res["success"]
    assert wos.get_work_order("WO-1003", db)["assigned_crew"] is None


def test_assign_work_order_refuses_empty_approval(db):
    assert not srv.assign_work_order("WO-1003", MECH, "")["success"]


def test_assign_work_order_succeeds_only_with_valid_approval_and_writes_db(db):
    propose(db, "WO-1003", MECH)
    ref = issue_approval("WO-1003", MECH, "Lead", db)["approval_reference"]
    res = srv.assign_work_order("WO-1003", MECH, ref)
    assert res["success"] and res["assigned_crew"] == MECH
    with connect(db) as conn:       # independent read: the tool really wrote to SQLite
        row = conn.execute("SELECT assigned_crew, status FROM work_orders WHERE work_order_id='WO-1003'").fetchone()
        assert tuple(row) == (MECH, "Assigned")
        assert conn.execute("SELECT COUNT(*) FROM assignment_history WHERE work_order_id='WO-1003'").fetchone()[0] == 1


# ---- real MCP protocol over stdio (spawns mcp_server as a subprocess) ----------
def test_stdio_server_exposes_exactly_two_tools(db):
    assert sorted(MaintenanceMCPClient(db).list_tools()) == ["assign_work_order", "get_work_order_queue"]


def test_stdio_round_trip_read_then_blocked_write_then_approved_write(db):
    client = MaintenanceMCPClient(db)
    queue = client.get_work_order_queue()
    assert queue["success"] and queue["count"] == 18
    propose(db, "WO-1003", MECH)
    blocked = client.assign_work_order("WO-1003", MECH, "APR-forged")
    assert not blocked["success"] and wos.get_work_order("WO-1003", db)["assigned_crew"] is None
    ref = issue_approval("WO-1003", MECH, "Lead", db)["approval_reference"]
    ok = client.assign_work_order("WO-1003", MECH, ref)
    assert ok["success"] and wos.get_work_order("WO-1003", db)["assigned_crew"] == MECH
