"""The six workflow operations. Both the UI and the Claude agent call these; nothing here
fabricates results - every status comes from a real connection, process, or MCP call."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from core import connection
from core.config import PREFER_DOCKER, slugify
from core.models import ConnectionParams, ConnectionResult
from core.secrets_store import save_secrets
from deployment import deployer
from mcp_server import client
from mcp_server.generator import GeneratedServer, generate_server
from registry.registry import DuplicateRegistration, Registry, RegistrationError

WRITE_PROBES = ["INSERT INTO x VALUES (1)", "UPDATE x SET a=1", "DELETE FROM x", "DROP TABLE x"]


@dataclass
class VerifyResult:
    ok: bool
    tools: list[str] = field(default_factory=list)
    query: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    write_refused: dict[str, bool] = field(default_factory=dict)
    message: str = ""


class ToolBox:
    def __init__(self, registry: Registry | None = None, claude_host=None):
        self.registry = registry or Registry()
        self.claude_host = claude_host  # e.g. add_to_claude_code; None leaves Claude untouched
        self.claude_result: tuple[bool, str] | None = None
        self.params: ConnectionParams | None = None
        self.conn: ConnectionResult | None = None
        self.generated: GeneratedServer | None = None
        self.env_file = None
        self.deploy_result: deployer.DeployResult | None = None
        self.registered: dict | None = None
        self.verify_result: VerifyResult | None = None

    # Step 1
    def set_parameters(self, p: ConnectionParams) -> list[str]:
        errs = connection.validate_params(p)
        if not errs:
            self.params = p
            self.conn = self.generated = self.deploy_result = self.registered = self.verify_result = None
            self.claude_result = None
        return errs

    # Step 2
    def test_connection(self) -> ConnectionResult:
        assert self.params, "Parameters not set"
        self.conn = connection.test_connection(self.params)
        return self.conn

    # Step 3
    def generate(self) -> GeneratedServer:
        self._need_conn()
        name = slugify(self.params.name)
        if not self.registered and self.registry.get(name):  # would overwrite its code and secrets
            raise RuntimeError(f"'{name}' is already registered. Use a different data source name, "
                               "or tick the replace box.")
        self.env_file = save_secrets(self.params)
        self.generated = generate_server(self.params)
        return self.generated

    # Step 4
    def deploy(self, prefer_docker: bool = PREFER_DOCKER, allow_fallback: bool = True):
        self._need_conn()
        if not self.generated:
            raise RuntimeError("Generate the server first.")
        self.deploy_result = deployer.deploy(self.generated, self.params, self.env_file,
                                             prefer_docker=prefer_docker, allow_fallback=allow_fallback)
        return self.deploy_result

    # Step 5
    def register(self) -> dict:
        d = self.deploy_result
        entry = self.registry.register(
            self.generated.slug if self.generated else slugify(self.params.name),
            d.launch if d else {}, connection_ok=bool(self.conn and self.conn.ok),
            deployed=bool(d and d.ok), tools=d.tools if d else [])
        self.registered = entry
        if self.claude_host:
            self.claude_result = self.claude_host(self.generated.slug, entry)
        return entry

    # Step 6
    def verify(self) -> VerifyResult:
        name = self.generated.slug
        entry = self.registry.get(name)
        if not entry:
            self.verify_result = VerifyResult(False, message="Server is not registered.")
            return self.verify_result
        try:
            tools = [t["name"] for t in client.list_tools(entry)]
            tables = json.loads(client.call_tools(entry, [("list_tables", {})])[0].text or "[]")
            if not tables:
                self.verify_result = VerifyResult(False, tools, message="Database has no tables to query.")
                return self.verify_result
            q = f'SELECT * FROM "{tables[0]}"'
            outs = client.call_tools(entry, [("run_select_query", {"sql": q, "max_rows": 5})]
                                     + [("run_select_query", {"sql": w}) for w in WRITE_PROBES])
        except Exception as exc:  # noqa: BLE001
            self.verify_result = VerifyResult(False, message=f"Verification failed: {exc}")
            return self.verify_result
        sel = outs[0]
        refused = {w: o.is_error and "refused" in o.text.lower() for w, o in zip(WRITE_PROBES, outs[1:])}
        if sel.is_error:
            self.verify_result = VerifyResult(False, tools, q, message="SELECT failed: " + sel.text)
            return self.verify_result
        data = json.loads(sel.text)
        ok = all(refused.values())
        self.verify_result = VerifyResult(
            ok, tools, q, data["columns"], data["rows"], refused,
            "Read-only queries work; all write attempts were refused." if ok
            else "A write operation was NOT refused!")
        return self.verify_result

    def query(self, tool: str, args: dict) -> dict:
        """Call one read-only tool on the registered MCP server."""
        entry = self.registry.get(self.generated.slug) if self.registered else None
        if not entry:
            raise RuntimeError("Register the server first (steps 3-5), then ask about the data.")
        out = client.call_tools(entry, [(tool, args)])[0]
        return {"ok": not out.is_error, "message" if out.is_error else "result": out.text}

    def _need_conn(self):
        if not (self.params and self.conn and self.conn.ok):
            raise RuntimeError("A successful connection test is required first.")
