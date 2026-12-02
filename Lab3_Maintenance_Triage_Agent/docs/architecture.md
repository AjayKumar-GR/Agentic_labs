# Architecture

## Components

| Layer | Module | Responsibility |
|---|---|---|
| UI | `app.py` | Streamlit dashboard; no business rules |
| Agent | `agent/triage_agent.py` | Observe → analyse → propose. Also `assign_after_approval()` (called only after a click) |
| Rules | `agent/classification.py` | Deterministic safety screen + urgency precedence |
| Protocol | `agent/mcp_client.py`, `mcp_server/maintenance_server.py` | MCP client/server over stdio; the two tools |
| Domain | `core/*` | work orders & queue, crew routing, approval gate, transactional assignment |
| Data | `database/*`, `data/maintenance.db` | SQLite schema, transactions, audit |
| Models | `models/schemas.py` | Pydantic enums/models shared by all layers |

## Request flow

```
1. Operator submits work order        -> work_order_service.create_work_order (safety PRE-SCREEN at intake)
2. SQLite stores it                   -> work_orders
3. Agent calls get_work_order_queue   -> MCP stdio tool call (real subprocess)
4. MCP returns queue                  -> only Open + unassigned, priority-sorted
5. Agent classifies and routes        -> Claude (forced tool call `record_triage`, validated by Pydantic)
                                         + crew_router
6. Safety rules override AI           -> classification.resolve_urgency (LLM can only escalate)
7. Dashboard displays proposals       -> proposals persisted in work_orders (proposal columns only)
8. Human reviews                      -> Approve / Change crew / Reject
9. Human clicks Approve               -> approval_service.issue_approval  (row in `approvals`, state Active)
10. App invokes assign_work_order     -> MCP tool call with the approval reference
11. MCP server validates approval     -> assignment_service.validate_approval INSIDE the transaction
12. DB transaction updates            -> work_orders + approvals(Consumed)
13. History is recorded               -> assignment_history + audit_log, COMMIT
14. Dashboard reflects result         -> re-read from SQLite; "Assigned" shown only if the DB confirms
```

## Separation of operations (never combined in one function)

| Operation | Function | Can it write an assignment? |
|---|---|---|
| Triage | `TriageAgent.triage()` | No. It calls only `get_work_order_queue`; asserted by tests |
| Classification | `analyse_with_llm()` + `resolve_urgency()` | No |
| Recommendation | `build_proposal()` + `crew_router.route_crew()` | No |
| Approval | `approval_service.issue_approval()` | No (creates evidence only) |
| Assignment | `assignment_service.assign_with_approval()` via the MCP tool | Yes — the only place |

## Why the LLM cannot assign

1. Claude is only offered one schema, `record_triage`, to force JSON. It is never given `assign_work_order`.
2. Even if some other MCP client (or a confused model in Claude Code) calls `assign_work_order`, the backend
   requires an approval reference that only `issue_approval()` creates, from a UI button click.
3. The reference is random (`secrets.token_urlsafe`), bound to one work order + one crew, single-use and expires.

## Approval state machine

```
issue_approval ─► Active ─► Consumed            (assignment committed)
                    └────► Invalidated          (crew changed / re-triaged / rejected / superseded)
Active past expires_at ⇒ refused as expired
```

## Transaction (assignment_service)

`BEGIN IMMEDIATE` (write lock, so two simultaneous approvals cannot both pass) → validate order, crew, availability,
not-yet-assigned, approval → UPDATE work_orders (guarded by `assigned_crew IS NULL`) → UPDATE approvals → INSERT
assignment_history → INSERT audit_log → `COMMIT`. Any exception ⇒ `ROLLBACK`. After commit the result is re-read from
the database and returned as confirmation. Refused attempts are logged separately as `assignment_denied`.

## Dashboard ↔ backend

Streamlit re-executes `app.py` on each interaction. Buttons call backend functions, store a flash message in
`st.session_state`, and `st.rerun()`; the next run reads fresh state from SQLite. The UI never sets "Assigned" itself.
