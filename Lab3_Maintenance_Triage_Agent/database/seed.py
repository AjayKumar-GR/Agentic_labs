"""Seed crews and sample work orders. Safe to run many times (repeatable).

Repeatability: every row has a fixed key (crew_name / work_order_id) and is written
with INSERT OR IGNORE, so a second run adds nothing. All data is fictional.

Run:  python -m database.seed
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from agent.classification import detect_safety
from database.db import connect, init_db, log_event, resolve_db_path, transaction

CREWS = [
    ("Electrical Maintenance Crew", "Electrical systems, panels, wiring, electrical faults",
     "Licensed industrial electricians (Shift A/B). Handles MCCs, control panels, sensors and motor electrical faults."),
    ("Mechanical Maintenance Crew", "Hydraulic presses, conveyors, motors, bearings, mechanical failures",
     "Millwrights and hydraulic technicians. Handles presses, conveyors, gearboxes, pumps and bearings."),
    ("CNC Specialist Crew", "CNC machines, calibration, precision equipment, tooling",
     "Machinists and controls techs certified on Okuma/Haas style controllers. Handles calibration and tooling."),
    ("Safety Response Crew", "Hazards, unsafe conditions, safety-critical incidents",
     "Cross-trained rapid-response team with EHS liaison. Makes areas safe first, then hands off repairs."),
    ("General Maintenance Crew", "Routine maintenance and minor repair work",
     "Maintenance technicians for PM rounds, lubrication, inspections, cleaning and minor repairs."),
]

# (id, machine_name, machine_type, location, description, submitted_by, hours_ago, status, assigned_crew)
# Open orders cover all three urgency classes; the last three are already-assigned history.
WORK_ORDERS = [
    ("WO-1001", "Hydraulic Press HP-04", "Hydraulic Press", "Press Shop - Bay 2",
     "Hydraulic press leaking oil onto the floor next to the operator station. Oil pooling is spreading.",
     "J. Alvarez", 30, "Open", None),
    ("WO-1002", "CNC Mill CNC-12", "CNC Machine", "Machining Cell A",
     "CNC machine requires calibration. X-axis offset is drifting about 0.05 mm on finished parts.",
     "P. Nowak", 52, "Open", None),
    ("WO-1003", "Conveyor CV-07", "Conveyor", "Assembly Line 3",
     "Conveyor stopped and production line is down. Belt has not moved since the start of shift.",
     "R. Okafor", 6, "Open", None),
    ("WO-1004", "Electrical Panel EP-3", "Electrical Panel", "Utility Room 1",
     "Electrical panel flickering intermittently; indicator lights dim and recover. Equipment still running.",
     "M. Chen", 20, "Open", None),
    ("WO-1005", "Stamping Press SP-02", "Stamping Press", "Press Shop - Bay 1",
     "Emergency stop button not responding when pressed during cycle test.",
     "D. Fischer", 4, "Open", None),
    ("WO-1006", "Drill Press DP-01", "Drill Press", "Fabrication Shop",
     "Machine guard damaged and operator reports possible injury risk when reaching for the workpiece.",
     "L. Haddad", 9, "Open", None),
    ("WO-1007", "Motor M-22", "Electric Motor", "Pump House",
     "Routine motor inspection due per the quarterly preventive maintenance schedule.",
     "S. Patel", 72, "Open", None),
    ("WO-1008", "Gearbox GB-05", "Gearbox", "Line 2 Drive Room",
     "Bearing noise from the gearbox but machine still operational. Noise is steady, no temperature rise.",
     "T. Brooks", 40, "Open", None),
    ("WO-1009", "Welding Station WS-3", "Welding Station", "Fabrication Shop",
     "Exposed wiring near an operator: cable insulation worn through at the torch connector.",
     "K. Ivanova", 3, "Open", None),
    ("WO-1010", "Conveyor CV-02", "Conveyor", "Packaging Hall",
     "Minor lubrication request for conveyor CV-02 support rollers.",
     "A. Moreau", 60, "Open", None),
    ("WO-1011", "Packaging Machine PK-01", "Packaging Machine", "Packaging Hall",
     "Packaging machine not starting; no response from the start button. Line halted since 07:40.",
     "N. Kim", 5, "Open", None),
    ("WO-1012", "Injection Molder IM-03", "Injection Molder", "Molding Area",
     "Temperature sensor fault on barrel zone 2 reading 0 C; machine running on manual setpoints.",
     "H. Lopez", 28, "Open", None),
    ("WO-1013", "Stamping Press SP-01", "Stamping Press", "Press Shop - Bay 1",
     "Operator reports a hand injury near the press after a pinch incident. First aid was called.",
     "E. Rossi", 1, "Open", None),
    ("WO-1014", "CNC Lathe CNL-03", "CNC Machine", "Machining Cell B",
     "CNC lathe tooling misalignment: machine halted after turret crash alarm; parts are out of tolerance.",
     "B. Tanaka", 12, "Open", None),
    ("WO-1015", "Air Compressor AC-01", "Air Compressor", "Utility Room 2",
     "Routine preventive maintenance inspection of the compressor: check filters, drive belt and oil level.",
     "S. Patel", 80, "Open", None),
    ("WO-1016", "Hydraulic Press HP-02", "Hydraulic Press", "Press Shop - Bay 3",
     "Hydraulic press pressure dropped to zero and the press will not cycle. Production stopped on this cell.",
     "J. Alvarez", 8, "Open", None),
    ("WO-1017", "Motor Control Cabinet MCC-2", "Electrical Panel", "Utility Room 1",
     "Smoke coming from the motor control cabinet with a burning smell. Operators evacuated the area.",
     "M. Chen", 2, "Open", None),
    ("WO-1018", "Press Shop Signage", "Facility", "Press Shop",
     "Touch-up paint and replace faded machine labels around the press shop. Cosmetic only.",
     "A. Moreau", 90, "Open", None),
    # --- already assigned (seed history so the "Assigned" section is populated) ---
    ("WO-0991", "Conveyor CV-04", "Conveyor", "Assembly Line 1",
     "Conveyor belt tracking off to one side; adjust tensioner.",
     "R. Okafor", 120, "Assigned", "Mechanical Maintenance Crew"),
    ("WO-0992", "CNC Mill CNC-08", "CNC Machine", "Machining Cell A",
     "Spindle probe calibration check after tool change.",
     "P. Nowak", 140, "In Progress", "CNC Specialist Crew"),
    ("WO-0993", "Lighting Circuit LC-9", "Electrical Panel", "Warehouse",
     "Replace failed breaker on warehouse lighting circuit.",
     "M. Chen", 200, "Completed", "Electrical Maintenance Crew"),
]


def seed_database(db_path=None) -> dict:
    """Create tables, then insert crews and work orders that are not already there."""
    init_db(db_path)
    now = datetime.now(timezone.utc)
    added_crews = added_orders = 0
    with connect(db_path) as conn:
        with transaction(conn):
            for name, specialty, desc in CREWS:
                added_crews += conn.execute(
                    "INSERT OR IGNORE INTO technician_crews (crew_name, specialty, description, availability) "
                    "VALUES (?,?,?, 'Available')", (name, specialty, desc)).rowcount
            for (wid, mname, mtype, loc, desc, by, hrs, status, crew) in WORK_ORDERS:
                created = (now - timedelta(hours=hrs)).isoformat(timespec="seconds")
                screen = detect_safety(desc)  # deterministic intake pre-screen
                is_open = status == "Open"
                inserted = conn.execute(
                    "INSERT OR IGNORE INTO work_orders (work_order_id, machine_name, machine_type, location, "
                    "description, submitted_by, created_at, status, urgency, assigned_crew, safety_flag, "
                    "approval_status, approved_by, approved_at, safety_keywords, recommended_crew, triaged_at, "
                    "triage_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (wid, mname, mtype, loc, desc, by, created, status,
                     "Safety Critical" if (is_open and screen.flagged) else (None if is_open else "Routine"),
                     crew, 1 if screen.flagged else 0,
                     "Pending Approval" if is_open else "Approved",
                     None if is_open else "Seed Lead", None if is_open else created,
                     json.dumps(screen.matches), crew, None if is_open else created,
                     None if is_open else "Seed data")).rowcount
                added_orders += inserted
                if inserted and not is_open:
                    conn.execute(
                        "INSERT OR IGNORE INTO assignment_history (work_order_id, assigned_crew, assigned_by, "
                        "assignment_timestamp, approval_reference) VALUES (?,?,?,?,?)",
                        (wid, crew, "Seed Lead", created, f"SEED-HISTORICAL-{wid}"))
                if inserted:
                    log_event(conn, wid, "seeded", "seed.py", "fictional sample data")
    with connect(db_path) as conn:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("technician_crews", "work_orders", "assignment_history")}
    counts.update(added_crews=added_crews, added_orders=added_orders)
    return counts


if __name__ == "__main__":
    result = seed_database()
    print(f"Database: {resolve_db_path()}")
    print(result)
