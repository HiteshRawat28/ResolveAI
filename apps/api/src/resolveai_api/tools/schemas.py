from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from resolveai_api.policy.schemas import PolicyViolation


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolOutcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    OUTCOME_UNKNOWN = "outcome_unknown"


class ToolErrorCode(StrEnum):
    PERMISSION_DENIED = "permission_denied"
    NOT_FOUND = "not_found"
    INVALID_REQUEST = "invalid_request"
    CONFLICT = "conflict"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    TRANSIENT_UPSTREAM = "transient_upstream"
    OUTCOME_UNKNOWN = "outcome_unknown"
    MALFORMED_UPSTREAM = "malformed_upstream"
    UPSTREAM_AUTHENTICATION = "upstream_authentication"
    UPSTREAM_ERROR = "upstream_error"
    CONFIGURATION_ERROR = "configuration_error"
    POLICY_DENIED = "policy_denied"
    APPROVAL_REQUIRED = "approval_required"


class ToolError(StrictModel):
    code: ToolErrorCode
    message: str
    retryable: bool = False


class ToolOutput(StrictModel):
    execution_id: UUID
    outcome: ToolOutcome
    attempts: int = Field(ge=0)
    error: ToolError | None = None
    violations: list[PolicyViolation] = Field(default_factory=list)


class QueryPaymentInput(StrictModel):
    payment_id: UUID


class FindOrderByPaymentInput(StrictModel):
    payment_id: UUID


class QueryInventoryInput(StrictModel):
    item_id: UUID


class QueryNotificationInput(StrictModel):
    notification_id: UUID


class RetrieveIncidentEventsInput(StrictModel):
    incident_id: UUID


class MutationInput(StrictModel):
    idempotency_key: str = Field(min_length=8, max_length=200)


class CreateOrderInput(MutationInput):
    external_ref: str = Field(min_length=1, max_length=100)
    customer_ref: str = Field(min_length=1, max_length=100)
    payment_id: UUID | None = None
    total_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class ReserveInventoryInput(MutationInput):
    item_id: UUID
    order_id: UUID
    quantity: int = Field(gt=0)


class ReleaseInventoryInput(MutationInput):
    item_id: UUID
    order_id: UUID
    quantity: int = Field(gt=0)


class RefundPaymentInput(MutationInput):
    payment_id: UUID


class SendNotificationInput(MutationInput):
    recipient_ref: str = Field(min_length=1, max_length=200)
    channel: Literal["email", "sms", "push"]
    template: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any] = Field(default_factory=dict)


class PaymentRecord(StrictModel):
    id: UUID
    external_ref: str
    customer_ref: str
    amount: Decimal
    currency: str
    status: str
    created_at: datetime
    updated_at: datetime


class OrderRecord(StrictModel):
    id: UUID
    external_ref: str
    customer_ref: str
    payment_id: UUID | None
    total_amount: Decimal
    currency: str
    status: str
    created_at: datetime
    updated_at: datetime


class InventoryRecord(StrictModel):
    id: UUID
    sku: str
    name: str
    available_quantity: int
    reserved_quantity: int
    created_at: datetime
    updated_at: datetime


class NotificationRecord(StrictModel):
    id: UUID
    recipient_ref: str
    channel: str
    template: str
    payload: dict[str, Any]
    status: str
    sent_at: datetime


class IncidentEventRecord(StrictModel):
    id: UUID
    sequence: int
    event_type: str
    actor_type: str
    actor_id: UUID | None
    payload: dict[str, Any]
    created_at: datetime


class PaymentToolOutput(ToolOutput):
    payment: PaymentRecord | None = None


class OrdersToolOutput(ToolOutput):
    orders: list[OrderRecord] = Field(default_factory=list)


class OrderToolOutput(ToolOutput):
    order: OrderRecord | None = None


class InventoryToolOutput(ToolOutput):
    inventory: InventoryRecord | None = None


class IncidentEventsToolOutput(ToolOutput):
    events: list[IncidentEventRecord] = Field(default_factory=list)


class NotificationToolOutput(ToolOutput):
    notification: NotificationRecord | None = None
