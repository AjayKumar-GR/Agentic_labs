"""Streamlit triage dashboard.

LEARNING NOTES - how the dashboard talks to the backend
-------------------------------------------------------
Streamlit re-runs this whole script top-to-bottom on every click. The dashboard holds
NO business logic: it calls
    * core.work_order_service  - read the queue, store a human's crew change
    * agent.triage_agent       - run triage (AI proposals), and assign_after_approval()
    * core.approval_service    - record a rejection
and the backend decides what is allowed. Hiding or disabling a button is only
convenience: even if someone forged a request, assignment_service refuses any write
without valid approval evidence.

Run:  streamlit run app.py
"""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from agent.triage_agent import TriageAgent, api_key_configured  # noqa: E402
from core import crew_router, work_order_service as wos  # noqa: E402
from core.approval_service import ApprovalError, reject_proposal  # noqa: E402
from database.db import DEFAULT_DB_PATH, resolve_db_path  # noqa: E402
from database.seed import seed_database  # noqa: E402

st.set_page_config(page_title="Maintenance Work Order Triage", page_icon="🛠️", layout="wide")

# label, icon, accent colour, css class. Every state ALSO has a text label + icon (not colour alone).
URGENCY_STYLE = {
    "Safety Critical": ("SAFETY CRITICAL", "🚨", "#b71c1c", "wo-safety"),
    "Production Stopping": ("PRODUCTION STOPPING", "🟠", "#e65100", "wo-prod"),
    "Routine": ("ROUTINE", "🟢", "#2e7d32", "wo-routine"),
    None: ("AWAITING TRIAGE", "⏳", "#546e7a", "wo-untriaged"),
}

st.markdown("""
<style>
.wo-card{border-left:10px solid #888;border-radius:6px;padding:12px 16px;margin-bottom:6px;background:#f7f7f9;color:#1b1b1b}
.wo-safety{border-left-color:#b71c1c;background:#fdecea;border:2px solid #b71c1c;border-left-width:12px}
.wo-prod{border-left-color:#e65100;background:#fff3e0}
.wo-routine{border-left-color:#2e7d32;background:#edf7ee}
.wo-untriaged{border-left-color:#546e7a;background:#eceff1}
.badge{display:inline-block;padding:2px 10px;border-radius:12px;font-weight:700;font-size:.78rem;color:#fff;margin-right:6px}
.small{font-size:.86rem;color:#37474f}
.wo-title{font-size:1.05rem;font-weight:700}
</style>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ setup ----
if "db_ready" not in st.session_state:
    seed_database()          # idempotent: creates tables and fills missing sample data
    st.session_state.db_ready = True


def flash(kind: str, msg: str) -> None:
    st.session_state["flash"] = (kind, msg)


def esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


def get_agent() -> TriageAgent:
    return TriageAgent()


# ---------------------------------------------------------------- sidebar ----
with st.sidebar:
    st.header("Reviewer")
    reviewer = st.text_input("Your name (recorded in the audit trail)", value="Maintenance Lead")
    st.divider()
    st.header("AI triage agent")
    if api_key_configured():
        st.success("Claude API key detected (value hidden).")
    else:
        st.warning("No ANTHROPIC_API_KEY in .env: triage runs in **rules-only** mode. "
                   "Safety detection still works. See README to add a key.")
    if st.button("▶ Run triage on new work orders", type="primary", width="stretch", key="run_triage"):
        bar = st.progress(0.0, text="Calling MCP get_work_order_queue ...")
        try:
            def _p(done, total):
                bar.progress(done / max(total, 1), text=f"Analysed {done}/{total}")
            proposals = get_agent().triage(only_untriaged=True, progress=_p)
            flash("success", f"Triage complete: {len(proposals)} proposal(s) created. "
                             "Nothing has been assigned - review and approve below.")
        except Exception as exc:
            flash("error", f"Triage failed: {type(exc).__name__}: {str(exc)[:200]}")
        st.rerun()
    if st.button("↻ Re-triage ALL open orders", width="stretch", key="retriage",
                 help="Discards current proposals (including crew changes you made) and any unused approvals."):
        wos.reset_triage()
        flash("info", "Open work orders marked for re-triage. Click 'Run triage'.")
        st.rerun()
    st.divider()
    with st.expander("➕ Submit a new work order (operator)"):
        with st.form("new_wo", clear_on_submit=True):
            m_name = st.text_input("Machine name")
            m_type = st.text_input("Machine type")
            loc = st.text_input("Location")
            desc = st.text_area("Problem description")
            by = st.text_input("Submitted by", value="Operator")
            if st.form_submit_button("Submit"):
                try:
                    wid = wos.create_work_order(m_name, m_type, loc, desc, by)
                    flash("success", f"{wid} submitted. Run triage to get a proposal.")
                except ValueError as exc:
                    flash("error", str(exc))
                st.rerun()
    with st.expander("⚙ Demo utilities"):
        st.caption(f"Database: {resolve_db_path()}")
        if st.checkbox("I understand this deletes all current data"):
            if st.button("Reset demo database"):
                p = Path(resolve_db_path())
                if p.exists():
                    p.unlink()
                seed_database()
                flash("success", "Demo database reset to the original seed data.")
                st.rerun()

# ----------------------------------------------------------------- header ----
st.title("Maintenance Work Order Triage")
st.caption("AI-assisted maintenance classification and crew routing with human approval.")

if "flash" in st.session_state:
    kind, msg = st.session_state.pop("flash")
    {"success": st.success, "error": st.error, "info": st.info}.get(kind, st.info)(msg)

m = wos.dashboard_metrics()
cols = st.columns(6)
for col, (label, key) in zip(cols, [("Open work orders", "total_open"), ("🚨 Safety critical", "safety_critical"),
                                    ("🟠 Production stopping", "production_stopping"), ("🟢 Routine", "routine"),
                                    ("Awaiting approval", "awaiting_approval"), ("Assigned", "assigned")]):
    col.metric(label, m[key])
if m["untriaged"]:
    st.info(f"{m['untriaged']} open work order(s) have not been triaged yet. Un-triaged orders that trip the "
            "safety screen are already shown as Safety Critical; click **Run triage** in the sidebar.")

crews = crew_router.list_crews()
available_names = [c["crew_name"] for c in crews if c["availability"] == "Available"]


# ----------------------------------------------------------- actions --------
def do_approve(o: dict) -> None:
    """Human clicked Approve -> backend approval -> MCP assignment -> confirm from the DB."""
    try:
        with st.spinner("Recording approval and calling assign_work_order via MCP ..."):
            result = get_agent().assign_after_approval(o["work_order_id"], o["recommended_crew"], reviewer)
    except ApprovalError as exc:
        flash("error", f"Approval refused: {exc}")
        return
    except Exception as exc:
        flash("error", f"Assignment failed: {type(exc).__name__}")
        return
    if not result.get("success"):
        flash("error", f"Not assigned: {result.get('error')}")
        return
    row = wos.get_work_order(o["work_order_id"])      # independent read-back from SQLite
    if row and row["assigned_crew"] == result["assigned_crew"] and row["status"] == "Assigned":
        flash("success", f"{row['work_order_id']} assigned to {row['assigned_crew']} "
                         f"(confirmed in database, approved by {row['approved_by']}).")
    else:
        flash("error", "The tool reported success but the database does not confirm it. Please check the audit log.")


def render_card(o: dict) -> None:
    label, icon, color, css = URGENCY_STYLE.get(o["urgency"], URGENCY_STYLE[None])
    triaged = bool(o["triaged_at"])
    keywords = json.loads(o["safety_keywords"] or "[]")
    safety_txt = "⚠️ SAFETY HAZARD FLAGGED" if o["safety_flag"] else "No safety flag"
    approval = o["approval_status"]
    if o.get("proposal_modified_by"):
        approval += f" (crew changed by {o['proposal_modified_by']} - needs a new approval)"
    with st.container(border=True):
        st.markdown(f"""
<div class="wo-card {css}">
 <div><span class="badge" style="background:{color}">{icon} {label}</span>
      <span class="wo-title">{esc(o['work_order_id'])} · {esc(o['machine_name'])}</span></div>
 <div class="small">{esc(o['machine_type'])} · 📍 {esc(o['location'])} · submitted {esc(o['created_at'])} by {esc(o['submitted_by'])}</div>
 <p style="margin:8px 0 4px 0"><b>Description:</b> {esc(o['description'])}</p>
 <div><b>Safety:</b> {safety_txt}{(' — matched: ' + esc(', '.join(keywords))) if keywords else ''}</div>
 <div><b>Recommended crew:</b> {esc(o['recommended_crew'] or '— (run triage)')}
      &nbsp;|&nbsp; <b>Approval:</b> {esc(approval)}
      &nbsp;|&nbsp; <b>Assignment:</b> Not assigned</div>
 {f"<div class='small'><b>AI reasoning:</b> {esc(o['ai_reasoning'])}</div>" if o['ai_reasoning'] else ''}
 {f"<div class='small'><b>Production impact:</b> {esc(o['production_impact'])}"
  f" &nbsp;|&nbsp; <b>Confidence:</b> {o['confidence']:.0%} &nbsp;|&nbsp; <b>Source:</b> {esc(o['triage_source'])}</div>"
  if o['production_impact'] and o['confidence'] is not None else
  (f"<div class='small'><b>Production impact:</b> {esc(o['production_impact'])} &nbsp;|&nbsp; <b>Source:</b> {esc(o['triage_source'])}</div>" if o['production_impact'] else '')}
</div>""", unsafe_allow_html=True)

        wid = o["work_order_id"]
        c1, c2, c3 = st.columns([2, 3, 1])
        can_approve = triaged and bool(o["recommended_crew"]) and bool(reviewer.strip())
        if c1.button(f"✅ Approve & assign to {o['recommended_crew']}" if triaged else "✅ Approve (triage first)",
                     key=f"approve_{wid}", type="primary", disabled=not can_approve):
            do_approve(o)
            st.rerun()
        with c2.expander("✏️ Change crew"):
            default = available_names.index(o["recommended_crew"]) if o["recommended_crew"] in available_names else 0
            # The key includes the proposal: Streamlit keeps a widget's old value for as long as its key
            # is unchanged, so a new proposal needs a new key for the dropdown to show it.
            pick = st.selectbox("Choose a different crew", available_names, index=default,
                                key=f"pick_{wid}_{o['recommended_crew']}")
            st.caption("Changing the crew only updates the PROPOSAL. You must still click Approve.")
            if st.button("Propose this crew", key=f"change_{wid}", disabled=not reviewer.strip()):
                try:
                    new = wos.change_proposed_crew(wid, pick, reviewer)
                    flash("info", f"{wid}: proposal changed to {new}. Not assigned yet - click Approve to assign.")
                except ApprovalError as exc:
                    flash("error", str(exc))
                st.rerun()
        if c3.button("🚫 Reject", key=f"reject_{wid}", disabled=not reviewer.strip()):
            try:
                reject_proposal(wid, reviewer, "Rejected from dashboard")
                flash("info", f"{wid}: proposal rejected. No assignment written; the work order stays in the queue.")
            except ApprovalError as exc:
                flash("error", str(exc))
            st.rerun()


# ----------------------------------------------------------------- queue -----
st.subheader("Work order queue — priority order")
st.caption("Priority rule (fixed, not user-sortable): 🚨 Safety Critical → 🟠 Production Stopping → 🟢 Routine; "
           "oldest submission first within each level. Un-triaged non-safety orders sit above Routine.")
queue = wos.list_queue()
if not queue:
    st.success("No open work orders awaiting assignment.")
for order in queue:
    render_card(order)

# -------------------------------------------------------------- assigned -----
st.subheader("Assigned work orders")
assigned = wos.list_assigned()
if assigned:
    df = pd.DataFrame([{
        "Work order": a["work_order_id"], "Machine": a["machine_name"], "Assigned crew": a["assigned_crew"],
        "Assignment timestamp": a["assignment_timestamp"], "Approval status": a["approval_status"],
        "Approved by": a["approved_by"], "Work status": a["status"],
        "Approval ref": a["approval_reference"]} for a in assigned])
    st.dataframe(df, width="stretch", hide_index=True)
else:
    st.caption("Nothing assigned yet.")

with st.expander("📜 Audit trail (latest 50 events)"):
    st.dataframe(pd.DataFrame(wos.list_audit_log(50)), width="stretch", hide_index=True)
