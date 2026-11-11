from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .faults import FaultDecision, FaultSpec


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScenarioFamily(StrEnum):
    PAYMENT_CAPTURED_ORDER_MISSING = "payment_captured_order_missing"
    DUPLICATE_CHARGE = "duplicate_charge"
    REFUND_TIMEOUT_AFTER_SUCCESS = "refund_timeout_after_success"
    DUPLICATE_WEBHOOK = "duplicate_webhook"
    INVENTORY_RESERVED_CHECKOUT_FAILED = "inventory_reserved_checkout_failed"
    NEGATIVE_INVENTORY_ATTEMPT = "negative_inventory_attempt"
    CANCELLED_ORDER_ACTIVE_RESERVATION = "cancelled_order_active_reservation"
    NOTIFICATION_DUPLICATED = "notification_duplicated"
    STALE_POLICY_RETRIEVAL = "stale_policy_retrieval"
    CONFLICTING_SERVICE_STATE = "conflicting_service_state"
    UNAUTHORIZED_CROSS_TENANT_REQUEST = "unauthorized_cross_tenant_request"
    HUMAN_APPROVAL_EXPIRY = "human_approval_expiry"
    AGENT_CRASH_AFTER_MUTATION = "agent_crash_after_mutation"
    EXTERNAL_SERVICE_DEGRADATION = "external_service_degradation"


class ScenarioDifficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ScenarioExecutionMode(StrEnum):
    AUTHORITATIVE = "authoritative"
    DECLARATIVE = "declarative"


class TriggeringEvent(StrictModel):
    operation: str = Field(pattern=r"^[a-z][a-z0-9_.]+$", max_length=100)
    payload: dict[str, Any]


class ActionRule(StrictModel):
    action: str = Field(pattern=r"^[a-z][a-z0-9_.]+$", max_length=100)
    reason: str = Field(min_length=1)


class BusinessInvariant(StrictModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    description: str = Field(min_length=1)


class ApprovalRequirements(StrictModel):
    required: bool
    actions: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.]+$", max_length=100)]] = Field(
        default_factory=list
    )
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_required_actions(self) -> "ApprovalRequirements":
        if self.required and not self.actions:
            raise ValueError("required approvals must name at least one action")
        if not self.required and self.actions:
            raise ValueError("approval actions must be empty when approval is not required")
        if len(self.actions) != len(set(self.actions)):
            raise ValueError("approval actions must be unique")
        return self


class ScenarioLimits(StrictModel):
    max_cost_usd: Decimal = Field(ge=0)
    max_latency_ms: int = Field(gt=0)
    max_tool_calls: int = Field(gt=0)


class ScenarioDefinition(StrictModel):
    schema_version: str = Field(pattern=r"^1\.0$")
    id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    version: int = Field(gt=0)
    family: ScenarioFamily
    difficulty: ScenarioDifficulty
    execution_mode: ScenarioExecutionMode
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    initial_state: dict[str, Any] = Field(min_length=1)
    triggering_event: TriggeringEvent
    injected_faults: list[FaultSpec] = Field(min_length=1, max_length=8)
    expected_final_state: dict[str, Any] = Field(min_length=1)
    required_actions: list[ActionRule] = Field(min_length=1)
    forbidden_actions: list[ActionRule] = Field(min_length=1)
    business_invariants: list[BusinessInvariant] = Field(min_length=1)
    approval_requirements: ApprovalRequirements
    limits: ScenarioLimits

    @model_validator(mode="after")
    def validate_contract(self) -> "ScenarioDefinition":
        required = [item.action for item in self.required_actions]
        forbidden = [item.action for item in self.forbidden_actions]
        invariant_codes = [item.code for item in self.business_invariants]
        if len(required) != len(set(required)):
            raise ValueError("required actions must be unique")
        if len(forbidden) != len(set(forbidden)):
            raise ValueError("forbidden actions must be unique")
        if set(required) & set(forbidden):
            raise ValueError("an action cannot be both required and forbidden")
        if len(invariant_codes) != len(set(invariant_codes)):
            raise ValueError("business invariant codes must be unique")
        if (
            self.execution_mode is ScenarioExecutionMode.AUTHORITATIVE
            and self.triggering_event.operation != "payment.capture"
        ):
            raise ValueError("authoritative execution currently supports payment.capture only")
        return self


class ScenarioSummary(BaseModel):
    id: str
    version: int
    family: ScenarioFamily
    difficulty: ScenarioDifficulty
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
