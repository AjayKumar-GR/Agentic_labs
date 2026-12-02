import importlib.util
import json
import os
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from agent.agent import execute_tool, run_agent, run_pipeline
from agent.toolbox import ToolBox
from core.models import ConnectionParams
from core.secrets_store import load_env_file
from database.sample import create_sample_db
from deployment import deployer
from mcp_server import client
from mcp_server.generator import generate_server
from mcp_server.validator import validate_generated_code
from registry.registry import DuplicateRegistration, RegistrationError


def _box(env, params):
    box = ToolBox(env)
    assert not box.set_parameters(params)
    return box


def test_generation_and_validation(params, tmp_path):
    g = generate_server(params, tmp_path / "g")
    assert g.server_file.exists() and (g.directory / "Dockerfile").exists()
    assert validate_generated_code(g.server_file).ok
    src = g.server_file.read_text()
    assert "validate_select" in src and "mode=ro" in src


def test_validator_catches_bad_code(tmp_path):
    f = tmp_path / "s.py"
    f.write_text("import subprocess\npassword = 'hunter22'\n")
    rep = validate_generated_code(f)
    assert not rep.ok and len(rep.errors) >= 3


def test_no_secrets_in_generated_code(tmp_path):
    p = ConnectionParams(name="pg", db_type="PostgreSQL", host="h", port=5432, database="d",
                         username="user1", password="S3cretPassw0rd!")
    g = generate_server(p, tmp_path / "g")
    assert "S3cretPassw0rd!" not in g.server_file.read_text()
    assert validate_generated_code(g.server_file, secrets=[p.password]).ok
    assert "S3cretPassw0rd!" not in repr(p) and "S3cretPassw0rd!" not in str(p.public_dict())


def test_registration_requires_connection_and_deploy(env):
    with pytest.raises(RegistrationError):
        env.register("a", {}, connection_ok=False, deployed=True, tools=[])
    with pytest.raises(RegistrationError):
        env.register("a", {}, connection_ok=True, deployed=False, tools=[])


def test_registration_blocks_duplicates(env):
    env.register("a", {"command": "x"}, connection_ok=True, deployed=True, tools=["t"])
    with pytest.raises(DuplicateRegistration):
        env.register("a", {"command": "x"}, connection_ok=True, deployed=True, tools=["t"])


def test_cannot_generate_without_connection(env, params):
    box = _box(env, params)
    with pytest.raises(RuntimeError):
        box.generate()


def test_end_to_end(env, params):
    box = _box(env, params)
    steps = []
    assert run_pipeline(box, lambda n, o: steps.append((n, o["ok"])))
    assert [s for s, _ in steps] == ["test_connection", "generate_server", "deploy_server",
                                     "register_server", "verify_server"]
    d = box.deploy_result
    assert d.ok and d.mode in ("docker", "local-process")
    assert set(d.tools) == {"list_tables", "describe_table", "run_select_query"}  # tool discovery
    assert box.registry.get("test_store")
    v = box.verify_result
    assert v.ok and v.columns and len(v.rows) > 0           # real SELECT result
    assert all(v.write_refused.values()) and len(v.write_refused) == 4
    assert not execute_tool(box, "register_server")["ok"]   # duplicate prevented


def test_pipeline_stops_on_bad_connection(env):
    box = ToolBox(env)
    box.set_parameters(ConnectionParams(name="bad", db_type="SQLite", database="/nope.db"))
    steps = []
    assert not run_pipeline(box, lambda n, o: steps.append(n))
    assert steps == ["test_connection"] and not box.registry.list()


def test_server_rejects_writes_and_db_is_readonly(env, params):
    """Guard refuses writes, AND the DB connection itself is read-only."""
    box = _box(env, params)
    assert box.test_connection().ok
    box.generate()
    assert box.deploy(prefer_docker=False).ok
    outs = client.call_tools(box.deploy_result.launch, [
        ("run_select_query", {"sql": "SELECT COUNT(*) AS n FROM customers"}),
        ("run_select_query", {"sql": "DELETE FROM customers"}),
        ("run_select_query", {"sql": "SELECT 1; DROP TABLE customers"}),
        ("describe_table", {"table_name": "customers"}),
        ("describe_table", {"table_name": "x; DROP TABLE customers"}),
    ])
    assert not outs[0].is_error and json.loads(outs[0].text)["rows"] == [[5]]
    assert outs[1].is_error and outs[2].is_error and outs[4].is_error
    assert not outs[3].is_error

    # Bypass the guard: call the DB layer directly -> the engine itself must refuse writes.
    os.environ.update(load_env_file(box.env_file))
    spec = importlib.util.spec_from_file_location("gen_srv", box.generated.server_file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(Exception):
        mod._run("DELETE FROM customers")
    assert mod._run("SELECT COUNT(*) FROM customers")["rows"] == [[5]]


def test_row_limit(env, params):
    box = _box(env, params)
    box.test_connection()
    box.generate()
    assert box.deploy(prefer_docker=False).ok
    o = client.call_tools(box.deploy_result.launch,
                          [("run_select_query", {"sql": "SELECT * FROM order_items", "max_rows": 2})])[0]
    d = json.loads(o.text)
    assert d["row_count"] == 2 and d["truncated"]


def _docker_build_fails_with_unicode(monkeypatch):
    """Docker is up but its build fails, printing a character Windows-1252 cannot decode
    (pip's progress bar), as a real failed build does."""
    real_run = subprocess.run

    def fake_run(cmd, **kwargs):
        if list(cmd[:2]) == ["docker", "build"]:
            code = "import sys; sys.stderr.buffer.write('pip \\u2501\\u2501 failed'.encode()); sys.exit(1)"
            return real_run([sys.executable, "-c", code], **kwargs)
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(deployer, "docker_available", lambda: (True, "29.0"))
    monkeypatch.setattr(deployer.subprocess, "run", fake_run)


@pytest.mark.parametrize("allow_fallback", [False, True])
def test_failed_docker_build_is_reported_not_a_crash(env, params, monkeypatch, allow_fallback):
    box = _box(env, params)
    assert box.test_connection().ok
    box.generate()
    _docker_build_fails_with_unicode(monkeypatch)
    d = deployer.deploy(box.generated, params, box.env_file, prefer_docker=True,
                        allow_fallback=allow_fallback)
    assert any("Docker build failed" in line and "failed" in line.split("failed", 1)[1] for line in d.log)
    if allow_fallback:
        assert d.ok and d.mode == "local-process"   # carries on without Docker
    else:
        assert not d.ok and d.message == "Docker build failed."


def _fake_claude(monkeypatch, calls=(), error=None):
    """Stand in for the Anthropic client so no test reaches the API."""
    import anthropic

    queue, requests = list(calls), []

    def create(**kwargs):
        requests.append(kwargs)
        if error:
            raise error
        if not queue:
            return NS(stop_reason="end_turn", content=[NS(type="text", text="summary")])
        name = queue.pop(0)
        return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=name, name=name, input={})])

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda: NS(messages=NS(create=create)))
    return requests


ALL_STEPS = ["test_connection", "generate_server", "deploy_server", "register_server", "verify_server"]


def test_run_agent_does_every_step_without_a_key(env, params, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    box, steps = _box(env, params), []
    ok, _ = run_agent(box, lambda n, o: steps.append(n))
    assert ok and steps == ALL_STEPS and box.registry.get("test_store")


def test_run_agent_finishes_when_claude_fails(env, params, monkeypatch):
    _fake_claude(monkeypatch, error=RuntimeError("usage limit"))
    box, steps = _box(env, params), []
    ok, note = run_agent(box, lambda n, o: steps.append(n))
    assert ok and steps == ALL_STEPS and "usage limit" in note


def test_run_agent_claude_drives_and_gets_no_rows(env, params, monkeypatch):
    requests = _fake_claude(monkeypatch, calls=ALL_STEPS[1:])
    box, steps = _box(env, params), []
    ok, note = run_agent(box, lambda n, o: steps.append(n))
    assert ok and note == "summary" and steps == ALL_STEPS
    assert box.verify_result.rows                                     # the app still has them
    assert [t["name"] for t in requests[0]["tools"]] == ALL_STEPS     # no query tools offered
    sent = str(requests[-1]["messages"])
    assert "Alice" not in sent and "alice@example.com" not in sent


def test_run_agent_stops_on_bad_connection_without_calling_claude(env, monkeypatch):
    requests = _fake_claude(monkeypatch)
    box = ToolBox(env)
    box.set_parameters(ConnectionParams(name="bad", db_type="SQLite", database="/nope.db"))
    ok, _ = run_agent(box)
    assert not ok and not requests and not box.generated and not box.registry.list()


def test_registered_name_is_not_overwritten_unless_replaced(env, params, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    first = _box(env, params)
    assert run_agent(first)[0]
    env_file, before = first.env_file, first.env_file.read_text(encoding="utf-8")
    other = ConnectionParams(name=params.name, db_type="SQLite",
                             database=str(create_sample_db(env.path.parent / "other.db")))

    second = _box(env, other)
    ok, message = run_agent(second)
    assert not ok and "already registered" in message and not second.generated
    assert second.test_connection().ok                      # the chat or manual path
    assert not execute_tool(second, "generate_server")["ok"]
    assert env_file.read_text(encoding="utf-8") == before

    ok, _ = run_agent(_box(env, other), replace=True)
    assert ok and "other.db" in env_file.read_text(encoding="utf-8")


def test_agent_queries_registered_server(env, params):
    box = _box(env, params)
    assert not execute_tool(box, "list_tables")["ok"]   # nothing registered yet
    assert run_pipeline(box)
    assert "customers" in execute_tool(box, "list_tables")["result"]
    assert execute_tool(box, "run_select_query", {"sql": "SELECT * FROM customers"})["ok"]
    assert not execute_tool(box, "run_select_query", {"sql": "DELETE FROM customers"})["ok"]
