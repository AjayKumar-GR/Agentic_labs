-- Schema for the county permit database.
-- application_date is stored as ISO text (YYYY-MM-DD) so that normal text
-- comparison and SQLite date functions (strftime, date) work correctly.
CREATE TABLE IF NOT EXISTS permits (
    permit_id        TEXT PRIMARY KEY,          -- e.g. PRM-2026-0001
    applicant_name   TEXT NOT NULL,             -- fictional person or company
    permit_type      TEXT NOT NULL,             -- Building, Electrical, Plumbing, ...
    application_date TEXT NOT NULL,             -- YYYY-MM-DD
    status           TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Under Review')),
    county           TEXT NOT NULL,
    description      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_permits_date ON permits(application_date);
