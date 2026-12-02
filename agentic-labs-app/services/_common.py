"""Shared plumbing for the five lab services.

Each lab keeps its own code, venv and .env. A service:
  1. puts its lab folder first on sys.path and makes it the working directory,
     so the lab's own packages (agent, core, database ...) import exactly as in
     its Streamlit app,
  2. exposes the lab's functions as a small JSON API (Starlette, which every
     lab venv already has as a dependency of `mcp`),
  3. runs blocking lab code in a worker thread (several labs call asyncio.run).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import traceback
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path

ROOT = Path(os.getenv("LABS_ROOT") or Path(__file__).resolve().parent.parent.parent)  # .../AgenticLabs (LABS_ROOT: a writable copy, used on Vercel)


def enter_lab(folder: str) -> Path:
    lab_dir = ROOT / folder
    sys.path.insert(0, str(lab_dir))
    os.chdir(lab_dir)
    if sys.platform == "win32":  # MCP stdio clients spawn subprocesses
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    return lab_dir


from starlette.applications import Starlette  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, JSONResponse, Response  # noqa: E402
from starlette.routing import Route  # noqa: E402


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def to_jsonable(value):
    if is_dataclass(value) and not isinstance(value, type):
        return to_jsonable(asdict(value))
    if hasattr(value, "model_dump"):
        return to_jsonable(value.model_dump(mode="json"))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


class Api:
    """Tiny route registry: @api.get('/x') / @api.post('/x') on plain sync functions.

    Handlers receive (body: dict, request) and return JSON-able data or a Response.
    They run in a thread pool so lab code may block or call asyncio.run().
    """

    def __init__(self, name: str):
        self.name = name
        self.routes: list[Route] = []

    def _add(self, path: str, methods: list[str], fn):
        async def endpoint(request: Request):
            body: dict = {}
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                ctype = request.headers.get("content-type", "")
                if "multipart/form-data" in ctype:
                    form = await request.form()
                    body = {}
                    for key, val in form.multi_items():
                        if hasattr(val, "read"):
                            body[key] = {"filename": val.filename, "data": await val.read()}
                        else:
                            body[key] = val
                else:
                    raw = await request.body()
                    if raw:
                        try:
                            body = json.loads(raw)
                        except json.JSONDecodeError:
                            return JSONResponse({"error": "Request body must be JSON."}, 400)
            try:
                result = await run_in_threadpool(fn, body, request)
            except ApiError as exc:
                return JSONResponse({"error": exc.message}, exc.status)
            except Exception as exc:  # show a clear message instead of a stack trace
                traceback.print_exc()
                return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, 500)
            if isinstance(result, Response):
                return result
            return JSONResponse(to_jsonable(result))

        self.routes.append(Route(path, endpoint, methods=methods))
        return fn

    def get(self, path: str):
        return lambda fn: self._add(path, ["GET"], fn)

    def post(self, path: str):
        return lambda fn: self._add(path, ["POST"], fn)

    def app(self, on_startup=None) -> Starlette:
        @self.get("/health")
        def _health(_b, _r):
            return {"ok": True, "service": self.name}

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def lifespan(_app):
            if on_startup:
                await run_in_threadpool(on_startup)
            yield

        return Starlette(routes=self.routes, lifespan=lifespan)


def run_job(target, *args) -> None:
    """Start a long job. Normally in a background thread that the page polls. On Vercel a function is
    paused as soon as its response is sent, so there the job runs inside the request and the response
    is sent when it has finished."""
    if os.getenv("VERCEL"):
        target(*args)
    else:
        threading.Thread(target=target, args=args, daemon=True).start()


def require(body: dict, *keys: str) -> list:
    missing = [k for k in keys if body.get(k) in (None, "")]
    if missing:
        raise ApiError("Missing: " + ", ".join(missing))
    return [body[k] for k in keys]


def serve(app: Starlette, default_port: int) -> None:
    import uvicorn

    port = int(os.getenv("PORT", default_port))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def safe_file(folder: Path, name: str) -> Path:
    """Resolve a file name inside `folder`, refusing path tricks."""
    target = (folder / name).resolve()
    if target.parent != folder.resolve() or not target.is_file():
        raise ApiError("File not found.", 404)
    return target


__all__ = ["Api", "ApiError", "FileResponse", "Response", "enter_lab", "require", "run_job", "safe_file", "serve",
           "to_jsonable"]
