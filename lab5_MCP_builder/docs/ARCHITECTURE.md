# Architecture

```
Streamlit UI (app.py) ──┐
Claude agent (agent/agent.py, tool use) ──┤──> ToolBox (agent/toolbox.py)
                                              1 set_parameters   core/connection.validate_params
                                              2 test_connection  core/connection (real read-only connect)
                                              3 generate         mcp_server/generator (+ secrets_store)
                                              4 deploy           deployment/deployer (validate → docker build/run
                                                                 or local process → MCP tool-discovery smoke test)
                                              5 register         registry/registry (needs conn ok + deployed; no dupes)
                                              6 verify           mcp_server/client: list tools, real SELECT, write probes
```

## How the agent generates, deploys, registers, verifies
1. **Generate** – `server_template.py.tmpl` is filled with the source slug, limits and the stdlib-only SQL guard.
   Credentials are written separately to `data/secrets/<name>.env`.
2. **Validate** – `mcp_server/validator.py` parses the code (AST): required tools, import allow-list, no
   `eval/exec/subprocess`, no hard-coded secrets, the password value not present, `validate_select` is called,
   read-only connection settings present.
3. **Deploy** – Docker image built from the generated `Dockerfile` (no secrets baked in), else local process.
   "Success" requires the server to answer a real MCP `tools/list` over stdio.
4. **Register** – an `mcpServers`-style entry (command, args, env-file path) is added to `registry/mcp_registry.json`.
5. **Verify** – the host launches the *registered* entry, discovers tools, runs `SELECT * FROM <first table>`,
   and sends INSERT/UPDATE/DELETE/DROP, requiring each to be refused.

The Claude agent calls the same ToolBox via tool use; without an API key a deterministic orchestrator
(`run_pipeline`) drives it. Tool results given to Claude never include the password.

## Generated server tools
`list_tables`, `describe_table(table_name)`, `run_select_query(sql, max_rows)`.
