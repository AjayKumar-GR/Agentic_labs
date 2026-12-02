"""Run one lab service as a Vercel serverless function.

Vercel's file system is read-only except /tmp, and the labs write to their own folders (databases,
reports, generated files). So on a cold start the lab folder is copied to /tmp and the service runs
from that copy. vercel.json rewrites /api/<lab>/<path> to /api/<lab>?__p=<path>; the wrapper below
turns that back into the path the service expects.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "agentic-labs-app"
WRITABLE = Path(os.getenv("LABS_TMP", "/tmp/labs"))


def use_python_wrapper() -> None:
    """The labs start MCP servers as child processes with sys.executable. On Vercel the packages live in
    paths that only this process knows about, so point sys.executable at a script that passes them on."""
    wrapper = WRITABLE.parent / "labs-python.sh"
    paths = os.pathsep.join(p for p in sys.path if p and os.path.isdir(p))
    script = ["#!/bin/sh", f'export PYTHONPATH="${{PYTHONPATH:+$PYTHONPATH:}}{paths}"', f'exec "{sys.executable}" "$@"', ""]
    wrapper.write_text(chr(10).join(script))
    wrapper.chmod(0o755)
    sys.executable = str(wrapper)


def load(lab_id: str):
    lab = next(item for item in json.loads((APP / "labs.config.json").read_text(encoding="utf-8")) if item["id"] == lab_id)
    target = WRITABLE / lab["folder"]
    if not target.exists():
        WRITABLE.mkdir(parents=True, exist_ok=True)
        shutil.copytree(REPO / lab["folder"], target, ignore=shutil.ignore_patterns(".venv", "__pycache__", "tests", "*.db"))
    os.environ["LABS_ROOT"] = str(WRITABLE)
    for key in ("ANTHROPIC_MODEL", "ANTHROPIC_API_KEY"):  # LAB1_ANTHROPIC_MODEL etc. override the shared setting
        if os.getenv(f"{lab_id.upper()}_{key}"):
            os.environ[key] = os.environ[f"{lab_id.upper()}_{key}"]
    sys.path.insert(0, str(APP / "services"))
    if os.getenv("VERCEL"):
        use_python_wrapper()
    service = importlib.import_module(f"{lab_id}_service")
    return PathRewrite(service.app)


class PathRewrite:
    """ASGI wrapper: path comes from the __p query parameter that the rewrite adds."""

    def __init__(self, app):
        self.app = app
        self.ready = False
        self.lock = asyncio.Lock()

    async def startup(self):
        """Run the service's startup work (seeding databases) once, whether or not the platform sends lifespan events."""
        async with self.lock:
            if not self.ready:
                await self.app.router.lifespan_context(self.app).__aenter__()
                self.ready = True

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":  # handled by startup() on the first request instead
            while True:
                message = await receive()
                kind = "startup" if message["type"] == "lifespan.startup" else "shutdown"
                await send({"type": f"lifespan.{kind}.complete"})
                if kind == "shutdown":
                    return
        if not self.ready:
            await self.startup()
        if scope["type"] == "http":
            query = parse_qsl(scope.get("query_string", b"").decode(), keep_blank_values=True)
            path = next((v for k, v in query if k == "__p"), None)
            if path is not None:
                scope = dict(scope)
                scope["path"] = "/" + path.lstrip("/")
                scope["raw_path"] = scope["path"].encode()
                scope["query_string"] = urlencode([(k, v) for k, v in query if k != "__p"]).encode()
        await self.app(scope, receive, send)
