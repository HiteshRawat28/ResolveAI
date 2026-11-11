from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from resolveai_api.retrieval.schemas import AgentSourceView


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
    workflow_run_id: UUID


class WorkflowRecoveryView(StrictModel):
    run_id: UUID
    status: str
    current_node: str | None
    next_nodes: list[str]
    checkpoint_id: str | None
    attempt_count: int
    max_attempts: int
    deadline_at: datetime
    lease_expires_at: datetime | None
    last_error_code: str | None
    replay_count: int


class CheckpointReplayRequest(StrictModel):
    checkpoint_id: str = Field(min_length=1, max_length=100)


class ApprovalDecisionRequest(StrictModel):
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalView(StrictModel):
    id: UUID
    incident_id: UUID
    incident_title: str
    resolution_plan_id: UUID
    plan_version: int
    plan_hash: str
    status: str
    risk_reasons: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    verification_criteria: list[dict[str, Any]]
    requested_at: datetime
    expires_at: datetime | None
    decided_at: datetime | None
    history: list[dict[str, Any]]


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
    sources: list[AgentSourceView]
    tool_executions: list[dict[str, Any]]
    resolution_plan: dict[str, Any] | None
    invariants: list[dict[str, Any]]
    verification_results: list[dict[str, Any]]
    current_business_state: dict[str, Any]
    before_state: dict[str, Any]
    after_state: dict[str, Any]
    workflow_recovery: WorkflowRecoveryView | None
    approval: ApprovalView | None
