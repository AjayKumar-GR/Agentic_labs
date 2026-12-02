# Safety rules

## 1. Keyword detection
`agent/classification.py → SAFETY_KEYWORDS` (plus regex `SAFETY_PATTERNS`). Matching is case-insensitive,
hyphen/underscore tolerant (`E-Stop` = `e stop`) and whole-word (`fire` matches "fire risk", not "fireproof").
Required terms covered include: injury/injured/hurt, hazard, unsafe, safety risk, exposed wire, electric shock,
smoke, fire, leaking chemical / chemical leak, damaged guard / guard missing, emergency stop, entrapment, burns,
bleeding, accident, operator at risk — plus variants (spark/sparking, burn/burning, electrocuted, fumes, slip hazard,
oil leaking or pooling on the floor…).
Extend the list by editing it or passing `extra_keywords` to `detect_safety()`.

It is a **conservative screen**: it prefers false alarms to misses (e.g. "no injury reported" still flags). It does
not replace a professional safety assessment.

## 2. Safety override
Whenever a keyword matches: `safety_flag = True`, `urgency = Safety Critical`, crew = Safety Response Crew —
regardless of what the LLM said. If the LLM disagreed, the proposal's reasoning states: *"AI proposed 'Routine' but
this was overridden…"*. Tests: `tests/test_classification.py`, `tests/test_agent.py`.

## 3. Classification precedence
1. Deterministic safety match → Safety Critical (final).
2. AI says Safety Critical or sets `safety_flag` → Safety Critical (AI may escalate).
3. Otherwise the **more severe** of (rule baseline, AI) — so "conveyor stopped" can't be downgraded to Routine.
4. No AI available → rules only, labelled "Rules only (…)".

LLM output is parsed into a Pydantic model; invalid urgency, missing fields or confidence outside 0–1 ⇒ rejected and the
rules-only path is used. An invented crew name is never used.

## 4. Safety-critical prioritisation
* Intake pre-screen flags hazardous orders the moment they are submitted.
* Queue order is fixed: Safety Critical → Production Stopping → Routine, oldest first within a level. No user-selectable
  sort exists, so nothing can demote safety items. `safety_flag = 1` ranks first even if the `urgency` column were wrong.
* Cards use an icon, the words "SAFETY CRITICAL / SAFETY HAZARD FLAGGED", a heavy border and tinted background (not
  colour alone).

## 5. Assignment restrictions
`assign_work_order` refuses: unknown work order, unknown or unavailable crew, already-assigned order, missing or
invalid approval. Nothing is partially written.

## 6. Approval enforcement
Approval = `approvals` row: bound to one work order and one crew, issued only by an explicit Approve click, single-use,
expires in 15 minutes, invalidated by crew change / re-triage / rejection / a newer approval. Validation happens in the
backend inside the assignment transaction — the UI is not the protection.

## 7. Audit history
`assignment_history` (who/what/when/approval reference; unique per work order) and `audit_log` (triaged, proposal
changed, rejected, approval issued, crew assigned, assignment denied). The app never updates or deletes audit rows.
