"""Adds a registered server to Claude Code (local scope: this project folder, this user only).

No credentials are written to Claude's config: Docker launches already use --env-file, and
local processes go through mcp_server/run_with_env.py, which reads the same env file.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from core.config import ROOT

RUNNER = ROOT / "mcp_server" / "run_with_env.py"


def claude_config(entry: dict) -> dict:
    args = list(entry["args"])
    if entry.get("mode") == "local-process":
        args = [str(RUNNER), entry["env_file"], *args]
    return {"type": "stdio", "command": entry["command"], "args": args}


def add_to_claude_code(name: str, entry: dict) -> tuple[bool, str]:
    """Add (or replace) the server. Never raises: the host registration stands either way."""
    claude = shutil.which("claude")
    if not claude:
        return False, "Not added to Claude Code: the 'claude' command was not found."

    def run(*args: str):
        return subprocess.run([claude, "mcp", *args], cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)

    try:
        run("remove", "--scope", "local", name)  # fails harmlessly when not there yet
        r = run("add-json", "--scope", "local", name, json.dumps(claude_config(entry)))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Not added to Claude Code: {type(exc).__name__}."
    if r.returncode != 0:
        return False, "Not added to Claude Code: " + (r.stderr or r.stdout).strip()[:200]
    return True, f"Added '{name}' to Claude Code. Start a new session in this folder to use it."
