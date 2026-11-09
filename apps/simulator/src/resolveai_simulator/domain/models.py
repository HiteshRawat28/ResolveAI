from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class SimulatorBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class PaymentStatus(StrEnum):
    CAPTURED = "captured"
    REFUNDED = "refunded"


class OrderStatus(StrEnum):
    CREATED = "created"
    CANCELLED = "cancelled"


class NotificationStatus(StrEnum):
    SENT = "sent"


class WebhookStatus(StrEnum):
    DELIVERED = "delivered"


class ScenarioRunStatus(StrEnum):
    STARTED = "started"
    RESET = "reset"


class ReservationStatus(StrEnum):
    ACTIVE = "active"
    RELEASED = "released"


def simulator_enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum_class,
        name=name,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class TenantRecordMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SimulatedPayment(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "external_ref"),
        ForeignKeyConstraint(
            ["tenant_id", "scenario_run_id"],
            ["scenario_runs.tenant_id", "scenario_runs.id"],
            ondelete="CASCADE",
        ),
        Index("ix_simulated_payments_tenant_scenario_run", "tenant_id", "scenario_run_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    external_ref: Mapped[str] = mapped_column(String(100))
    customer_ref: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[PaymentStatus] = mapped_column(
        simulator_enum(PaymentStatus, "simulated_payment_status")
    )
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scenario_run_id: Mapped[UUID | None]


class SimulatedOrder(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "external_ref"),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["simulated_payments.tenant_id", "simulated_payments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_nonnegative"),
    )

    external_ref: Mapped[str] = mapped_column(String(100))
    customer_ref: Mapped[str] = mapped_column(String(100))
    payment_id: Mapped[UUID | None]
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[OrderStatus] = mapped_column(
        simulator_enum(OrderStatus, "simulated_order_status")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SimulatedInventoryItem(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_inventory_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "sku"),
        CheckConstraint("available_quantity >= 0", name="available_nonnegative"),
        CheckConstraint("reserved_quantity >= 0", name="reserved_nonnegative"),
    )

    sku: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    available_quantity: Mapped[int] = mapped_column(Integer)
    reserved_quantity: Mapped[int] = mapped_column(Integer)


class SimulatedInventoryReservation(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_inventory_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "inventory_item_id"],
            ["simulated_inventory_items.tenant_id", "simulated_inventory_items.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["simulated_orders.tenant_id", "simulated_orders.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("quantity >= 0", name="quantity_nonnegative"),
        Index(
            "ix_simulated_reservations_tenant_order_status",
            "tenant_id",
            "order_id",
            "status",
        ),
    )

    inventory_item_id: Mapped[UUID]
    order_id: Mapped[UUID]
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[ReservationStatus] = mapped_column(
        simulator_enum(ReservationStatus, "simulated_reservation_status")
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SimulatedNotification(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_notifications"

    recipient_ref: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str] = mapped_column(String(50))
    template: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[NotificationStatus] = mapped_column(
        simulator_enum(NotificationStatus, "simulated_notification_status")
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SimulatedWebhookDelivery(SimulatorBase, TenantRecordMixin):
    __tablename__ = "simulated_webhook_deliveries"
    __table_args__ = (UniqueConstraint("tenant_id", "event_id"),)

    event_id: Mapped[str] = mapped_column(String(150))
    event_type: Mapped[str] = mapped_column(String(100))
    destination: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[WebhookStatus] = mapped_column(
        simulator_enum(WebhookStatus, "simulated_webhook_status")
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=1)
    last_delivered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SimulatorMutation(SimulatorBase):
    __tablename__ = "simulator_mutations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        Index("ix_simulator_mutations_tenant_operation", "tenant_id", "operation"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    operation: Mapped[str] = mapped_column(String(100))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[UUID]
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SimulatorAuditEvent(SimulatorBase):
    __tablename__ = "simulator_audit_events"
    __table_args__ = (Index("ix_simulator_audit_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(nullable=False)
    principal: Mapped[str] = mapped_column(String(100))
    operation: Mapped[str] = mapped_column(String(100))
    resource_type: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[UUID]
    idempotency_key: Mapped[str] = mapped_column(String(200))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(50))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ScenarioRun(SimulatorBase, TenantRecordMixin):
    __tablename__ = "scenario_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index("ix_scenario_runs_tenant_scenario", "tenant_id", "scenario_id"),
    )

    scenario_id: Mapped[str] = mapped_column(String(100))
    scenario_version: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[ScenarioRunStatus] = mapped_column(
        simulator_enum(ScenarioRunStatus, "scenario_run_status")
    )
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fault_plan: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    fault_plan_fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    payment_id: Mapped[UUID | None]
    reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
