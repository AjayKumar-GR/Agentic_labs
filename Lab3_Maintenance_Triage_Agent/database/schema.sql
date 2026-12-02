-- ============================================================================
-- Lab 3 schema (SQLite)
-- The 3 tables required by the lab: work_orders, technician_crews, assignment_history
-- Two supporting tables I added (explained in docs/architecture.md):
--   approvals  : single-use, work-order+crew-bound approval evidence (the "approval gate")
--   audit_log  : append-only log of every triage / change / reject / approve / assign / denial
-- CHECK constraints make the database itself refuse invalid enum values.
-- ============================================================================

CREATE TABLE IF NOT EXISTS technician_crews (
    crew_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    crew_name     TEXT NOT NULL UNIQUE,
    specialty     TEXT NOT NULL,
    description   TEXT,
    availability  TEXT NOT NULL DEFAULT 'Available'
                  CHECK (availability IN ('Available', 'Unavailable'))
);

CREATE TABLE IF NOT EXISTS work_orders (
    work_order_id    TEXT PRIMARY KEY,               -- e.g. WO-1001
    machine_name     TEXT NOT NULL,
    machine_type     TEXT NOT NULL,
    location         TEXT NOT NULL,
    description      TEXT NOT NULL,
    submitted_by     TEXT NOT NULL,
    created_at       TEXT NOT NULL,                  -- ISO-8601 UTC
    status           TEXT NOT NULL DEFAULT 'Open'
                     CHECK (status IN ('Open', 'Assigned', 'In Progress', 'Completed')),
    urgency          TEXT
                     CHECK (urgency IS NULL OR urgency IN
                            ('Safety Critical', 'Production Stopping', 'Routine')),
    recommended_crew TEXT,                           -- the CURRENT proposal (AI or human-changed)
    assigned_crew    TEXT,                           -- only ever written by the assignment transaction
    safety_flag      INTEGER NOT NULL DEFAULT 0 CHECK (safety_flag IN (0, 1)),
    approval_status  TEXT NOT NULL DEFAULT 'Pending Approval'
                     CHECK (approval_status IN
                            ('Pending Approval', 'Approved', 'Rejected', 'Not Required')),
    approved_by      TEXT,
    approved_at      TEXT,
    -- extra columns that persist the AI proposal so the dashboard and approval gate share it
    ai_reasoning        TEXT,
    production_impact   TEXT,
    confidence          REAL,
    triage_source       TEXT,                        -- 'AI + safety rules' or 'Rules only (...)'
    triaged_at          TEXT,                        -- NULL = not yet triaged by the agent
    safety_keywords     TEXT,                        -- JSON list of deterministic matches
    proposal_modified_by TEXT                        -- set when a human changed the crew
);

CREATE TABLE IF NOT EXISTS assignment_history (
    assignment_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    work_order_id        TEXT NOT NULL REFERENCES work_orders(work_order_id),
    assigned_crew        TEXT NOT NULL,
    assigned_by          TEXT NOT NULL,
    assignment_timestamp TEXT NOT NULL,
    approval_reference   TEXT NOT NULL
);
-- Defence in depth: even if application code had a bug, the DB cannot hold two
-- assignment records for one work order.
CREATE UNIQUE INDEX IF NOT EXISTS ux_assignment_once ON assignment_history(work_order_id);

CREATE TABLE IF NOT EXISTS approvals (
    approval_reference TEXT PRIMARY KEY,             -- random, unguessable token
    work_order_id      TEXT NOT NULL REFERENCES work_orders(work_order_id),
    crew_id            INTEGER NOT NULL REFERENCES technician_crews(crew_id),
    crew_name          TEXT NOT NULL,
    approved_by        TEXT NOT NULL,
    approved_at        TEXT NOT NULL,
    expires_at         TEXT NOT NULL,
    state              TEXT NOT NULL DEFAULT 'Active'
                       CHECK (state IN ('Active', 'Consumed', 'Invalidated')),
    state_changed_at   TEXT,
    state_reason       TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    event_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    work_order_id TEXT,
    event_type    TEXT NOT NULL,
    actor         TEXT NOT NULL,
    details       TEXT,
    event_time    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_wo_status ON work_orders(status);
CREATE INDEX IF NOT EXISTS ix_approvals_wo ON approvals(work_order_id, state);
