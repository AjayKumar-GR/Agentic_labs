"""Dashboard widget tests. The app runs headlessly; nothing calls Claude."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from database.db import connect

APP = str(Path(__file__).resolve().parent.parent / "app.py")
CNC, ELEC, MECH = "CNC Specialist Crew", "Electrical Maintenance Crew", "Mechanical Maintenance Crew"


def propose(db, wo, crew):
    with connect(db) as conn:
        conn.execute("UPDATE work_orders SET recommended_crew=?, triaged_at='2025-01-01T00:00:00+00:00' "
                     "WHERE work_order_id=?", (crew, wo))


def crew_box(at, wo):
    return next(s for s in at.selectbox if s.key.startswith(f"pick_{wo}"))


def test_crew_dropdown_follows_a_proposal_made_after_the_page_loaded(db):
    at = AppTest.from_file(APP, default_timeout=60).run()      # card first drawn untriaged
    propose(db, "WO-1002", CNC)                                # triage happens
    at.run()
    assert crew_box(at, "WO-1002").value == CNC
    propose(db, "WO-1002", MECH)                               # a re-triage proposes someone else
    at.run()
    assert crew_box(at, "WO-1002").value == MECH


def test_crew_dropdown_keeps_the_reviewers_pick_until_the_proposal_changes(db):
    propose(db, "WO-1002", CNC)
    at = AppTest.from_file(APP, default_timeout=60).run()
    crew_box(at, "WO-1002").select(ELEC).run()
    at.run()
    assert crew_box(at, "WO-1002").value == ELEC
