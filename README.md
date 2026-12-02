# Agentic Labs

Five AI agents for plant operations and county services, plus one combined web app.

| Lab | Folder |
| --- | --- |
| 1. Production Shift Report Agent | `lab1_ShiftRrportAgent` |
| 2. Permit Status Query Agent | `Lab2_PermitStatusQueryAgent` |
| 3. Maintenance Work Order Triage | `Lab3_Maintenance_Triage_Agent` |
| 4. Citizen Service Job Aid Generator | `Lab4_Job_Aid_Generator` |
| 5. On-the-Fly MCP Server Builder | `lab5_MCP_builder` |
| Combined React app | `agentic-labs-app` |

Each lab keeps its own `.venv` and `.env` (with `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`); these are not in the repository.
Set each lab up with its own README, then run the combined app from `agentic-labs-app` (see its README): `npm install`, then `npm start`.

To run everything as one deployable application (one port, sidebar to switch labs): `docker compose up -d --build`, then open http://localhost:8080. See "Deploy as one application" in `agentic-labs-app/README.md`.
