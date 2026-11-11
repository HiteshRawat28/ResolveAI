from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.domain.models import (
    AgentRun,
    ApprovalAuditEvent,
    ApprovalRequest,
    Customer,
    Incident,
    IncidentEvent,
    InvariantViolation,
    InventoryItem,
    Order,
    OrderItem,
    Payment,
    ResolutionPlan,
    Tenant,
    ToolExecution,
    User,
)
from resolveai_api.security.context import TenantContext


class TenantScopeError(ValueError):
    """Raised before a record can cross the trusted tenant boundary."""


class TenantRepository:
    def __init__(self, session: AsyncSession, context: TenantContext) -> None:
        self.session = session
        self.context = context

    async def get_current(self) -> Tenant | None:
        return await self.session.scalar(select(Tenant).where(Tenant.id == self.context.tenant_id))


class TenantScopedRepository[ModelT]:
    model: type[ModelT]

    def __init__(self, session: AsyncSession, context: TenantContext) -> None:
        self.session = session
        self.context = context

    def _base_query(self) -> Select[tuple[ModelT]]:
        return select(self.model).where(self.model.tenant_id == self.context.tenant_id)  # type: ignore[attr-defined]

    async def get(self, record_id: UUID, *, for_update: bool = False) -> ModelT | None:
        statement = self._base_query().where(self.model.id == record_id)  # type: ignore[attr-defined]
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement)

    async def list(self) -> Sequence[ModelT]:
        result = await self.session.scalars(self._base_query())
        return result.all()

    def add(self, record: ModelT) -> None:
        record_tenant_id = getattr(record, "tenant_id", None)
        if record_tenant_id != self.context.tenant_id:
            raise TenantScopeError("record tenant does not match trusted tenant context")
        self.session.add(record)


class UserRepository(TenantScopedRepository[User]):
    model = User


class CustomerRepository(TenantScopedRepository[Customer]):
    model = Customer


class PaymentRepository(TenantScopedRepository[Payment]):
    model = Payment


class OrderRepository(TenantScopedRepository[Order]):
    model = Order


class OrderItemRepository(TenantScopedRepository[OrderItem]):
    model = OrderItem


class InventoryItemRepository(TenantScopedRepository[InventoryItem]):
    model = InventoryItem


class IncidentRepository(TenantScopedRepository[Incident]):
    model = Incident


class IncidentEventRepository(TenantScopedRepository[IncidentEvent]):
    model = IncidentEvent

    async def list_for_incident(self, incident_id: UUID) -> Sequence[IncidentEvent]:
        result = await self.session.scalars(
            self._base_query()
            .where(IncidentEvent.incident_id == incident_id)
            .order_by(IncidentEvent.sequence)
        )
        return result.all()


class ResolutionPlanRepository(TenantScopedRepository[ResolutionPlan]):
    model = ResolutionPlan


class ApprovalRequestRepository(TenantScopedRepository[ApprovalRequest]):
    model = ApprovalRequest

    async def get_for_plan(self, plan_id: UUID) -> ApprovalRequest | None:
        return await self.session.scalar(
            self._base_query().where(ApprovalRequest.resolution_plan_id == plan_id)
        )


class ApprovalAuditEventRepository(TenantScopedRepository[ApprovalAuditEvent]):
    model = ApprovalAuditEvent


class ToolExecutionRepository(TenantScopedRepository[ToolExecution]):
    model = ToolExecution


class InvariantViolationRepository(TenantScopedRepository[InvariantViolation]):
    model = InvariantViolation


class AgentRunRepository(TenantScopedRepository[AgentRun]):
    model = AgentRun
