from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .enums import (
    ActorType,
    AgentRole,
    AgentRunStatus,
    ApprovalStatus,
    CustomerStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    InvariantViolationStatus,
    OrderStatus,
    PaymentStatus,
    ResolutionPlanStatus,
    TenantStatus,
    ToolExecutionStatus,
    UserRole,
    UserStatus,
    WorkflowRunStatus,
)

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(column_2_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def domain_enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum_class,
        name=name,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class IdentityMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TenantOwnedMixin:
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))


class Tenant(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[TenantStatus] = mapped_column(
        domain_enum(TenantStatus, "tenant_status"), default=TenantStatus.ACTIVE
    )


class User(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "email"),
        Index("ix_users_tenant_role", "tenant_id", "role"),
    )

    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[UserRole] = mapped_column(domain_enum(UserRole, "user_role"))
    status: Mapped[UserStatus] = mapped_column(
        domain_enum(UserStatus, "user_status"), default=UserStatus.INVITED
    )


class Customer(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "external_ref"),
        UniqueConstraint("tenant_id", "email"),
    )

    external_ref: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[CustomerStatus] = mapped_column(
        domain_enum(CustomerStatus, "customer_status"), default=CustomerStatus.ACTIVE
    )


class Payment(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "external_ref"),
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("amount >= 0", name="amount_nonnegative"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    customer_id: Mapped[UUID]
    external_ref: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[PaymentStatus] = mapped_column(
        domain_enum(PaymentStatus, "payment_status"), default=PaymentStatus.PENDING
    )
    provider_reference: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)


class Order(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "external_ref"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_nonnegative"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    customer_id: Mapped[UUID]
    payment_id: Mapped[UUID | None]
    external_ref: Mapped[str] = mapped_column(String(100))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[OrderStatus] = mapped_column(
        domain_enum(OrderStatus, "order_status"), default=OrderStatus.PENDING
    )
    version: Mapped[int] = mapped_column(Integer, default=1)


class InventoryItem(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "sku"),
        CheckConstraint("available_quantity >= 0", name="available_nonnegative"),
        CheckConstraint("reserved_quantity >= 0", name="reserved_nonnegative"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    sku: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    available_quantity: Mapped[int] = mapped_column(Integer, default=0)
    reserved_quantity: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)


class OrderItem(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "order_id", "sku"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "inventory_item_id"],
            ["inventory_items.tenant_id", "inventory_items.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_nonnegative"),
    )

    order_id: Mapped[UUID]
    inventory_item_id: Mapped[UUID]
    sku: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2))


class Incident(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "correlation_key"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_incidents_tenant_status", "tenant_id", "status"),
    )

    incident_type: Mapped[IncidentType] = mapped_column(domain_enum(IncidentType, "incident_type"))
    status: Mapped[IncidentStatus] = mapped_column(
        domain_enum(IncidentStatus, "incident_status"), default=IncidentStatus.DETECTED
    )
    severity: Mapped[IncidentSeverity] = mapped_column(
        domain_enum(IncidentSeverity, "incident_severity")
    )
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    correlation_key: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)


class IncidentEvent(Base, IdentityMixin, TenantOwnedMixin):
    __tablename__ = "incident_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "incident_id", "sequence"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("sequence > 0", name="sequence_positive"),
    )

    incident_id: Mapped[UUID]
    sequence: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(100))
    actor_type: Mapped[ActorType] = mapped_column(domain_enum(ActorType, "actor_type"))
    actor_id: Mapped[UUID | None]
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AgentRun(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
    )

    incident_id: Mapped[UUID]
    role: Mapped[AgentRole] = mapped_column(domain_enum(AgentRole, "agent_role"))
    status: Mapped[AgentRunStatus] = mapped_column(
        domain_enum(AgentRunStatus, "agent_run_status"), default=AgentRunStatus.QUEUED
    )
    input_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    output_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowRun(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_workflow_runs_tenant_id_id"),
        UniqueConstraint("tenant_id", "incident_id", name="uq_workflow_runs_tenant_id_incident_id"),
        UniqueConstraint("thread_id", name="uq_workflow_runs_thread_id"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        CheckConstraint("max_attempts > 0", name="max_attempts_positive"),
        Index("ix_workflow_runs_tenant_status", "tenant_id", "status"),
    )

    incident_id: Mapped[UUID]
    actor_id: Mapped[UUID]
    actor_role: Mapped[UserRole] = mapped_column(domain_enum(UserRole, "user_role"))
    thread_id: Mapped[str] = mapped_column(String(80))
    status: Mapped[WorkflowRunStatus] = mapped_column(
        domain_enum(WorkflowRunStatus, "workflow_run_status"),
        default=WorkflowRunStatus.PENDING,
    )
    payment_id: Mapped[UUID]
    scenario_run_id: Mapped[UUID | None]
    current_node: Mapped[str | None] = mapped_column(String(100))
    next_nodes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    checkpoint_id: Mapped[str | None] = mapped_column(String(100))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(100))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replay_count: Mapped[int] = mapped_column(Integer, default=0)


class ResolutionPlan(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "resolution_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "incident_id", "version"),
        UniqueConstraint("tenant_id", "plan_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_agent_run_id"],
            ["agent_runs.tenant_id", "agent_runs.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    incident_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[ResolutionPlanStatus] = mapped_column(
        domain_enum(ResolutionPlanStatus, "resolution_plan_status"),
        default=ResolutionPlanStatus.DRAFT,
    )
    plan_hash: Mapped[str] = mapped_column(String(64))
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    verification_criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_by_agent_run_id: Mapped[UUID | None]


class ApprovalRequest(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "approval_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "resolution_plan_id"),
        ForeignKeyConstraint(
            ["tenant_id", "resolution_plan_id"],
            ["resolution_plans.tenant_id", "resolution_plans.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
    )

    resolution_plan_id: Mapped[UUID]
    plan_hash: Mapped[str] = mapped_column(String(64))
    risk_reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    status: Mapped[ApprovalStatus] = mapped_column(
        domain_enum(ApprovalStatus, "approval_status"), default=ApprovalStatus.PENDING
    )
    requested_by_user_id: Mapped[UUID]
    decided_by_user_id: Mapped[UUID | None]
    reason: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApprovalAuditEvent(Base, IdentityMixin, TenantOwnedMixin):
    __tablename__ = "approval_audit_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_approval_audit_events_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "approval_request_id"],
            ["approval_requests.tenant_id", "approval_requests.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_approval_audit_tenant_request", "tenant_id", "approval_request_id"),
    )

    approval_request_id: Mapped[UUID]
    incident_id: Mapped[UUID]
    plan_hash: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(50))
    actor_id: Mapped[UUID | None]
    from_status: Mapped[str | None] = mapped_column(String(50))
    to_status: Mapped[str] = mapped_column(String(50))
    comment: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ToolExecution(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "tool_executions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "resolution_plan_id"],
            ["resolution_plans.tenant_id", "resolution_plans.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "agent_run_id"],
            ["agent_runs.tenant_id", "agent_runs.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_tool_executions_tenant_status", "tenant_id", "status"),
    )

    incident_id: Mapped[UUID]
    resolution_plan_id: Mapped[UUID | None]
    agent_run_id: Mapped[UUID | None]
    tool_name: Mapped[str] = mapped_column(String(150))
    status: Mapped[ToolExecutionStatus] = mapped_column(
        domain_enum(ToolExecutionStatus, "tool_execution_status"),
        default=ToolExecutionStatus.PENDING,
    )
    idempotency_key: Mapped[str] = mapped_column(String(200))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    output_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvariantViolation(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "invariant_violations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        Index("ix_invariant_violations_tenant_status", "tenant_id", "status"),
    )

    incident_id: Mapped[UUID]
    invariant_code: Mapped[str] = mapped_column(String(150))
    status: Mapped[InvariantViolationStatus] = mapped_column(
        domain_enum(InvariantViolationStatus, "invariant_violation_status"),
        default=InvariantViolationStatus.OPEN,
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeDocument(Base, IdentityMixin, TimestampMixin, TenantOwnedMixin):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "source_id", "version"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="effective_window_valid",
        ),
        Index(
            "ix_knowledge_documents_tenant_effective",
            "tenant_id",
            "category",
            "effective_from",
        ),
    )

    source_id: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source_uri: Mapped[str | None] = mapped_column(String(500))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default=text("'{}'::jsonb")
    )


class KnowledgeChunk(Base, IdentityMixin, TenantOwnedMixin):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "document_id", "chunk_index"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["knowledge_documents.tenant_id", "knowledge_documents.id"],
            ondelete="CASCADE",
        ),
        Index("ix_knowledge_chunks_search", "search_vector", postgresql_using="gin"),
        Index(
            "ix_knowledge_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    document_id: Mapped[UUID]
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(content, ''))", persisted=True),
    )
    embedding: Mapped[list[float]] = mapped_column(VECTOR(96))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AgentSourceUse(Base, IdentityMixin, TenantOwnedMixin):
    __tablename__ = "agent_source_uses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "agent_run_id", "chunk_id"),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "agent_run_id"],
            ["agent_runs.tenant_id", "agent_runs.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["knowledge_documents.tenant_id", "knowledge_documents.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "chunk_id"],
            ["knowledge_chunks.tenant_id", "knowledge_chunks.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_agent_source_uses_tenant_incident", "tenant_id", "incident_id"),
    )

    incident_id: Mapped[UUID]
    agent_run_id: Mapped[UUID]
    document_id: Mapped[UUID]
    chunk_id: Mapped[UUID]
    source_id: Mapped[str] = mapped_column(String(200))
    document_version: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    excerpt: Mapped[str] = mapped_column(Text)
    lexical_score: Mapped[Decimal] = mapped_column(Numeric(12, 8))
    semantic_score: Mapped[Decimal] = mapped_column(Numeric(12, 8))
    hybrid_score: Mapped[Decimal] = mapped_column(Numeric(12, 8))
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
