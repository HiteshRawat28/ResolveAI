from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.db.repositories import (
    CustomerRepository,
    IncidentEventRepository,
    IncidentRepository,
    OrderRepository,
)
from resolveai_api.security.context import TenantContext

from .enums import ActorType, IncidentStatus, OrderStatus
from .models import Customer, IncidentEvent, Order
from .transitions import INCIDENT_TRANSITIONS, ORDER_TRANSITIONS, require_transition


class RecordNotFound(LookupError):
    pass


class ConcurrentUpdate(RuntimeError):
    pass


class CustomerService:
    def __init__(self, session: AsyncSession, context: TenantContext) -> None:
        self.repository = CustomerRepository(session, context)

    async def get(self, customer_id: UUID) -> Customer | None:
        return await self.repository.get(customer_id)


class OrderService:
    def __init__(self, session: AsyncSession, context: TenantContext) -> None:
        self.repository = OrderRepository(session, context)

    async def transition(
        self,
        order_id: UUID,
        target: OrderStatus,
        *,
        expected_version: int,
    ) -> Order:
        order = await self.repository.get(order_id, for_update=True)
        if order is None:
            raise RecordNotFound("order not found")
        if order.version != expected_version:
            raise ConcurrentUpdate("order version is stale")
        require_transition(order.status, target, ORDER_TRANSITIONS)
        order.status = target
        order.version += 1
        return order


class IncidentService:
    def __init__(self, session: AsyncSession, context: TenantContext) -> None:
        self.session = session
        self.context = context
        self.incidents = IncidentRepository(session, context)
        self.events = IncidentEventRepository(session, context)

    async def transition(
        self,
        incident_id: UUID,
        target: IncidentStatus,
        *,
        expected_version: int,
        actor_type: ActorType,
        actor_id: UUID | None,
    ) -> IncidentEvent:
        incident = await self.incidents.get(incident_id, for_update=True)
        if incident is None:
            raise RecordNotFound("incident not found")
        if incident.version != expected_version:
            raise ConcurrentUpdate("incident version is stale")

        require_transition(incident.status, target, INCIDENT_TRANSITIONS)
        previous = incident.status
        incident.status = target
        incident.version += 1

        last_sequence = await self.session.scalar(
            select(func.max(IncidentEvent.sequence)).where(
                IncidentEvent.tenant_id == self.context.tenant_id,
                IncidentEvent.incident_id == incident_id,
            )
        )
        event = IncidentEvent(
            tenant_id=self.context.tenant_id,
            incident_id=incident_id,
            sequence=(last_sequence or 0) + 1,
            event_type="status_changed",
            actor_type=actor_type,
            actor_id=actor_id,
            payload={"from": previous.value, "to": target.value},
        )
        self.events.add(event)
        await self.session.flush()
        return event
