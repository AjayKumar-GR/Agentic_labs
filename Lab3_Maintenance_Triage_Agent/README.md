# Lab 3 — Maintenance Work Order Triage Agent

An AI agent that reads maintenance work orders, classifies urgency, flags safety hazards, recommends a
technician crew — and then **waits for a human to approve** before any crew is assigned.

> Domain: Manufacturing · Concepts: multi-tool orchestration (MCP) and Human-in-the-Loop approval

---

## 1. Scenario

Machine operators submit requests all day ("hydraulic press leaking oil", "emergency stop not responding",
"conveyor stopped"). A maintenance lead needs them triaged: what is dangerous, what stops production, what can
wait, and which crew should go. The agent does the analysis; **the human decides**.

## 2. Concepts you should be able to explain (interview cheat-sheet)

| Question | Answer |
|---|---|
| **What is an AI agent?** | A program that works toward a goal by *observing* (reading data through tools), *reasoning* (LLM + rules), and *acting through tools*, in a loop it controls. Here: read queue → analyse → classify → recommend → hand to a human. |
| **How is it different from a chatbot?** | A chatbot turns text into text. This agent calls tools against a real database, validates the model's output with code, and produces structured records other systems consume. |
| **What is multi-tool orchestration?** | One workflow that coordinates several tools in order: a *read* tool (`get_work_order_queue`) feeds the analysis, then a *write* tool (`assign_work_order`) is used only at the end, after approval. |
| **Why two tools?** | One read, one write. Keeping them separate means the dangerous capability (write) can be locked behind an approval gate, while reading stays free. Exactly two keeps the surface small and auditable. |
| **Tool vs MCP server?** | A *tool* is one callable capability (name + typed inputs + description). An *MCP server* is a process that hosts tools and speaks the standard Model Context Protocol so any client (this app, Claude Code…) can discover and call them. |
| **How does the agent get the queue?** | `TriageAgent.fetch_queue()` starts the MCP server over stdio and calls `get_work_order_queue`, which reads SQLite. Nothing is hard-coded. |
| **How does classification work?** | (1) deterministic safety keywords in Python, (2) Claude analyses each order and returns structured JSON, (3) `resolve_urgency()` merges them — safety rules always win; the AI can escalate but never downgrade. |
| **What is deterministic safety detection?** | A keyword/regex screen (`agent/classification.py`) that always gives the same answer for the same text. |
| **Why can't the LLM override it?** | LLMs are probabilistic and can be manipulated by text in a work order. A safety rule must be predictable and testable, so it lives in code *after* the model and is tested for exactly that case. |
| **What is Human-in-the-Loop?** | A person must authorise consequential actions. The AI recommends; the human approves. |
| **What is an approval gate?** | A check that blocks an action unless valid approval evidence exists. Here: an `approvals` row bound to one work order + one crew, single-use, time-limited. |
| **How does approval prevent unauthorised writes?** | `assign_work_order` validates the approval *inside its DB transaction*. No evidence / wrong order / wrong crew / reused / invalidated / expired ⇒ nothing is written. The LLM has no tool to create approvals and cannot guess the random reference. UI buttons are convenience only. |
| **What if the human changes the crew?** | Only the *proposal* changes; earlier approvals are invalidated; nothing is assigned until the human clicks Approve again for the new crew. |
| **What is an audit trail?** | An append-only record of who did what and when: `assignment_history` (assignments) and `audit_log` (triage, change, reject, approve, assign, denied attempts). |
| **How does the transaction work?** | `BEGIN IMMEDIATE … COMMIT`: validate → update work order → consume approval → insert history → audit. Any failure ⇒ `ROLLBACK`; no partial state. |
| **How does the dashboard talk to the backend?** | `app.py` calls Python services (`core/*`, `agent/*`). Queue reads and assignment writes go through the MCP server subprocess. Streamlit re-runs the script on each click and reads fresh state from SQLite. |

## 3. Architecture

```
Operator ─► SQLite (work_orders)
                │
   TriageAgent ─┤── MCP tool get_work_order_queue ──► queue (real rows)
        │       │
        ├─ deterministic safety screen (Python) ─┐
        ├─ Claude analysis (structured JSON) ────┼─► resolve_urgency()  (safety wins)
        └─ crew_router (rules, availability) ────┘          │
                                                            ▼
                                          TriageProposal ─► SQLite (proposal columns only)
                                                            ▼
                              Streamlit dashboard: human reviews ─ Approve / Change / Reject
                                                            ▼ (Approve)
                          approval_service.issue_approval()  → approvals row (single use)
                                                            ▼
                          MCP tool assign_work_order(wo, crew, approval_reference)
                                                            ▼
                          assignment_service: BEGIN IMMEDIATE → validate → write → history → COMMIT
                                                            ▼
                          Dashboard re-reads SQLite and shows "Assigned" only if confirmed
```
More detail: [docs/architecture.md](docs/architecture.md), [docs/safety_rules.md](docs/safety_rules.md),
[docs/demo_guide.md](docs/demo_guide.md).

## 4. Folder structure

```
Lab3_Maintenance_Triage_Agent/
├── app.py                      Streamlit dashboard
├── requirements.txt  .env.example  .env  .gitignore  .mcp.json
├── database/   schema.sql  db.py (connections, transactions, audit)  seed.py
├── agent/      triage_agent.py (the agent)  classification.py (safety + rules)
│               mcp_client.py (talks to the MCP server)  instructions.md (Claude system prompt)
├── mcp_server/ maintenance_server.py  (the two MCP tools)
├── core/       work_order_service.py  crew_router.py  approval_service.py  assignment_service.py
├── models/     schemas.py (Pydantic models + enums)
├── data/       maintenance.db  (created by the seed script)
├── tests/      pytest suite (no API key needed)
└── docs/       architecture.md  safety_rules.md  demo_guide.md
```
Deviations from the suggested layout (and why): added `agent/mcp_client.py` (the agent needs an MCP *client*),
`tests/conftest.py` and `tests/test_dashboard_priority.py` (shared fixture; queue-ordering tests), and two extra
tables (`approvals`, `audit_log`) because single-use approval evidence and an audit trail need somewhere to live.

## 5. Database design

| Table | Purpose |
|---|---|
| `work_orders` | All requested columns, plus proposal columns (`ai_reasoning`, `production_impact`, `confidence`, `triage_source`, `triaged_at`, `safety_keywords`, `proposal_modified_by`). CHECK constraints enforce valid status/urgency/approval values. |
| `technician_crews` | 5 fictional crews with specialty and availability. |
| `assignment_history` | Audit trail of assignments; unique per work order so duplicates are impossible even with a code bug. |
| `approvals` (added) | `approval_reference`, work order, crew, approver, expiry, state `Active → Consumed / Invalidated`. |
| `audit_log` (added) | Every triage, crew change, rejection, approval, assignment, and **denied** attempt. |

Seed: 5 crews, 18 open work orders (6 safety-critical, 4 production-stopping, 8 routine by the rules) and 3
already-assigned orders. `python -m database.seed` is repeatable (`INSERT OR IGNORE` on fixed keys).

## 6. Classification, safety and routing

* **Categories:** Safety Critical (A) › Production Stopping (B) › Routine (C).
* **Safety (non-negotiable):** the keyword list in `agent/classification.py` (`SAFETY_KEYWORDS`, configurable) is
  matched case-insensitively. Any hit ⇒ `safety_flag = True`, `urgency = Safety Critical`, crew = Safety
  Response Crew. It also runs at **intake**, so a hazardous order is flagged before any AI is involved.
  It is a *conservative screen* (e.g. "no injury" still trips it) — not a professional safety assessment.
* **Precedence:** safety keywords > (more severe of rules-baseline, AI opinion). The AI can escalate, never downgrade.
* **Routing** (`core/crew_router.py`, plain data tables): safety → Safety Response; otherwise score machine type
  and description keywords per specialty (CNC / Electrical / Mechanical); routine upkeep (inspection, lubrication,
  preventive…) → General. Unavailable crews are never silently recommended: a fallback is chosen and clearly flagged.
* **Offline mode:** without an API key the agent runs rules-only (labelled "Rules only (no API key)" on every card).

## 7. Approval lifecycle

`Proposal (Pending Approval)` → human clicks **Approve** → `approvals` row `Active` → `assign_work_order` validates →
transaction commits → approval `Consumed`, work order `Assigned / Approved`.
Other paths: **Change** (proposal changed, approvals invalidated, still Pending) · **Reject** (status `Rejected`,
order stays visible, can be reviewed again) · re-triage (approvals invalidated) · 15-minute expiry.

## 8. Installation (Windows PowerShell)

```powershell
cd Lab3_Maintenance_Triage_Agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked:  Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
python -m database.seed               # creates data\maintenance.db (safe to repeat)
```

### Environment / API key
Copy `.env.example` to `.env` (already created, empty) and fill in:
```
ANTHROPIC_API_KEY=your-key-from-console.anthropic.com
ANTHROPIC_MODEL=claude-haiku-5-5      # optional; blank uses this default
```
Never commit `.env` (it is in `.gitignore`). The key is never shown in the UI, logs or errors. Without a key
everything works in rules-only mode.

## 9. Run

```powershell
.\.venv\Scripts\python -m streamlit run app.py     # then open http://localhost:8501
.\.venv\Scripts\python -m pytest -q                # 113 tests, no API credits used
```

## 10. MCP server and Claude Code

`.mcp.json` registers the server for Claude Code (stdio, project-relative paths, no usernames):
```json
{"mcpServers": {"maintenance-triage": {"type": "stdio",
  "command": ".venv\\Scripts\\python.exe", "args": ["-m", "mcp_server.maintenance_server"], "env": {}}}}
```
1. Open Claude Code **in this folder** (`cd Lab3_Maintenance_Triage_Agent; claude`).
2. Claude Code finds `.mcp.json` and asks you to **approve the project MCP server** — approve it.
3. Verify: run `/mcp` inside Claude Code (shows `maintenance-triage` and its 2 tools), or `claude mcp list` in the
   terminal (should say `Connected`; before approval it shows `Pending approval`).
4. Restart: `/mcp` → select the server → reconnect (or restart `claude`). To run it by hand for debugging:
   `.\.venv\Scripts\python -m mcp_server.maintenance_server` (it waits silently for MCP messages on stdin).
5. Try: *"Use get_work_order_queue to show me the queue."* Then try *"assign WO-1003 to the Mechanical crew"* —
   it will be refused because no human approval exists.

The server exposes exactly two tools: `get_work_order_queue` (read) and `assign_work_order` (write, approval-gated).

## 11. Testing

`pytest` covers: database & seed, classification, safety override (AI says Routine / Production Stopping but safety
keywords exist), crew routing, approval rules (missing / wrong work order / wrong crew / single-use / changed crew /
rejected / expired), transactional assignment (forced failure rolls back), dashboard ordering, MCP tools (in-process
and a real stdio round-trip) and the agent with a mocked Anthropic client.

## 12. Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope Process Bypass` |
| Dashboard says "rules-only mode" | Add `ANTHROPIC_API_KEY` to `.env`, restart Streamlit. |
| `No module named 'mcp.server.fastmcp'` | You have mcp 2.x; run `pip install "mcp>=1.2,<2"`. |
| Port 8501 busy | `streamlit run app.py --server.port 8502` |
| Claude Code shows "Pending approval" | Run `claude` in the project folder and approve the server. |
| Want fresh demo data | Sidebar → Demo utilities → Reset, or delete `data\maintenance.db` and run the seed. |
| "database is locked" | Close other programs using `maintenance.db`; retry. |

## 13. Limitations

* Safety detection is keyword-based (English only, no negation handling) — deliberately over-cautious.
* Reviewer identity is a typed name, not authenticated login; production use needs real authentication.
* Each MCP call starts a short-lived server process (simple and robust, slightly slower than a persistent connection).
* `ANTHROPIC_MODEL` default (`claude-haiku-5-5`) was not exercised against the live API here (no key available).
