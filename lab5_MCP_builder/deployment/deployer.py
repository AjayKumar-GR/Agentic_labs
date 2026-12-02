"""Deploys a generated MCP server: Docker when the daemon is available, otherwise a clearly
labelled local-process fallback. Never reports success unless the server actually answered
an MCP tool-discovery request."""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from core.models import ConnectionParams
from core.secrets_store import build_env
from mcp_server import client
from mcp_server.generator import GeneratedServer
from mcp_server.validator import validate_generated_code


@dataclass
class DeployResult:
    ok: bool
    mode: str = "none"                 # docker | local-process | none
    message: str = ""
    launch: dict = field(default_factory=dict)
    tools: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


# Docker and pip print UTF-8 (e.g. progress bars). Decoding with the Windows default code page
# can fail and leave stdout/stderr as None, so decode explicitly and never raise on odd bytes.
TEXT = {"text": True, "encoding": "utf-8", "errors": "replace"}


def docker_available() -> tuple[bool, str]:
    try:
        r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                           capture_output=True, **TEXT, timeout=15)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return False, f"Docker CLI not usable: {exc}"
    if r.returncode != 0:
        return False, "Docker daemon is not running (start Docker Desktop). " + r.stderr.strip()[:150]
    return True, r.stdout.strip()


def _local_launch(gen: GeneratedServer, env_file: Path) -> dict:
    return {"command": sys.executable, "args": [str(gen.server_file)],
            "env_file": str(env_file), "extra_env": {}, "mode": "local-process"}


def _docker_launch(gen: GeneratedServer, p: ConnectionParams, env_file: Path) -> dict:
    args = ["run", "-i", "--rm", "--env-file", str(env_file)]
    extra: dict[str, str] = {}
    if p.db_type == "SQLite":
        db = Path(build_env(p)["MCP_DB_PATH"])
        args += ["-v", f"{db.parent}:/data:ro", "-e", f"MCP_DB_PATH=/data/{db.name}"]
    elif p.address in ("localhost", "127.0.0.1"):
        args += ["-e", "MCP_DB_HOST=host.docker.internal"]
    args.append(gen.image_tag)
    return {"command": "docker", "args": args, "env_file": str(env_file),
            "extra_env": extra, "mode": "docker", "image": gen.image_tag}


def deploy(gen: GeneratedServer, p: ConnectionParams, env_file: Path, *,
           prefer_docker: bool = True, allow_fallback: bool = True) -> DeployResult:
    res = DeployResult(ok=False)
    # 1. validate
    report = validate_generated_code(gen.server_file, secrets=[p.password])
    if not report.ok:
        res.message = "Generated code failed validation: " + "; ".join(report.errors)
        return res
    res.log.append("Generated code validated.")

    # 2. choose mode
    launch = None
    if prefer_docker:
        ok, info = docker_available()
        if ok:
            res.log.append(f"Docker available (server {info}). Building image {gen.image_tag}...")
            b = subprocess.run(["docker", "build", "-t", gen.image_tag, str(gen.directory)],
                               capture_output=True, **TEXT, timeout=600)
            if b.returncode == 0:
                launch = _docker_launch(gen, p, env_file)
                res.log.append("Docker image built.")
            else:
                res.log.append("Docker build failed: " + b.stderr.strip()[-300:])
                if not allow_fallback:
                    res.message = "Docker build failed."
                    return res
        else:
            res.log.append("Docker unavailable: " + info)
            if not allow_fallback:
                res.message = "Docker is required but unavailable: " + info
                return res
    if launch is None:
        launch = _local_launch(gen, env_file)
        res.log.append("Using local-process deployment (fallback; not containerised).")

    # 3. start + smoke test: the server must answer MCP tool discovery
    try:
        tools = [t["name"] for t in client.list_tools(launch, timeout=180)]
    except Exception as exc:  # noqa: BLE001
        res.message = f"Server failed to start/respond: {type(exc).__name__}: {exc}"
        return res
    res.ok, res.mode, res.launch, res.tools = True, launch["mode"], launch, tools
    res.message = f"Deployed via {launch['mode']}; server answered with {len(tools)} tools."
    return res
