from core.crew_router import CNC, ELECTRICAL, GENERAL, MECHANICAL, SAFETY, route_crew
from models.schemas import Urgency

SC, PS, RT = Urgency.SAFETY_CRITICAL, Urgency.PRODUCTION_STOPPING, Urgency.ROUTINE


def test_electrical_issue_routes_to_electrical():
    assert route_crew("Electrical Panel", "Electrical panel flickering, breaker tripping", RT, False).crew_name == ELECTRICAL


def test_hydraulic_press_routes_to_mechanical():
    assert route_crew("Hydraulic Press", "Press pressure dropped, will not cycle", PS, False).crew_name == MECHANICAL


def test_cnc_calibration_routes_to_cnc():
    assert route_crew("CNC Machine", "CNC machine requires calibration", RT, False).crew_name == CNC


def test_safety_incident_routes_to_safety_crew_even_for_cnc():
    assert route_crew("CNC Machine", "CNC guard damaged, injury risk", SC, True).crew_name == SAFETY


def test_routine_inspection_routes_to_general():
    assert route_crew("Electric Motor", "Routine motor inspection", RT, False).crew_name == GENERAL
    assert route_crew("Conveyor", "Minor lubrication request", RT, False).crew_name == GENERAL


def test_bearing_noise_routes_to_mechanical():
    assert route_crew("Gearbox", "Bearing noise but still operational", RT, False).crew_name == MECHANICAL


def test_temperature_sensor_routes_to_electrical():
    assert route_crew("Injection Molder", "Temperature sensor fault on zone 2", RT, False).crew_name == ELECTRICAL


def test_routing_is_deterministic():
    results = {route_crew("Conveyor", "Conveyor stopped, belt not moving", PS, False).crew_name for _ in range(20)}
    assert results == {MECHANICAL}


def test_unavailable_crew_is_flagged_and_not_silently_recommended():
    avail = {c: "Available" for c in (ELECTRICAL, MECHANICAL, CNC, SAFETY, GENERAL)}
    avail[CNC] = "Unavailable"
    d = route_crew("CNC Machine", "CNC machine requires calibration", RT, False, avail)
    assert d.crew_name != CNC and d.unavailable_warning and "Unavailable" in d.unavailable_warning


def test_all_unavailable_still_flags():
    avail = {c: "Unavailable" for c in (ELECTRICAL, MECHANICAL, CNC, SAFETY, GENERAL)}
    d = route_crew("Conveyor", "Conveyor stopped", PS, False, avail)
    assert d.unavailable_warning
