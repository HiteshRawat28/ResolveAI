from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IncidentSummary(StrictModel):
    id: UUID
    title: str
    incident_type: str
    severity: str
    status: str
    correlation_key: str
    created_at: datetime
    updated_at: datetime


class ScenarioLaunchRequest(StrictModel):
    seed: int = Field(default=7319, ge=-(2**63), le=2**63 - 1)


class ScenarioLaunchResponse(StrictModel):
    incident_id: UUID
    scenario_run_id: UUID
    payment_id: UUID
    status: str


class WorkflowNodeView(StrictModel):
    id: str
    label: str
    lane: str
    status: str


class IncidentDetail(StrictModel):
    incident: IncidentSummary
    scenario: dict[str, Any]
    workflow_nodes: list[WorkflowNodeView]
    evidence: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    root_causes: list[dict[str, Any]]
    tool_executions: list[dict[str, Any]]
    resolution_plan: dict[str, Any] | None
    invariants: list[dict[str, Any]]
    verification_results: list[dict[str, Any]]
    current_business_state: dict[str, Any]
    before_state: dict[str, Any]
    after_state: dict[str, Any]
