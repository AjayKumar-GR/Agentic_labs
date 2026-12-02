"""Agentic Labs production server: one process, one port.

It starts the five lab services (internal, loopback only), serves the built web app and forwards
/api/<lab>/... to the matching service. Deploy this one process and you have the whole application.

    python server/main.py                 # http://127.0.0.1:8080

Settings (environment variables, or a .env file next to this app or in the labs folder):
    HOST, PORT                     where to listen (default 127.0.0.1:8080; the Docker image uses 0.0.0.0)
    APP_PASSWORD, APP_USER         ask for a login (HTTP Basic) before showing anything; off when unset
    ANTHROPIC_API_KEY              used by every lab that has no key of its own
    ANTHROPIC_MODEL                the default model; LAB1_ANTHROPIC_MODEL ... LAB5_ANTHROPIC_MODEL override it per lab
    LABS_PYTHON                    one Python for all labs (the Docker image sets this); otherwise each lab's .venv
    WEB_DIR                        folder with the built web app (default: ./dist)
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

APP_DIR = Path(__file__).resolve().parent.parent
ROOT = APP_DIR.parent  # the folder that holds the five labs
WEB_DIR = Path(os.getenv("WEB_DIR") or APP_DIR / "dist")
LABS = json.loads((APP_DIR / "labs.config.json").read_text(encoding="utf-8"))
LAB_BY_ID = {lab["id"]: lab for lab in LABS}

try:  # optional: settings from a .env file; real environment variables always win
    from dotenv import load_dotenv

    for _env in (APP_DIR / ".env", ROOT / ".env"):
        load_dotenv(_env)
except ImportError:
    pass

PASSWORD = os.getenv("APP_PASSWORD", "")
USER = os.getenv("APP_USER", "labs")
REQUEST_TIMEOUT = 15 * 60  # a lab may spend minutes inside one Claude call


def log(message: str) -> None:
    print(message, flush=True)


# ---------------------------------------------------------------- lab services

def lab_python(lab: dict) -> str:
    """Python that runs a lab: the shared one, else the lab's own .venv, else this one."""
    shared = os.getenv("LABS_PYTHON")
    if shared:
        return shared
    folder = ROOT / lab["folder"]
    for candidate in (folder / ".venv" / "Scripts" / "python.exe", folder / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def lab_env(lab: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("APP_PASSWORD", "APP_USER")}
    env.update(PORT=str(lab["port"]), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    prefix = lab["id"].upper() + "_"
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"):  # per-lab override of the shared setting
        if os.getenv(prefix + key):
            env[key] = os.environ[prefix + key]
    return env


class LabProcess:
    def __init__(self, lab: dict):
        self.lab = lab
        self.proc: subprocess.Popen | None = None
        self.client: httpx.AsyncClient | None = None

    def pump(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            if line.strip():
                log(f"[{self.lab['id']}] {line.rstrip()}")

    async def supervise(self, stop: asyncio.Event) -> None:
        """Keep the service running; start it again, with a growing pause, if it dies."""
        lab, delay = self.lab, 2
        script = APP_DIR / "services" / f"{lab['id']}_service.py"
        while not stop.is_set():
            started = time.monotonic()
            try:
                self.proc = subprocess.Popen(
                    [lab_python(lab), str(script)], cwd=ROOT / lab["folder"], env=lab_env(lab),
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                )
            except OSError as exc:
                log(f"[{lab['id']}] could not start: {exc}")
            else:
                threading.Thread(target=self.pump, args=(self.proc,), daemon=True).start()
                code = await asyncio.to_thread(self.proc.wait)
                if stop.is_set():
                    return
                log(f"[{lab['id']}] stopped (exit code {code}); starting it again in {delay}s")
            await asyncio.sleep(delay)
            delay = 2 if time.monotonic() - started > 60 else min(delay * 2, 30)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def kill_if_running(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()


PROCESSES = {lab["id"]: LabProcess(lab) for lab in LABS}


async def lab_is_up(lab_id: str) -> bool:
    client = PROCESSES[lab_id].client
    try:
        return client is not None and (await client.get("/health", timeout=2)).status_code == 200
    except httpx.HTTPError:
        return False


@asynccontextmanager
async def lifespan(_app):
    stop = asyncio.Event()
    tasks = []
    for p in PROCESSES.values():
        p.client = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{p.lab['port']}", timeout=httpx.Timeout(REQUEST_TIMEOUT, connect=5),
        )
        tasks.append(asyncio.create_task(p.supervise(stop)))
        log(f"[{p.lab['id']}] {p.lab['name']} -> 127.0.0.1:{p.lab['port']} (internal)")
    try:
        yield
    finally:
        stop.set()
        for p in PROCESSES.values():
            p.stop()
        await asyncio.sleep(1.5)
        for p in PROCESSES.values():
            p.kill_if_running()
        for t in tasks:
            t.cancel()
        for p in PROCESSES.values():
            if p.client:
                await p.client.aclose()


# ---------------------------------------------------------------- routes

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
              "transfer-encoding", "upgrade", "host", "content-length", "content-encoding"}


async def healthz(_request: Request) -> Response:
    """For container health checks: 200 once every lab answers."""
    states = dict(zip(PROCESSES, await asyncio.gather(*(lab_is_up(i) for i in PROCESSES))))
    return JSONResponse({"ok": all(states.values()), "labs": states}, status_code=200 if all(states.values()) else 503)


async def api_health(_request: Request) -> Response:
    states = await asyncio.gather(*(lab_is_up(i) for i in PROCESSES))
    return JSONResponse(dict(zip(PROCESSES, states)))


async def proxy(request: Request) -> Response:
    lab_id, path = request.path_params["lab"], request.path_params.get("path", "")
    proc = PROCESSES.get(lab_id)
    if proc is None or proc.client is None:
        return JSONResponse({"error": "Unknown lab."}, status_code=404)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP | {"authorization"}}
    try:
        upstream = await proc.client.request(
            request.method, "/" + path, params=request.query_params, content=await request.body(), headers=headers,
        )
    except httpx.ConnectError:
        return JSONResponse({"error": "This lab is still starting. Try again in a few seconds."}, status_code=503)
    except httpx.TimeoutException:
        return JSONResponse({"error": "The lab took too long to answer."}, status_code=504)
    out = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP}
    return Response(upstream.content, status_code=upstream.status_code, headers=out)


async def web(request: Request) -> Response:
    """The built web app; any path that is not a file falls back to index.html (client-side routes)."""
    index = WEB_DIR / "index.html"
    if not index.is_file():
        return PlainTextResponse("The web app is not built yet. Run `npm run build` in agentic-labs-app.", status_code=503)
    rel = request.path_params.get("path", "")
    target = (WEB_DIR / rel).resolve()
    if rel and target.is_file() and WEB_DIR.resolve() in target.parents:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if rel.startswith("assets/") else {}
        return FileResponse(target, headers=headers)
    if "." in Path(rel).name:  # a missing file, not a page
        return PlainTextResponse("Not found", status_code=404)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


class BasicAuth(BaseHTTPMiddleware):
    """Optional login for the whole app; /healthz stays open for health checks."""

    async def dispatch(self, request, call_next):
        if PASSWORD and request.url.path != "/healthz" and not self.allowed(request):
            return Response("Sign in to use Agentic Labs.", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Agentic Labs", charset="UTF-8"'})
        return await call_next(request)

    @staticmethod
    def allowed(request: Request) -> bool:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "basic":
            return False
        try:
            user, _, password = base64.b64decode(token).decode("utf-8").partition(":")
        except ValueError:
            return False
        return secrets.compare_digest(user.encode(), USER.encode()) and secrets.compare_digest(password.encode(), PASSWORD.encode())


ALL = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
app = Starlette(
    routes=[
        Route("/healthz", healthz),
        Route("/api/health", api_health),
        Route("/api/{lab}", proxy, methods=ALL),
        Route("/api/{lab}/{path:path}", proxy, methods=ALL),
        Route("/{path:path}", web),
    ],
    middleware=[Middleware(BasicAuth)],
    lifespan=lifespan,
)


def main() -> None:
    import uvicorn

    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8080"))
    log(f"Agentic Labs on http://{host}:{port}" + (" (password protected)" if PASSWORD else " (no password set)"))
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
