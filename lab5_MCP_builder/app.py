"""Lab 5 - On-the-Fly MCP Server Builder (Streamlit UI)."""
import pandas as pd
import streamlit as st

from agent.agent import execute_tool, llm_available, run_agent, run_llm_agent
from agent.toolbox import ToolBox
from core.config import MAX_ROWS, PREFER_DOCKER, SAMPLE_DB
from core.conn_string import parse_connection_string
from core.models import DB_TYPES, DEFAULT_PORTS, ConnectionParams
from database.sample import create_sample_db
from deployment.deployer import docker_available
from registry.claude_code import add_to_claude_code

st.set_page_config(page_title="MCP Server Builder", page_icon="🔌", layout="centered")
create_sample_db()

STEPS = ["Connect", "Test", "Generate", "Deploy", "Register", "Verify"]

if "box" not in st.session_state:
    st.session_state.box = ToolBox(claude_host=add_to_claude_code)
    st.session_state.log = []
box: ToolBox = st.session_state.box


def stage() -> int:
    """0..6 = how many steps are complete."""
    if box.verify_result and box.verify_result.ok:
        return 6
    if box.registered:
        return 5
    if box.deploy_result and box.deploy_result.ok:
        return 4
    if box.generated:
        return 3
    if box.conn and box.conn.ok:
        return 2
    if box.params:
        return 1
    return 0


done = stage()
st.markdown("## 🔌 On-the-Fly MCP Server Builder")
st.caption("Connect a database to your AI platform — no code needed. **Strictly read-only (SELECT only).**")
cols = st.columns(len(STEPS))
for i, (c, s) in enumerate(zip(cols, STEPS)):
    mark = "✅" if i < max(done - 0, 0) and i < done else ("🔵" if i == done else "⚪")
    c.markdown(f"<div style='text-align:center;font-size:0.8rem'>{mark}<br>{i + 1}. {s}</div>",
               unsafe_allow_html=True)
st.progress(done / 6)

with st.sidebar:
    st.header("Environment")
    ok, info = docker_available()
    st.write("Docker:", f"✅ running ({info})" if ok else "⚠️ not running")
    if not ok:
        st.caption(info)
    st.write("Claude agent:", "✅ API key set" if llm_available() else "⚠️ no ANTHROPIC_API_KEY (deterministic mode)")
    st.write(f"Query limits: {MAX_ROWS} rows")
    if st.button("Start over"):
        st.session_state.box = ToolBox(claude_host=add_to_claude_code)
        st.session_state.pop("agent_reply", None)
        st.session_state.pop("build", None)
        st.rerun()


def build_with_agent(replace: bool = False) -> None:
    """Let the agent do all remaining steps, showing each one; keep the outcome for reruns."""
    steps: list[str] = []

    def on_step(name: str, out: dict) -> None:
        steps.append(("✅ " if out.get("ok") else "❌ ") + name + " — " + str(out.get("message", "")))
        st.write(steps[-1])

    with st.status("Agent working…", expanded=True) as s:
        ok, note = run_agent(box, on_step, replace=replace)
        s.update(label="Done" if ok else "Stopped", state="complete" if ok else "error")
    st.session_state.build = (ok, note, steps)


def show_build() -> None:
    if "build" in st.session_state:
        ok, note, steps = st.session_state.build
        (st.info if ok else st.error)(note)
        if steps:
            with st.expander("Steps the agent ran", expanded=not ok):
                for line in steps:
                    st.write(line)


# ---------------- Step 1 + 2: Connection wizard ----------------
st.subheader("Steps 1–2 · Connection")
if done >= 2:
    c = box.conn
    st.success(f"🟢 Connected — {c.message}")
    st.caption(f"Tables: {', '.join(c.tables) or '(none)'}")
else:
    def fill_from_string():
        try:
            f = parse_connection_string(st.session_state.conn_string)
        except ValueError as exc:
            st.session_state.parse_msg = (False, str(exc))
            return
        kind = f["db_type"]
        st.session_state.db_type = kind
        st.session_state[f"database_{kind}"] = f.get("database", "")
        if kind == "PostgreSQL":
            st.session_state.host = f["host"]
            st.session_state.ip = ""  # a leftover IP would override the pasted host
            st.session_state[f"port_{kind}"] = f["port"]
            st.session_state.user = f.get("username", "")
            st.session_state.pw = f.get("password", "")
        st.session_state.conn_string = ""  # do not keep the pasted password around
        st.session_state.parse_msg = (True, "Fields filled in below. Check them, then press Connect and build.")

    st.text_input("Paste a connection string (optional)", type="password", key="conn_string",
                  placeholder="postgresql://user:password@localhost:5432/dbname")
    st.button("Fill fields", on_click=fill_from_string)
    if "parse_msg" in st.session_state:
        ok_parse, msg = st.session_state.pop("parse_msg")
        (st.success if ok_parse else st.error)(msg)

    db_type = st.selectbox("Database type", DB_TYPES, key="db_type")
    st.session_state.setdefault(f"port_{db_type}", DEFAULT_PORTS[db_type])
    st.session_state.setdefault(f"database_{db_type}", str(SAMPLE_DB) if db_type == "SQLite" else "")
    with st.form("conn_form"):
        name = st.text_input("Data source name", value="my_store", help="Letters/numbers, used to name the server")
        a, b = st.columns(2)
        host = a.text_input("Server / hostname", disabled=db_type == "SQLite", placeholder="localhost", key="host")
        ip = b.text_input("IP address (optional)", disabled=db_type == "SQLite", placeholder="127.0.0.1", key="ip")
        a, b = st.columns(2)
        port = a.number_input("Port", 0, 65535, disabled=db_type == "SQLite", key=f"port_{db_type}")
        database = b.text_input("Database name" if db_type != "SQLite" else "Database file path",
                                key=f"database_{db_type}")
        a, b = st.columns(2)
        user = a.text_input("Username", disabled=db_type == "SQLite", key="user")
        pw = b.text_input("Password", type="password", disabled=db_type == "SQLite", key="pw")
        replace = st.checkbox("Replace an existing server with the same name")
        if llm_available():
            st.caption("The connection details except the password are sent to the Claude API.")
        go = st.form_submit_button("🤖 Connect and build", type="primary")
    if go:
        p = ConnectionParams(name, db_type, host, ip, int(port), database, user, pw)
        errs = box.set_parameters(p)
        if errs:
            st.error("Please fix: " + " ".join(errs))
        else:
            build_with_agent(replace)
            if box.conn and box.conn.ok:
                st.rerun()
            else:  # nothing was built: show why and let the user correct the fields
                show_build()
                st.session_state.pop("build")
                st.info("Correct the fields above and press **Connect and build** again to retry.")
    st.caption("Tip: the sample SQLite database is pre-filled so you can try the whole flow right away.")

# ---------------- Steps 3-6 ----------------
def show(name: str, out: dict):
    st.session_state.log.append((name, out))


if done >= 2:
    st.divider()
    left, right = st.columns([3, 2])
    left.subheader("Steps 3–6 · Build, deploy, register, verify")
    prefer = right.checkbox("Prefer Docker (manual deploy)", value=PREFER_DOCKER)
    show_build()
    if done < 6 and left.button("🤖 Retry the remaining steps", type="primary"):
        build_with_agent()
        st.rerun()

    def step_box(title, ok_cond, action_label, action, detail):
        with st.container(border=True):
            st.markdown(f"**{title}** " + ("✅" if ok_cond else ""))
            if ok_cond:
                detail()
            elif st.button(action_label, key=title):
                action()
                st.rerun()

    step_box("Step 3 · Generate MCP server", done >= 3, "Generate",
             lambda: execute_tool(box, "generate_server"),
             lambda: (st.caption(f"Generated in {box.generated.directory}"),
                      st.expander("View generated server.py (no secrets inside)").code(
                          box.generated.server_file.read_text(encoding="utf-8")[-2500:], "python")))

    def deploy_action():
        d = box.deploy(prefer_docker=prefer)
        if not d.ok:
            st.session_state.deploy_err = d
    step_box("Step 4 · Deploy", done >= 4, "Validate & deploy", deploy_action,
             lambda: (st.success(box.deploy_result.message), st.caption(" · ".join(box.deploy_result.log))))
    if done == 3 and st.session_state.get("deploy_err"):
        st.error(st.session_state.deploy_err.message)
        st.caption(" · ".join(st.session_state.deploy_err.log))

    def register_action():
        out = execute_tool(box, "register_server")
        if not out["ok"]:
            st.session_state.reg_err = out["message"]
    def register_detail():
        st.success(f"Registered '{box.generated.slug}' in the host MCP registry")
        if box.claude_result:
            added, note = box.claude_result
            (st.info if added else st.warning)(note)

    step_box("Step 5 · Register with host", done >= 5, "Register", register_action, register_detail)
    if done == 4 and st.session_state.get("reg_err"):
        st.error(st.session_state.reg_err)
        if "already registered" in st.session_state.reg_err and st.button("Replace existing registration"):
            box.registry.unregister(box.generated.slug)
            st.session_state.reg_err = None
            st.rerun()

    step_box("Step 6 · Verify read-only queries", done >= 6, "Run verification",
             lambda: box.verify(), lambda: None)
    v = box.verify_result
    if v and not v.ok:
        st.error(v.message)

# ---------------- Final screen ----------------
if done >= 6:
    v, d = box.verify_result, box.deploy_result
    st.success(f"🎉 **{box.generated.slug}** is connected and ready for read-only queries")
    st.markdown(f"**Deployment:** `{d.mode}`  ·  **Tools:** " + ", ".join(f"`{t}`" for t in v.tools))
    st.markdown(f"**Verification query:** `{v.query}`")
    st.dataframe(pd.DataFrame(v.rows, columns=v.columns), width='stretch')
    st.markdown("**Write operations refused:**")
    for q, r in v.write_refused.items():
        st.write(("🛡️ refused" if r else "⚠️ ALLOWED"), f"`{q}`")
    st.divider()
    st.subheader("Try your own read-only query")
    from mcp_server import client
    q = st.text_input("SQL", value=f'SELECT * FROM "{v.query.split(chr(34))[1]}"')
    if st.button("Run query"):
        o = client.call_tools(box.registry.get(box.generated.slug), [("run_select_query", {"sql": q})])[0]
        (st.error if o.is_error else st.json)(o.text if o.is_error else __import__("json").loads(o.text))

# ---------------- Chat agent ----------------
if box.params:
    st.divider()
    with st.expander("💬 Ask the Claude agent", expanded="agent_reply" in st.session_state):
        if not llm_available():
            st.info("Set ANTHROPIC_API_KEY in .env to chat with the Claude-powered agent. "
                    "The buttons above work without it.")
        else:
            msg = st.text_input("Message", value="Please run the remaining steps and summarise.")
            st.caption("Query results are sent to the Claude API so the agent can answer.")
            if st.button("Send"):
                with st.spinner("Agent working…"):
                    try:
                        st.session_state.agent_reply = (True, run_llm_agent(box, msg, show))
                    except Exception as exc:  # noqa: BLE001 - show API errors instead of a traceback
                        st.session_state.agent_reply = (False, f"Agent failed: {type(exc).__name__}: {exc}")
                st.rerun()  # refresh the step indicators; the reply is kept in session state
            if "agent_reply" in st.session_state:
                reply_ok, reply = st.session_state.agent_reply
                (st.markdown if reply_ok else st.error)(reply or "The agent returned no text.")
