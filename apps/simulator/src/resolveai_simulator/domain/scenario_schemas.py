from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .faults import FaultDecision, FaultSpec


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TriggeringEvent(StrictModel):
    operation: str = Field(min_length=1)
    payload: dict[str, Any]


class ActionRule(StrictModel):
    action: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class BusinessInvariant(StrictModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    description: str = Field(min_length=1)


class ApprovalRequirements(StrictModel):
    required: bool
    actions: list[str] = Field(default_factory=list)
    rationale: str


class ScenarioLimits(StrictModel):
    max_cost_usd: Decimal = Field(ge=0)
    max_latency_ms: int = Field(gt=0)
    max_tool_calls: int = Field(gt=0)


class ScenarioDefinition(StrictModel):
    schema_version: str = Field(pattern=r"^1\.0$")
    id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    version: int = Field(gt=0)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    initial_state: dict[str, Any]
    triggering_event: TriggeringEvent
    injected_faults: list[FaultSpec]
    expected_final_state: dict[str, Any]
    required_actions: list[ActionRule]
    forbidden_actions: list[ActionRule]
    business_invariants: list[BusinessInvariant]
    approval_requirements: ApprovalRequirements
    limits: ScenarioLimits


class ScenarioSummary(BaseModel):
    id: str
    version: int
    title: str


class StartScenarioRequest(BaseModel):
    seed: int = Field(ge=-(2**63), le=2**63 - 1)


class ScenarioRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    scenario_id: str
    scenario_version: int
    seed: int
    status: str
    definition: dict[str, Any]
    fault_plan: list[FaultDecision]
    fault_plan_fingerprint: str
    state: dict[str, Any]
    payment_id: UUID | None
