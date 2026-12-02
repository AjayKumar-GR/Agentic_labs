"""Queue ordering: Safety Critical > Production Stopping > Routine, regardless of timestamps."""
from core import work_order_service as wos

RANK = {"Safety Critical": 0, "Production Stopping": 1, "Routine": 2}


def mk(wid, urgency, created, safety=0):
    return {"work_order_id": wid, "urgency": urgency, "created_at": created, "safety_flag": safety}


def test_safety_critical_first_even_when_newest():
    orders = [mk("A", "Routine", "2025-01-01T00:00:00"), mk("B", "Production Stopping", "2025-01-02T00:00:00"),
              mk("C", "Safety Critical", "2025-12-31T00:00:00", 1)]
    assert [o["work_order_id"] for o in wos.sort_queue(orders)] == ["C", "B", "A"]


def test_oldest_first_within_category():
    orders = [mk("new", "Routine", "2025-02-01"), mk("old", "Routine", "2025-01-01")]
    assert [o["work_order_id"] for o in wos.sort_queue(orders)] == ["old", "new"]


def test_safety_flag_outranks_a_wrong_urgency_column():
    orders = [mk("R", "Production Stopping", "2025-01-01"), mk("S", "Routine", "2025-06-01", safety=1)]
    assert wos.sort_queue(orders)[0]["work_order_id"] == "S"


def test_untriaged_sits_between_production_and_routine():
    orders = [mk("R", "Routine", "2025-01-01"), mk("U", None, "2025-03-01"), mk("P", "Production Stopping", "2025-04-01")]
    assert [o["work_order_id"] for o in wos.sort_queue(orders)] == ["P", "U", "R"]


def test_real_queue_is_sorted_by_priority(db):
    # mark every open order as triaged with rules so all urgencies are populated
    from agent.triage_agent import TriageAgent
    agent = TriageAgent(llm_client=None, db_path=db); agent.llm = None
    agent.triage()
    queue = wos.list_queue(db_path=db)
    ranks = [RANK[o["urgency"]] for o in queue]
    assert ranks == sorted(ranks) and ranks[0] == 0 and ranks[-1] == 2
    safety_ids = [o["work_order_id"] for o in queue if o["urgency"] == "Safety Critical"]
    assert len(safety_ids) >= 5 and [o["urgency"] for o in queue[:len(safety_ids)]] == ["Safety Critical"] * len(safety_ids)


def test_prescreen_places_safety_first_before_any_triage(db):
    queue = wos.list_queue(db_path=db)
    top = [o for o in queue if o["safety_flag"]]
    assert top and [o["work_order_id"] for o in queue[:len(top)]] == [o["work_order_id"] for o in top]


def test_new_hazardous_work_order_is_prescreened_to_the_top(db):
    wid = wos.create_work_order("Lathe", "Lathe", "Shop", "Guard missing, operator at risk", "Op", db)
    queue = wos.list_queue(db_path=db)
    assert wos.get_work_order(wid, db)["urgency"] == "Safety Critical"
    assert wid in [o["work_order_id"] for o in queue if o["safety_flag"]]
    assert queue[0]["safety_flag"] == 1


def test_metrics_counts(db):
    m = wos.dashboard_metrics(db)
    assert m["total_open"] == 18 and m["safety_critical"] >= 5 and m["assigned"] == 3
