"""Lab 2 - Permit Status Query Agent, as a JSON API."""
from __future__ import annotations

from _common import Api, enter_lab, require, serve

LAB = enter_lab("Lab2_PermitStatusQueryAgent")

from agent.permit_agent import (AgentError, MissingAPIKeyError, ask_permit_agent,  # noqa: E402
                                load_settings)
from core.query_executor import get_permit_count  # noqa: E402
from database.seed import seed  # noqa: E402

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

api = Api("lab2")


@api.get("/status")
def status(_b, _r):
    out = {"examples": EXAMPLE_QUESTIONS, "permit_count": None, "db_error": None,
           "api_key": True, "key_warning": None, "model": None}
    try:
        out["permit_count"] = get_permit_count()
    except Exception:
        out["db_error"] = "The permit database cannot be opened. Run `python -m database.seed` in the lab folder."
    try:
        out["model"] = load_settings()[1]
    except MissingAPIKeyError as exc:
        out["api_key"], out["key_warning"] = False, str(exc)
    return out


@api.post("/ask")
def ask(body, _r):
    (question,) = require(body, "question")
    try:
        resp = ask_permit_agent(question.strip())
    except AgentError as exc:
        return {"error": str(exc)}
    return {"answer": resp.answer, "queries": resp.queries}


app = api.app(on_startup=seed)  # idempotent: creates the table and adds any missing sample permits

if __name__ == "__main__":
    serve(app, 8102)
