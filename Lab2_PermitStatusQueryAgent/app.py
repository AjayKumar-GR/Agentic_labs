"""Streamlit demo UI for the Permit Status Query Agent.

Run with:  streamlit run app.py

The UI itself contains NO database or AI logic. It only:
  1. collects a question,
  2. calls ask_permit_agent() (agent/permit_agent.py), which talks to Claude and the MCP server,
  3. displays the answer, the exact SQL, and the real rows returned.
"""
import pandas as pd
import streamlit as st

from agent.permit_agent import AgentError, ask_permit_agent, load_settings, MissingAPIKeyError
from core.query_executor import QueryError, get_permit_count

EXAMPLE_QUESTIONS = [
    "How many permits are in the database?",
    "How many electrical permits are pending?",
    "Show all pending permits.",
    "How many permits were submitted in June?",
    "Show approved plumbing permits.",
    "Which permits are currently under review?",
    "How many permits were rejected?",
    "Show the five most recent permit applications.",
    "How many permits are pending for each permit type?",
    "How many electrical permits are still pending from June?",
]

st.set_page_config(page_title="Permit Status Query Agent", page_icon="🏛️", layout="wide")

st.title("Permit Status Query Agent")
st.caption("Ask questions about building permit applications in natural language.")

if "turns" not in st.session_state:
    st.session_state.turns = []  # each turn: {"question", "response" or "error"}

# ---- Sidebar: database info + example questions ----------------------------
with st.sidebar:
    st.subheader("Database information")
    try:
        st.metric("Permit records available", get_permit_count())
    except (QueryError, Exception):
        st.error("The permit database cannot be opened. Run `python -m database.seed` and refresh.")

    st.subheader("Example questions")
    clicked = None
    for i, example in enumerate(EXAMPLE_QUESTIONS):
        if st.button(example, key=f"ex{i}", use_container_width=True):
            clicked = example

    st.caption("Read-only: the agent can only run SELECT queries on the permits table.")

try:
    load_settings()
except MissingAPIKeyError as exc:
    st.warning(str(exc))


def render_turn(turn):
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        if "error" in turn:
            st.error(turn["error"])
            return
        response = turn["response"]
        st.markdown("**Answer**")
        st.write(response.answer)
        for n, q in enumerate(response.queries, start=1):
            label = f"SQL query {n}" if len(response.queries) > 1 else "SQL query"
            st.markdown(f"**{label}**")
            st.code(q.sql, language="sql")
            if not q.ok:
                st.error(f"Query was not executed successfully: {q.error}")
                continue
            if q.rows:
                st.markdown(f"**Results** ({len(q.rows)} row{'s' if len(q.rows) != 1 else ''})")
                st.dataframe(pd.DataFrame(q.rows, columns=q.columns), use_container_width=True, hide_index=True)
                if q.truncated:
                    st.info("Only the first 100 rows are shown.")
            else:
                st.info("No matching records were found.")


# ---- Chat history + new question -------------------------------------------
for turn in st.session_state.turns:
    render_turn(turn)

typed = st.chat_input("Ask a question about permits, e.g. How many electrical permits are pending?")
question = typed or clicked

if question:
    turn = {"question": question}
    with st.spinner("Asking the agent..."):
        try:
            turn["response"] = ask_permit_agent(question)
        except AgentError as exc:
            turn["error"] = str(exc)
        except Exception:
            turn["error"] = "Something unexpected went wrong. Please try again."
    st.session_state.turns.append(turn)
    st.rerun()
