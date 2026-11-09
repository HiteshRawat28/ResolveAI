from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import NotificationStatus, OrderStatus, PaymentStatus, WebhookStatus


class DomainResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CapturePaymentRequest(BaseModel):
    external_ref: str = Field(min_length=1, max_length=100)
    customer_ref: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class PaymentResponse(DomainResponse):
    id: UUID
    external_ref: str
    customer_ref: str
    amount: Decimal
    currency: str
    status: PaymentStatus
    created_at: datetime
    updated_at: datetime


class CreateOrderRequest(BaseModel):
    external_ref: str = Field(min_length=1, max_length=100)
    customer_ref: str = Field(min_length=1, max_length=100)
    payment_id: UUID | None = None
    total_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class OrderResponse(DomainResponse):
    id: UUID
    external_ref: str
    customer_ref: str
    payment_id: UUID | None
    total_amount: Decimal
    currency: str
    status: OrderStatus
    created_at: datetime
    updated_at: datetime


class InventoryQuantityRequest(BaseModel):
    order_id: UUID
    quantity: int = Field(gt=0)


class InventoryResponse(DomainResponse):
    id: UUID
    sku: str
    name: str
    available_quantity: int
    reserved_quantity: int
    created_at: datetime
    updated_at: datetime


class SendNotificationRequest(BaseModel):
    recipient_ref: str = Field(min_length=1, max_length=200)
    channel: Literal["email", "sms", "push"]
    template: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any] = Field(default_factory=dict)


class NotificationResponse(DomainResponse):
    id: UUID
    recipient_ref: str
    channel: str
    template: str
    payload: dict[str, Any]
    status: NotificationStatus
    sent_at: datetime


class DeliverWebhookRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=150)
    event_type: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=300)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("destination")
    @classmethod
    def require_synthetic_destination(cls, value: str) -> str:
        if not value.startswith("simulator://"):
            raise ValueError("destination must use simulator://")
        return value


class WebhookResponse(DomainResponse):
    id: UUID
    event_id: str
    event_type: str
    destination: str
    payload: dict[str, Any]
    status: WebhookStatus
    attempt_count: int
    last_delivered_at: datetime
    created_at: datetime
    updated_at: datetime


class PaymentInvariantFact(BaseModel):
    tenant_id: UUID
    id: UUID
    status: str
    amount: Decimal
    currency: str
    capture_count: int
    full_refund_count: int


class OrderInvariantFact(BaseModel):
    tenant_id: UUID
    id: UUID
    payment_id: UUID | None
    status: str


class InventoryInvariantFact(BaseModel):
    tenant_id: UUID
    id: UUID
    available_quantity: int
    reserved_quantity: int


class ReservationInvariantFact(BaseModel):
    tenant_id: UUID
    id: UUID
    inventory_item_id: UUID
    order_id: UUID
    quantity: int
    status: str


class InvariantSnapshotResponse(BaseModel):
    tenant_id: UUID
    payments: list[PaymentInvariantFact]
    orders: list[OrderInvariantFact]
    inventory: list[InventoryInvariantFact]
    reservations: list[ReservationInvariantFact]
