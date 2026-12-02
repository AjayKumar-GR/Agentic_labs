"""Crew routing: which technician crew should handle a work order?

Deterministic and modular: all the rules are the plain data tables below.
To change routing later, edit the tables - no other code needs to change.

Routing inputs: machine type, description text, urgency/safety classification,
and crew availability. There is no randomness anywhere.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from database.db import connect
from models.schemas import Urgency

ELECTRICAL = "Electrical Maintenance Crew"
MECHANICAL = "Mechanical Maintenance Crew"
CNC = "CNC Specialist Crew"
SAFETY = "Safety Response Crew"
GENERAL = "General Maintenance Crew"

# --- keyword tables (edit me) ------------------------------------------------
DESCRIPTION_KEYWORDS: dict[str, list[str]] = {
    ELECTRICAL: ["electrical", "wiring", "wire", "wires", "breaker", "fuse", "voltage", "flicker",
                 "short circuit", "circuit", "sensor", "relay", "contactor", "power supply",
                 "tripping", "overload", "winding", "panel"],
    CNC: ["cnc", "calibration", "calibrate", "spindle", "tooling", "tool offset", "axis",
          "tolerance", "precision", "misaligned", "misalignment", "toolpath"],
    MECHANICAL: ["hydraulic", "conveyor", "belt", "bearing", "motor", "gearbox", "pump", "press",
                 "roller", "vibration", "seized", "jammed", "leak", "pressure", "chain", "gear"],
}
MACHINE_TYPE_KEYWORDS: dict[str, list[str]] = {
    CNC: ["cnc", "lathe", "mill", "machining"],
    ELECTRICAL: ["electrical", "panel", "mcc", "sensor", "wiring", "transformer"],
    MECHANICAL: ["hydraulic", "press", "conveyor", "motor", "pump", "gearbox", "compressor",
                 "packaging", "molder", "molding"],
}
# Words that mean "ordinary upkeep" -> General crew for Routine work.
GENERIC_ROUTINE_WORDS = ["inspection", "inspect", "preventive", "preventative", "lubrication",
                         "lubricate", "minor", "routine", "cleaning", "housekeeping", "label",
                         "paint", "greasing", "scheduled"]
# Tie-break order when scores are equal (most specialised first).
TIE_BREAK = [CNC, ELECTRICAL, MECHANICAL]
MACHINE_TYPE_WEIGHT = 1   # machine type is a hint about the usual crew...
DESCRIPTION_WEIGHT = 2    # ...but what is actually WRONG (the description) counts double


@dataclass
class RouteDecision:
    crew_name: str
    rationale: str
    unavailable_warning: str | None = None   # set when the ideal crew is not available


def _count_hits(text: str, words: list[str]) -> int:
    return sum(1 for w in words if re.search(rf"(?<!\w){re.escape(w)}", text))


def preferred_crew(machine_type: str, description: str, urgency: Urgency,
                   safety_flag: bool) -> tuple[str, str]:
    """Ideal crew ignoring availability. Returns (crew_name, rationale)."""
    # Rule 1: anything safety related always goes to the Safety Response Crew.
    if safety_flag or urgency == Urgency.SAFETY_CRITICAL:
        return SAFETY, "Safety-critical work is always routed to the Safety Response Crew."

    desc, mtype = (description or "").lower(), (machine_type or "").lower()
    scores = {c: DESCRIPTION_WEIGHT * _count_hits(desc, DESCRIPTION_KEYWORDS[c])
                 + MACHINE_TYPE_WEIGHT * _count_hits(mtype, MACHINE_TYPE_KEYWORDS[c])
              for c in TIE_BREAK}

    # Rule 2: ordinary Routine upkeep with no CNC/electrical specialism -> General.
    if urgency == Urgency.ROUTINE:
        generic = _count_hits(desc, GENERIC_ROUTINE_WORDS) > 0
        if generic and scores[CNC] == 0 and scores[ELECTRICAL] == 0:
            return GENERAL, "Routine upkeep with no specialist system involved."

    best = max(TIE_BREAK, key=lambda c: (scores[c], -TIE_BREAK.index(c)))
    if scores[best] == 0:
        if urgency == Urgency.ROUTINE:
            return GENERAL, "Routine request with no specialist keywords."
        return MECHANICAL, "No specialist keywords; production-impacting issues default to Mechanical."
    shown = ", ".join(f"{c.split()[0]}={s}" for c, s in scores.items() if s)
    return best, f"Best specialty match for machine type and description (scores: {shown})."


def route_crew(machine_type: str, description: str, urgency: Urgency, safety_flag: bool,
               availability: dict[str, str] | None = None) -> RouteDecision:
    """Pick a crew, honouring availability.

    `availability` maps crew_name -> 'Available' / 'Unavailable'. If None, every
    crew is assumed available (handy for pure unit tests).
    """
    crew, why = preferred_crew(machine_type, description, urgency, safety_flag)
    if availability is None or availability.get(crew, "Available") == "Available":
        return RouteDecision(crew, why)

    # Preferred crew is unavailable: fall back to an available one but FLAG it clearly.
    fallbacks = [c for c in (MECHANICAL, ELECTRICAL, CNC, GENERAL) if c != crew]
    for alt in fallbacks:
        if availability.get(alt) == "Available":
            warn = (f"WARNING: ideal crew '{crew}' is currently Unavailable; "
                    f"fell back to '{alt}'. Reviewer should confirm.")
            return RouteDecision(alt, why + " " + warn, warn)
    warn = f"WARNING: ideal crew '{crew}' and all fallbacks are Unavailable."
    return RouteDecision(crew, why + " " + warn, warn)


# --- crew lookups (kept here so the "crew" concept lives in one module) ---------
def load_availability(db_path=None) -> dict[str, str]:
    with connect(db_path) as conn:
        return {r["crew_name"]: r["availability"]
                for r in conn.execute("SELECT crew_name, availability FROM technician_crews")}


def list_crews(db_path=None) -> list[dict]:
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM technician_crews ORDER BY crew_id")]


def find_crew(conn: sqlite3.Connection, ident) -> sqlite3.Row | None:
    """Look a crew up by numeric crew_id or by (case-insensitive) crew_name."""
    if ident is None:
        return None
    text = str(ident).strip()
    if text.isdigit():
        row = conn.execute("SELECT * FROM technician_crews WHERE crew_id = ?", (int(text),)).fetchone()
        if row:
            return row
    return conn.execute("SELECT * FROM technician_crews WHERE lower(crew_name) = lower(?)",
                        (text,)).fetchone()
