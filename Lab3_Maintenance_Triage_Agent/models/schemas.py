"""Validated data models shared by the agent, backend and UI (Pydantic).

Why Pydantic? LLM output is *untrusted text*. Parsing it into these models means
a bad urgency value, a missing field or a confidence of 7.5 is rejected instead
of silently flowing into the database.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Urgency(str, Enum):
    SAFETY_CRITICAL = "Safety Critical"        # Category A
    PRODUCTION_STOPPING = "Production Stopping"  # Category B
    ROUTINE = "Routine"                          # Category C


# Lower number = more urgent. Used for sorting and for "never downgrade" logic.
URGENCY_RANK = {
    Urgency.SAFETY_CRITICAL: 0,
    Urgency.PRODUCTION_STOPPING: 1,
    Urgency.ROUTINE: 2,
}


class WorkOrderStatus(str, Enum):
    OPEN = "Open"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    COMPLETED = "Completed"


class ApprovalStatus(str, Enum):
    PENDING = "Pending Approval"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    NOT_REQUIRED = "Not Required"


class LLMTriageOutput(BaseModel):
    """Exactly what we ask Claude to return (via a forced tool call)."""
    urgency: Urgency
    safety_flag: bool
    recommended_crew: str
    reasoning: str = Field(min_length=1)
    production_impact: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    symptoms: list[str] = Field(default_factory=list)


class TriageProposal(BaseModel):
    """The final, validated proposal shown to the human reviewer."""
    work_order_id: str
    machine_name: str
    machine_type: str = ""
    location: str = ""
    description: str
    urgency: Urgency
    safety_flag: bool
    recommended_crew: str
    reasoning: str
    production_impact: str = ""
    confidence: float | None = None
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    assigned_crew: str | None = None
    safety_keywords: list[str] = Field(default_factory=list)
    triage_source: str = "AI + safety rules"
    crew_unavailable_warning: str | None = None
