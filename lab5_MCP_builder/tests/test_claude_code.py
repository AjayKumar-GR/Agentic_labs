import subprocess
import sys

from core.models import ConnectionParams
from core.secrets_store import build_env
from mcp_server import client
from mcp_server.generator import generate_server
from registry import claude_code


def test_local_process_config_runs_without_inline_env(env, params, tmp_path):
    env_file = tmp_path / "src.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in build_env(params).items()), encoding="utf-8")
    server = generate_server(params).server_file
    cfg = claude_code.claude_config({"command": sys.executable, "args": [str(server)],
                                     "env_file": str(env_file), "mode": "local-process"})
    assert "env" not in cfg
    # Launch exactly as Claude would: command + args only, no env file handed to the client.
    out = client.call_tools(cfg, [("list_tables", {})])[0]
    assert not out.is_error and out.text != "[]"


def test_docker_config_keeps_args():
    entry = {"command": "docker", "args": ["run", "-i", "img"], "env_file": "x", "mode": "docker"}
    assert claude_code.claude_config(entry)["args"] == entry["args"]


def test_add_replaces_and_reports_failure(monkeypatch):
    calls = []

    def fake_run(cmd, **_):
        calls.append(cmd[2])
        return subprocess.CompletedProcess(cmd, 1 if cmd[2] == "add-json" else 0, "", "boom")

    monkeypatch.setattr(claude_code.shutil, "which", lambda _: "claude")
    monkeypatch.setattr(claude_code.subprocess, "run", fake_run)
    ok, msg = claude_code.add_to_claude_code("a", {"command": "x", "args": []})
    assert calls == ["remove", "add-json"] and not ok and "boom" in msg
