"""Lab 5 - On-the-Fly MCP Server Builder, as a JSON API.

The ToolBox holds the wizard's state (one builder session, like one Streamlit
session). Long operations (the agent build, deploy) run as a background job so
the UI can show each step as it completes.
"""
from __future__ import annotations

import json
import threading

from _common import Api, ApiError, enter_lab, require, run_job, serve

LAB = enter_lab("lab5_MCP_builder")

from agent.agent import execute_tool, llm_available, run_agent, run_llm_agent  # noqa: E402
from agent.toolbox import ToolBox  # noqa: E402
from core.config import MAX_ROWS, PREFER_DOCKER, SAMPLE_DB  # noqa: E402
from core.conn_string import parse_connection_string  # noqa: E402
from core.models import DB_TYPES, DEFAULT_PORTS, ConnectionParams  # noqa: E402
from database.sample import create_sample_db  # noqa: E402
from deployment.deployer import docker_available  # noqa: E402
from mcp_server import client  # noqa: E402
from registry.claude_code import add_to_claude_code  # noqa: E402

STEPS = ["Connect", "Test", "Generate", "Deploy", "Register", "Verify"]
api = Api("lab5")
_lock = threading.RLock()
state = {"box": ToolBox(claude_host=add_to_claude_code), "job": None, "errors": {}}


def box() -> ToolBox:
    return state["box"]


def stage(b: ToolBox) -> int:
    if b.verify_result and b.verify_result.ok:
        return 6
    if b.registered:
        return 5
    if b.deploy_result and b.deploy_result.ok:
        return 4
    if b.generated:
        return 3
    if b.conn and b.conn.ok:
        return 2
    if b.params:
        return 1
    return 0


def snapshot() -> dict:
    b = box()
    gen = None
    if b.generated:
        try:
            code = b.generated.server_file.read_text(encoding="utf-8")[-2500:]
        except OSError:
            code = ""
        gen = {"slug": b.generated.slug, "directory": str(b.generated.directory), "code": code}
    return {
        "stage": stage(b), "steps": STEPS,
        "params": b.params.public_dict() if b.params else None,
        "conn": b.conn, "generated": gen,
        "deploy": {k: v for k, v in vars(b.deploy_result).items() if k != "launch"} if b.deploy_result else None,
        "registered": bool(b.registered),
        "claude_result": list(b.claude_result) if b.claude_result else None,
        "verify": b.verify_result,
        "job": state["job"],
        "errors": state["errors"],
    }


@api.get("/status")
def status(_b, _r):
    ok, info = docker_available()
    return {"docker": {"ok": ok, "info": info}, "llm": llm_available(), "max_rows": MAX_ROWS,
            "prefer_docker": PREFER_DOCKER, "db_types": DB_TYPES, "default_ports": DEFAULT_PORTS,
            "sample_db": str(SAMPLE_DB)}


@api.get("/state")
def get_state(_b, _r):
    return snapshot()


@api.post("/parse")
def parse(body, _r):
    (raw,) = require(body, "conn_string")
    try:
        return parse_connection_string(raw)
    except ValueError as exc:
        raise ApiError(str(exc))


def _job_runner(fn):
    job = state["job"]

    def on_step(name: str, out: dict) -> None:
        job["steps"].append({"name": name, "ok": bool(out.get("ok")), "message": str(out.get("message", ""))})

    try:
        ok, note = fn(on_step)
        job.update(ok=ok, note=note)
    except Exception as exc:
        job.update(ok=False, note=f"{type(exc).__name__}: {exc}")
    finally:
        job["running"] = False


def _start_job(fn) -> dict:
    with _lock:
        if state["job"] and state["job"]["running"]:
            raise ApiError("The agent is still working. Wait for it to finish.", 409)
        state["job"] = {"running": True, "steps": [], "ok": None, "note": ""}
        state["errors"] = {}
    run_job(_job_runner, fn)  # outside the lock, so status requests are not blocked while it runs
    return snapshot()


@api.post("/build")
def build(body, _r):
    """Step 1: take the connection form, then let the agent run every remaining step."""
    try:
        port = int(body.get("port") or 0)
    except (TypeError, ValueError):
        raise ApiError("Port must be a number.")
    p = ConnectionParams(
        name=str(body.get("name", "")), db_type=str(body.get("db_type", "SQLite")),
        host=str(body.get("host", "")), ip=str(body.get("ip", "")), port=port,
        database=str(body.get("database", "")), username=str(body.get("username", "")),
        password=str(body.get("password", "")))
    with _lock:
        if state["job"] and state["job"]["running"]:
            raise ApiError("The agent is still working. Wait for it to finish.", 409)
        errs = box().set_parameters(p)
    if errs:
        raise ApiError("Please fix: " + " ".join(errs))
    replace = bool(body.get("replace"))
    return _start_job(lambda on_step: run_agent(box(), on_step, replace=replace))


@api.post("/retry")
def retry(_b, _r):
    if not box().params:
        raise ApiError("Fill in the connection form first.")
    return _start_job(lambda on_step: run_agent(box(), on_step))


@api.post("/step/{name}")
def step(body, request):
    name = request.path_params["name"]
    b = box()
    with _lock:
        if state["job"] and state["job"]["running"]:
            raise ApiError("The agent is still working. Wait for it to finish.", 409)
        if name == "generate":
            out = execute_tool(b, "generate_server")
        elif name == "deploy":
            try:
                d = b.deploy(prefer_docker=bool(body.get("prefer_docker", PREFER_DOCKER)))
                out = {"ok": d.ok, "message": d.message, "log": d.log}
            except RuntimeError as exc:
                out = {"ok": False, "message": str(exc)}
        elif name == "register":
            out = execute_tool(b, "register_server")
        elif name == "verify":
            v = b.verify()
            out = {"ok": v.ok, "message": v.message}
        else:
            raise ApiError(f"Unknown step '{name}'.", 404)
    state["errors"] = {} if out.get("ok") else {name: out}
    return snapshot()


@api.post("/replace-registration")
def replace_registration(_b, _r):
    b = box()
    if not b.generated:
        raise ApiError("Nothing has been generated yet.")
    b.registry.unregister(b.generated.slug)
    state["errors"] = {}
    return snapshot()


@api.post("/query")
def query(body, _r):
    (sql,) = require(body, "sql")
    b = box()
    if not (b.verify_result and b.verify_result.ok):
        raise ApiError("Finish all six steps first.")
    o = client.call_tools(b.registry.get(b.generated.slug), [("run_select_query", {"sql": sql})])[0]
    if o.is_error:
        return {"ok": False, "error": o.text}
    return {"ok": True, "result": json.loads(o.text)}


@api.post("/chat")
def chat(body, _r):
    (message,) = require(body, "message")
    if not llm_available():
        raise ApiError("Set ANTHROPIC_API_KEY in lab5_MCP_builder/.env to chat with the agent.")
    if not box().params:
        raise ApiError("Fill in the connection form first.")
    steps: list[dict] = []
    try:
        reply = run_llm_agent(box(), message,
                              lambda n, o: steps.append({"name": n, "ok": bool(o.get("ok")),
                                                         "message": str(o.get("message", ""))}))
    except Exception as exc:
        return {"ok": False, "reply": f"Agent failed: {type(exc).__name__}: {exc}", "steps": steps,
                "state": snapshot()}
    return {"ok": True, "reply": reply or "The agent returned no text.", "steps": steps, "state": snapshot()}


@api.get("/registry")
def registry(_b, _r):
    return [{"name": n, "mode": e.get("mode"), "tools": e.get("tools", []),
             "registered_at": e.get("registered_at")} for n, e in box().registry.list().items()]


@api.post("/reset")
def reset(_b, _r):
    with _lock:
        if state["job"] and state["job"]["running"]:
            raise ApiError("The agent is still working. Wait for it to finish.", 409)
        state.update(box=ToolBox(claude_host=add_to_claude_code), job=None, errors={})
    return snapshot()


app = api.app(on_startup=create_sample_db)

if __name__ == "__main__":
    serve(app, 8105)
