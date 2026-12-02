# Agentic Labs: unified app

One React application for all five labs:

| Lab | Page | Service |
| --- | --- | --- |
| 1. Production Shift Report Agent | `/shift-report` | `services/lab1_service.py` (port 8101) |
| 2. Permit Status Query Agent | `/permits` | `services/lab2_service.py` (port 8102) |
| 3. Maintenance Work Order Triage | `/maintenance` | `services/lab3_service.py` (port 8103) |
| 4. Citizen Service Job Aid Generator | `/job-aids` | `services/lab4_service.py` (port 8104) |
| 5. On-the-Fly MCP Server Builder | `/mcp-builder` | `services/lab5_service.py` (port 8105) |

## How it fits together

```
Browser (React, Vite)  --/api/lab3/...-->  Vite proxy  -->  lab3_service.py  -->  Lab3 agent/, core/, database/, MCP server
```

- The lab folders are **not modified**. Each `services/labN_service.py` adds the lab folder to the
  Python path and exposes the same functions the Streamlit `app.py` called, as a small JSON API.
- Each service runs with **its own lab's `.venv`** and reads **its own lab's `.env`**, so the labs keep
  their separate dependencies, API keys, models, databases and output folders.
- The services use Starlette and Uvicorn, which are already installed in every lab venv (they come with
  the `mcp` package). Nothing extra needs to be installed in Python.
- Long jobs (Lab 3 triage, Lab 4 document generation, Lab 5 build) run in the background and the UI
  polls their progress, so you see each step as it happens.

## Run it

Requirements: Node.js 18+ and the existing `.venv` in each lab folder.

```powershell
cd agentic-labs-app
npm install
npm start
```

Open http://localhost:5173. `npm start` launches the five lab services and the web app together; the
terminal shows each service's log with a `[lab1]` … `[lab5]` prefix. Press Ctrl+C to stop everything.

Other commands:

- `npm run services` starts only the five Python services.
- `npm run web` starts only the web app (when the services are already running).
- `npm run build`, then `npm start -- --preview` serves the production build on http://localhost:4173.

The original Streamlit apps still work as before (`streamlit run app.py` inside a lab folder).

## Project layout

```
agentic-labs-app/
  labs.config.js        which lab folder and port each service uses
  scripts/start.mjs     launcher for the services and the web app
  services/             one JSON API per lab + shared helpers (_common.py)
  src/
    App.jsx             shell: navigation rail with live service status
    labs/Home.jsx       overview with one live figure per lab
    labs/Lab1-5.jsx     one page per lab
    components/ui.jsx   shared UI pieces (buttons, tables, notices, file drop...)
    styles.css          design tokens and styles
```
