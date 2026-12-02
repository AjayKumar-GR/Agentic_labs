# Demo guide (about 8 minutes)

**Setup:** `.\.venv\Scripts\python -m streamlit run app.py` → http://localhost:8501. Sidebar → Demo utilities → Reset
for a clean start. Put your name in "Reviewer". (With an API key the cards say "AI + safety rules"; without, "Rules only".)

## Script

1. **Frame it (30 s).** "Operators file requests; this agent triages them; *a human must approve before any crew is
   assigned*. Two MCP tools: one reads the queue, one writes the assignment."
2. **Before triage.** Point at metrics: 18 open, 6 safety-critical already at the top. "A deterministic keyword screen
   runs at intake — no AI needed to catch hazards." Note the "awaiting triage" banner.
3. **Run triage** (sidebar). Say: "The agent just called the MCP tool `get_work_order_queue`, analysed each order,
   and proposed a crew. Look at **Assigned: 3** — unchanged. Triage never assigns."
4. **Priority order.** Scroll: 🚨 Safety Critical first (WO-1013 hand injury, WO-1005 e-stop, WO-1017 smoke…), then 🟠
   Production Stopping, then 🟢 Routine. "There is no sort control — safety can't be buried."
5. **Read a card** (WO-1005): description, matched keywords, reasoning, Safety Response Crew, "Approval: Pending".
6. **Approve** WO-1005. Show the green message "confirmed in database", the Assigned table, and the audit trail.
   "The button calls the backend which issues a single-use approval and invokes `assign_work_order`."
7. **Change crew** on WO-1003 (conveyor stopped): choose Electrical → *Propose this crew*. Show "crew changed … needs a
   new approval" and that Assigned is unchanged. Then Approve → the *changed* crew is assigned.
8. **Reject** WO-1016: stays in the queue as "Rejected"; nothing assigned.
9. **Prove the gate** (terminal):
   ```powershell
   .\.venv\Scripts\python -c "from mcp_server.maintenance_server import assign_work_order as a; print(a('WO-1011','Mechanical Maintenance Crew','APR-fake'))"
   ```
   → `success: False … Unknown approval reference`. Then query the DB: WO-1011 still unassigned.
10. **Submit a new hazard** (sidebar form): "Guard missing on lathe, operator at risk" → appears at the very top
    immediately, before triage.
11. **Tests** (`pytest -q`): "113 tests, none need an API key; I mutation-checked that disabling the gate makes them fail."
12. **Claude Code** (optional): approve the `maintenance-triage` server, ask it to read the queue, then to assign without
    approval — refused.

## Ten sample work orders to demonstrate
| ID | Description (short) | Expected |
|---|---|---|
| WO-1013 | Operator hand injury near the press | Safety Critical → Safety Response |
| WO-1005 | Emergency stop button not responding | Safety Critical → Safety Response |
| WO-1006 | Machine guard damaged, injury risk | Safety Critical → Safety Response |
| WO-1009 | Exposed wiring near an operator | Safety Critical → Safety Response |
| WO-1017 | Smoke from motor control cabinet | Safety Critical → Safety Response |
| WO-1001 | Hydraulic press oil on floor (slip hazard) | Safety Critical → Safety Response |
| WO-1003 | Conveyor stopped, line down | Production Stopping → Mechanical |
| WO-1014 | CNC lathe tooling misalignment, halted | Production Stopping → CNC Specialist |
| WO-1002 | CNC needs calibration | Routine → CNC Specialist |
| WO-1007 | Routine motor inspection | Routine → General |

## Questions to expect
* *"What if the AI says Routine for a hazard?"* → the deterministic screen overrides it; show the "overridden" text.
* *"What if someone calls the MCP tool directly?"* → step 9.
* *"What if the reviewer changes their mind after approving?"* → changing the crew invalidates the approval.
