from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from resolveai_api.domain.enums import IncidentSeverity, IncidentStatus, IncidentType
from resolveai_api.policy.schemas import PolicyDecision, PolicyViolation
from resolveai_api.tools.schemas import CreateOrderInput, SendNotificationInput, ToolOutcome


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WorkflowFinalStatus(StrEnum):
    RUNNING = "running"
    RESOLVED = "resolved"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


class WorkflowIncident(StrictModel):
    id: UUID
    incident_type: IncidentType
    status: IncidentStatus
    severity: IncidentSeverity
    title: str
    description: str
    correlation_key: str
    version: int = Field(ge=1)
    payment_id: UUID
    scenario_run_id: UUID | None = None


class InvestigationTask(StrictModel):
    node: Literal["payment_investigator", "order_investigator", "inventory_investigator"]
    objective: str
    status: Literal["assigned", "completed"]


class Evidence(StrictModel):
    id: str
    node: str
    source: str
    execution_id: UUID | None = None
    facts: dict[str, Any]


class Finding(StrictModel):
    id: str
    node: str
    summary: str
    evidence_ids: list[str]


class CandidateRootCause(StrictModel):
    code: str
    summary: str
    confidence: Decimal = Field(ge=0, le=1)
    evidence_ids: list[str]


class CreateOrderPlanAction(StrictModel):
    tool: Literal["create_order"]
    input: CreateOrderInput


class SendNotificationPlanAction(StrictModel):
    tool: Literal["send_notification"]
    input: SendNotificationInput


PlanAction = Annotated[
    CreateOrderPlanAction | SendNotificationPlanAction,
    Field(discriminator="tool"),
]


class ScriptedPlan(StrictModel):
    actions: list[PlanAction]
    verification_criteria: list[str]
    root_causes: list[CandidateRootCause]


class ResolutionPlanState(StrictModel):
    id: UUID
    version: int = Field(ge=1)
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: str
    actions: list[PlanAction]
    verification_criteria: list[str]


class RiskDecision(StrictModel):
    action_index: int = Field(ge=0)
    tool: str
    decision: PolicyDecision
    violations: list[PolicyViolation] = Field(default_factory=list)


class ToolExecutionSummary(StrictModel):
    execution_id: UUID
    node: str
    tool: str
    outcome: ToolOutcome
    error_code: str | None = None
    resource_id: UUID | None = None


class VerificationResult(StrictModel):
    code: str
    passed: bool
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)


def _merge_records(left: list[Any], right: list[Any]) -> list[Any]:
    records = [*left, *right]
    return sorted(records, key=lambda item: item.model_dump_json())


def _merge_names(left: list[str], right: list[str]) -> list[str]:
    return sorted(set(left) | set(right))


def _merge_tasks(
    left: list[InvestigationTask], right: list[InvestigationTask]
) -> list[InvestigationTask]:
    tasks = {task.node: task for task in left}
    tasks.update({task.node: task for task in right})
    return [tasks[node] for node in sorted(tasks)]


class WorkflowState(TypedDict):
    incident: WorkflowIncident
    investigation_tasks: Annotated[list[InvestigationTask], _merge_tasks]
    evidence: Annotated[list[Evidence], _merge_records]
    findings: Annotated[list[Finding], _merge_records]
    candidate_root_causes: Annotated[list[CandidateRootCause], _merge_records]
    resolution_plan: ResolutionPlanState | None
    risk_decisions: Annotated[list[RiskDecision], _merge_records]
    tool_executions: Annotated[list[ToolExecutionSummary], _merge_records]
    verification_results: Annotated[list[VerificationResult], _merge_records]
    final_status: WorkflowFinalStatus
    completed_nodes: Annotated[list[str], _merge_names]
