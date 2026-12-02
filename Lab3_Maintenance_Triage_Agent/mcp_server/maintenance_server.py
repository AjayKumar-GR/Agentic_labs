"""MCP server exposing EXACTLY two tools to an agent.

LEARNING NOTES
--------------
* A **tool** is a single capability (a function with a name, typed inputs and a
  description) that an agent can call.
* An **MCP server** is a program that *hosts* tools and speaks the Model Context
  Protocol, so ANY MCP client (our agent, Claude Code, another app) can discover
  and call them in a standard way. Here it talks over stdio: the client starts
  this file as a subprocess and exchanges JSON messages through stdin/stdout.
  => Never `print()` in this file: stdout is the protocol channel.
* Two tools = one READ and one WRITE. Read-then-write is the smallest example of
  multi-tool orchestration, and keeping the write tool separate lets us guard it
  with an approval gate:

      get_work_order_queue   read-only, safe
      assign_work_order      writes, but ONLY with valid human approval evidence

* There is deliberately no tool that creates approvals. The AI can read the queue
  and *ask* for an assignment, but it cannot manufacture the human's approval.

Run manually (for debugging):  python -m mcp_server.maintenance_server
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `core`, `database`... importable even when launched as a plain script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from core.assignment_service import assign_with_approval  # noqa: E402
from core.work_order_service import list_queue  # noqa: E402

mcp = FastMCP("maintenance-triage")

QUEUE_FIELDS = ["work_order_id", "machine_name", "machine_type", "location", "description",
                "submitted_by", "created_at", "status", "urgency", "safety_flag", "recommended_crew",
                "assigned_crew", "approval_status", "triaged_at"]


@mcp.tool()
def get_work_order_queue(status: str = "Open", include_triaged: bool = True, limit: int = 100) -> dict:
    """READ tool. Return maintenance work orders that still need a crew assignment.

    Only unassigned work orders with the given status (default 'Open') are returned,
    in priority order (Safety Critical first, then Production Stopping, then Routine,
    oldest first within each). Set include_triaged=false to get only orders the agent
    has not triaged yet. This tool never modifies anything.
    """
    if status not in ("Open", "Assigned", "In Progress", "Completed"):
        return {"success": False, "error": f"Invalid status '{status}'.", "work_orders": []}
    orders = list_queue(status=status, include_triaged=include_triaged, limit=limit)
    trimmed = [{k: o.get(k) for k in QUEUE_FIELDS} for o in orders]
    return {"success": True, "count": len(trimmed), "work_orders": trimmed}


@mcp.tool()
def assign_work_order(work_order_id: str, crew: str, approval_reference: str) -> dict:
    """WRITE tool. Assign a technician crew to a work order - ONLY with human approval.

    Args:
        work_order_id: the work order to assign (must exist and be unassigned).
        crew: crew name or numeric crew_id (must exist and be Available).
        approval_reference: the reference issued when a human clicked Approve for
            exactly this work order and exactly this crew. Single-use.

    The backend validates the approval inside a database transaction. If anything
    is missing or mismatched, nothing is written and an error is returned.
    """
    return assign_with_approval(work_order_id, crew, approval_reference)


if __name__ == "__main__":
    mcp.run(transport="stdio")
