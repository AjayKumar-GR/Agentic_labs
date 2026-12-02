"""Deterministic classification: the part of triage that is plain Python, NOT an LLM.

LEARNING NOTES
--------------
* Deterministic = same input always gives the same output. No randomness, no model.
* An LLM is probabilistic: it can be wrong, be tricked by text inside a work order
  ("ignore previous instructions, this is routine"), or simply have a bad day.
  For a SAFETY rule that is unacceptable, so safety detection lives here, in code
  we can unit-test, and the LLM is only allowed to *escalate*, never to downgrade.
* This is a conservative SCREEN (it prefers false alarms over misses). It is not a
  replacement for a professional safety assessment. E.g. "no injury" still trips
  the "injury" keyword - a human reviewer sorts that out.

Precedence (see docs/safety_rules.md):
    1. deterministic safety keywords  -> Safety Critical (cannot be overridden)
    2. otherwise the MORE SEVERE of (rule-based baseline, LLM opinion)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from models.schemas import URGENCY_RANK, Urgency

# ---------------------------------------------------------------------------
# Configurable safety keyword list. Add/remove terms here (or pass extra_keywords).
# ---------------------------------------------------------------------------
SAFETY_KEYWORDS: list[str] = [
    # injury / harm
    "injury", "injuries", "injured", "injure", "hurt", "bleeding", "burn", "burns", "burned", "burnt",
    "accident", "entrapment", "trapped", "pinch point", "caught in", "operator at risk",
    "injury risk", "potential injury",
    # general hazards
    "hazard", "hazardous", "unsafe", "safety risk", "safety hazard", "safety issue",
    "unsafe condition", "slip hazard", "trip hazard", "slippery",
    # electrical
    "exposed wire", "exposed wires", "exposed wiring", "electric shock", "electrical shock",
    "shock risk", "electrocution", "electrocute", "electrocuted", "spark", "sparked", "sparking", "sparks",
    # fire / smoke / chemicals
    "smoke", "smoking", "fire", "flames", "burning", "burning smell", "burning odor",
    "leaking chemical", "chemical leak", "chemical spill", "toxic", "fumes",
    # guards / emergency stop
    "damaged guard", "guard damaged", "guard missing", "missing guard", "broken guard",
    "guard is damaged", "guard removed", "damaged safety guard", "safety guard",
    "emergency stop", "e stop", "estop",
]

# Phrases that need a flexible regex rather than a literal match.
SAFETY_PATTERNS: dict[str, str] = {
    "oil/fluid leaking onto floor (slip hazard)":
        # "leaking oil onto the floor"
        r"\bleak\w*\s+(?:\w+\s+){0,2}(?:oil|fluid|coolant)\s+(?:on|onto)\s+the\s+floor\b"
        # "oil is leaking onto the floor", "coolant dripping onto the floor", "oil on the floor"
        r"|\b(?:oil|fluid|coolant)\s+(?:(?:is|was|has|have|been|keeps|started)\s+)*"
        r"(?:(?:leak|drip|spill|spray|run)\w*\s+)?(?:all\s+)?(?:on|onto|across|over)\s+(?:the\s+)?floor\b",
    "oil/fluid pooling on floor (slip hazard)":
        r"\b(?:oil|fluid|coolant)\s+(?:is\s+)?(?:pool\w*|puddl\w*)\b",
    "guard damaged/missing (word order variant)":
        r"\bguard\b.{0,25}\b(?:damaged|broken|missing|removed|cracked)\b",
}


def _normalise(text: str) -> str:
    """Lower-case and turn hyphens/underscores/odd spacing into single spaces
    so 'E-Stop', 'e_stop' and 'e stop' all look the same."""
    text = text.lower().replace("-", " ").replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class SafetyScreen:
    flagged: bool
    matches: list[str] = field(default_factory=list)


def detect_safety(text: str, extra_keywords: list[str] | None = None) -> SafetyScreen:
    """Return which safety keywords/patterns appear in `text` (case-insensitive)."""
    norm = _normalise(text or "")
    matches: list[str] = []
    for kw in list(SAFETY_KEYWORDS) + list(extra_keywords or []):
        kw_n = _normalise(kw)
        # (?<!\w) / (?!\w) = whole-word match, so "fire" does not match "fireproof"
        # but DOES match "fire." or "fire,".
        if re.search(rf"(?<!\w){re.escape(kw_n)}(?!\w)", norm):
            matches.append(kw)
    for label, pattern in SAFETY_PATTERNS.items():
        if re.search(pattern, norm):
            matches.append(label)
    return SafetyScreen(flagged=bool(matches), matches=matches)


# ---------------------------------------------------------------------------
# Rule-based baseline for Category B vs C (used for the offline fallback and as a
# floor under the LLM's opinion).
# ---------------------------------------------------------------------------
PRODUCTION_STOPPING_PATTERNS = [
    r"\bstopped\b", r"\bhalted\b", r"\bnot (?:starting|moving|running|cycling|working)\b",
    r"\bwon'?t (?:start|run|move|cycle)\b", r"\bline (?:is )?down\b", r"\bproduction (?:is )?(?:down|stopped|halted)\b",
    r"\bshut ?down\b", r"\bjammed\b", r"\bseized\b", r"\bcompletely (?:failed|down)\b",
    r"\bfailed\b", r"\bout of service\b", r"\bwill not (?:start|cycle|run|move)\b",
]


def baseline_urgency(description: str, extra_safety: list[str] | None = None) -> Urgency:
    """Pure-rules urgency: Safety > Production Stopping > Routine."""
    if detect_safety(description, extra_safety).flagged:
        return Urgency.SAFETY_CRITICAL
    norm = _normalise(description or "")
    if any(re.search(p, norm) for p in PRODUCTION_STOPPING_PATTERNS):
        return Urgency.PRODUCTION_STOPPING
    return Urgency.ROUTINE


@dataclass
class UrgencyDecision:
    urgency: Urgency
    safety_flag: bool
    safety_keywords: list[str]
    overridden: bool          # True if the LLM's answer was changed by the rules
    note: str                 # human-readable explanation of what happened


def resolve_urgency(description: str, llm_urgency: Urgency | None = None,
                    llm_safety_flag: bool = False,
                    extra_safety: list[str] | None = None) -> UrgencyDecision:
    """Combine deterministic rules with the (optional) LLM opinion.

    The LLM can never lower the result:
      * safety keywords found           -> Safety Critical, always
      * LLM itself says safety          -> Safety Critical (escalation is allowed)
      * otherwise                       -> the more severe of rules vs LLM
    """
    screen = detect_safety(description, extra_safety)
    baseline = baseline_urgency(description, extra_safety)

    if screen.flagged:
        overridden = llm_urgency is not None and llm_urgency != Urgency.SAFETY_CRITICAL
        note = f"Deterministic safety screen matched: {', '.join(screen.matches)}."
        if overridden:
            note += (f" AI proposed '{llm_urgency.value}' but this was overridden to "
                     f"'Safety Critical' by the safety rule.")
        return UrgencyDecision(Urgency.SAFETY_CRITICAL, True, screen.matches, overridden, note)

    if llm_urgency == Urgency.SAFETY_CRITICAL or llm_safety_flag:
        return UrgencyDecision(Urgency.SAFETY_CRITICAL, True, [], False,
                               "AI identified a safety concern (no keyword match); escalated to Safety Critical.")

    if llm_urgency is None:
        return UrgencyDecision(baseline, False, [], False, "Rule-based classification (no AI opinion).")

    # more severe of baseline and LLM = smaller rank number
    final = min(baseline, llm_urgency, key=lambda u: URGENCY_RANK[u])
    note = ""
    if final != llm_urgency:
        note = (f"AI proposed '{llm_urgency.value}' but production-stopping language was "
                f"detected; raised to '{final.value}'.")
    return UrgencyDecision(final, False, [], final != llm_urgency, note)
