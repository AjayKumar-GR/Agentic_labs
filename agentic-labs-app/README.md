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
Browser (React)  --/api/lab3/...-->  one web server  -->  lab3_service.py  -->  Lab3 agent/, core/, database/, MCP server
                 (dev: Vite proxy · production: server/main.py, one port)
```

- The lab folders are **not modified**. Each `services/labN_service.py` adds the lab folder to the
  Python path and exposes the same functions the Streamlit `app.py` called, as a small JSON API.
- Each service runs with **its own lab's `.venv`** and reads **its own lab's `.env`**, so the labs keep
  their separate dependencies, API keys, models, databases and output folders.
- The services use Starlette and Uvicorn, which are already installed in every lab venv (they come with
  the `mcp` package). Nothing extra needs to be installed in Python for development.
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
- `npm run serve` runs the **single-application production server** (see [Deploy](#deploy-as-one-application)).

The original Streamlit apps still work as before (`streamlit run app.py` inside a lab folder).

## Deploy as one application

In production everything is **one process on one port**. `server/main.py` starts the five lab
services (internal, loopback only), serves the built web app, and forwards `/api/<lab>/...` to the
right service. The sidebar switches between the labs; there is nothing else to deploy.

### Docker (recommended)

From the repository root (the folder that holds the five labs):

```powershell
copy .env.example .env      # then put your ANTHROPIC_API_KEY (and optionally APP_PASSWORD) in it
docker compose up -d --build
```

Open http://localhost:8080. Each lab's saved work (permit and maintenance databases, reports, generated
documents and MCP servers) lives in a named Docker volume, so it survives restarts and rebuilds.
Without compose: `docker build -t agentic-labs .` then
`docker run -p 8080:8080 -e ANTHROPIC_API_KEY=sk-ant-... agentic-labs`.

The image has a health check on `/healthz` (200 only when all five labs answer), runs as a non-root
user and restarts a lab service automatically if it crashes. Put it behind your usual HTTPS reverse
proxy or platform load balancer; it listens on plain HTTP.

### Without Docker

Needs Python 3.11+, Node 18+ and one environment with every lab's dependencies:

```powershell
pip install -r agentic-labs-app/server/requirements.txt
cd agentic-labs-app
npm ci
npm run serve                # builds the web app on first run, then http://127.0.0.1:8080
```

Set `HOST=0.0.0.0` to accept connections from other machines. With no `LABS_PYTHON`, each lab uses its
own `.venv` if it has one, otherwise the Python that runs the server.

### Vercel (front end and all five labs)

The repository root is a ready Vercel project. `vercel.json` builds the React app, and each lab runs as
its own Python serverless function (`api/lab1.py` … `api/lab5.py`, helper `api/_lab.py`; dependencies
in the root `requirements.txt`). `/api/<lab>/<path>` is rewritten to the matching function.

```powershell
npx vercel login
npx vercel deploy --prod --yes     # from the repository root
```

Then add your key in **Project → Settings → Environment Variables** (`ANTHROPIC_API_KEY`; Lab 1 also needs a
model, e.g. `LAB1_ANTHROPIC_MODEL=claude-sonnet-5-5`; `ANTHROPIC_MODEL` sets one for all labs) and redeploy. Pushes to the connected GitHub repo deploy
automatically.

What differs from the Docker deployment (serverless limits):
- Each function starts from a **copy of its lab folder in `/tmp`**. Databases, reports and generated files
  are **temporary**: they reset on a cold start and are not shared between function instances.
- Lab 3 triage, Lab 4 generation and Lab 5 builds run **inside the request** (a function is paused once it
  has answered, so background threads would stop), so the page waits until the job is done. Requests are
  limited to 300 s, bodies to about 4.5 MB. State kept in memory (loaded workflows, job results) lives in one
  instance; a request that lands on a different instance may report it as unknown.
- Lab 5 cannot deploy generated MCP servers (no Docker on Vercel); the rest of its workflow runs.
- There is no `APP_PASSWORD` option; use Vercel Deployment Protection to restrict access.

Use the Docker deployment when you need persistent data or long background jobs.

### Settings

Environment variables, or a `.env` file next to `agentic-labs-app` or in the repository root:

| Variable | Purpose |
| --- | --- |
| `ANTHROPIC_API_KEY` | Claude key used by every lab (a lab's own `.env` or `LAB<N>_ANTHROPIC_API_KEY` wins). |
| `ANTHROPIC_MODEL` | Default model; `LAB1_ANTHROPIC_MODEL` … `LAB5_ANTHROPIC_MODEL` override one lab. |
| `APP_PASSWORD`, `APP_USER` | Ask for a sign-in (HTTP Basic, user defaults to `labs`) before anything is shown. Unset means open access, so set it when the app is reachable by others. |
| `HOST`, `PORT` | Listen address (default `127.0.0.1:8080`; the container uses `0.0.0.0:8080`). |
| `LABS_PYTHON` | One Python for all labs (set in the Docker image). |
| `WEB_DIR` | Folder with the built web app (default `agentic-labs-app/dist`). |

Notes: the lab ports 8101-8105 are internal and are never exposed. Lab 5 deploys MCP servers with
Docker; inside the container Docker is not available, so its deploy step reports that instead of
failing silently (run the app outside a container, or give it a Docker socket, if you need that step).

## Project layout

```
agentic-labs-app/
  labs.config.json      which lab folder and port each service uses (read by Node and Python)
  scripts/start.mjs     development launcher: services + Vite dev server
  scripts/serve.mjs     production launcher: build if needed, then server/main.py
  server/main.py        the single production server (static app + API gateway + service supervisor)
  server/requirements.txt  Python dependencies for all labs in one environment
  services/             one JSON API per lab + shared helpers (_common.py)
  src/
    App.jsx             routes; components/Shell.jsx is the sidebar that switches between labs
    labs/Home.jsx       overview with one live figure per lab
    labs/Lab1-5.jsx     one page per lab
    components/ui.jsx   shared UI pieces (buttons, tables, notices, file drop...)
    styles.css          design tokens and styles
```
