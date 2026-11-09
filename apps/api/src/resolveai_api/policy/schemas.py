from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ViolationCode(StrEnum):
    PAYMENT_CAPTURE_LIMIT = "PAYMENT_CAPTURE_LIMIT"
    FULL_REFUND_LIMIT = "FULL_REFUND_LIMIT"
    MULTIPLE_ACTIVE_ORDERS = "MULTIPLE_ACTIVE_ORDERS"
    INVENTORY_NEGATIVE = "INVENTORY_NEGATIVE"
    CANCELLED_ORDER_ACTIVE_RESERVATION = "CANCELLED_ORDER_ACTIVE_RESERVATION"
    TENANT_BOUNDARY = "TENANT_BOUNDARY"
    FINANCIAL_IDEMPOTENCY_REQUIRED = "FINANCIAL_IDEMPOTENCY_REQUIRED"
    HIGH_VALUE_REFUND_APPROVAL_REQUIRED = "HIGH_VALUE_REFUND_APPROVAL_REQUIRED"
    AUTHORITATIVE_STATE_UNAVAILABLE = "AUTHORITATIVE_STATE_UNAVAILABLE"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESERVATION_UNAVAILABLE = "RESERVATION_UNAVAILABLE"


class RiskClassification(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EvaluationPhase(StrEnum):
    PRECONDITION = "precondition"
    CONTINUOUS = "continuous"
    FINAL = "final"


class PolicyDecision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"


class PolicyViolation(StrictModel):
    code: ViolationCode
    explanation: str
    risk: RiskClassification
    phase: EvaluationPhase
    resource_type: str | None = None
    resource_id: UUID | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PolicyEvaluation(StrictModel):
    decision: PolicyDecision
    violations: list[PolicyViolation] = Field(default_factory=list)


class PaymentFact(StrictModel):
    tenant_id: UUID
    id: UUID
    status: str
    amount: Decimal
    currency: str
    capture_count: int = Field(ge=0)
    full_refund_count: int = Field(ge=0)


class OrderFact(StrictModel):
    tenant_id: UUID
    id: UUID
    payment_id: UUID | None
    status: str


class InventoryFact(StrictModel):
    tenant_id: UUID
    id: UUID
    available_quantity: int
    reserved_quantity: int


class ReservationFact(StrictModel):
    tenant_id: UUID
    id: UUID
    inventory_item_id: UUID
    order_id: UUID
    quantity: int = Field(ge=0)
    status: str


class AuthoritativeSnapshot(StrictModel):
    tenant_id: UUID
    payments: list[PaymentFact] = Field(default_factory=list)
    orders: list[OrderFact] = Field(default_factory=list)
    inventory: list[InventoryFact] = Field(default_factory=list)
    reservations: list[ReservationFact] = Field(default_factory=list)
