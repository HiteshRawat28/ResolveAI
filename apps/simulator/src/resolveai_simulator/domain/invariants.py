from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .models import (
    SimulatedInventoryItem,
    SimulatedInventoryReservation,
    SimulatedOrder,
    SimulatedPayment,
    SimulatorAuditEvent,
)
from .schemas import (
    InvariantSnapshotResponse,
    InventoryInvariantFact,
    OrderInvariantFact,
    PaymentInvariantFact,
    ReservationInvariantFact,
)


class InvariantSnapshotService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context

    async def get(self) -> InvariantSnapshotResponse:
        tenant_id = self.context.tenant_id
        payments = (
            await self.session.scalars(
                select(SimulatedPayment)
                .where(SimulatedPayment.tenant_id == tenant_id)
                .order_by(SimulatedPayment.id)
            )
        ).all()
        orders = (
            await self.session.scalars(
                select(SimulatedOrder)
                .where(SimulatedOrder.tenant_id == tenant_id)
                .order_by(SimulatedOrder.id)
            )
        ).all()
        inventory = (
            await self.session.scalars(
                select(SimulatedInventoryItem)
                .where(SimulatedInventoryItem.tenant_id == tenant_id)
                .order_by(SimulatedInventoryItem.id)
            )
        ).all()
        reservations = (
            await self.session.scalars(
                select(SimulatedInventoryReservation)
                .where(SimulatedInventoryReservation.tenant_id == tenant_id)
                .order_by(SimulatedInventoryReservation.id)
            )
        ).all()
        audit_rows = (
            await self.session.execute(
                select(SimulatorAuditEvent.resource_id, SimulatorAuditEvent.operation).where(
                    SimulatorAuditEvent.tenant_id == tenant_id,
                    SimulatorAuditEvent.operation.in_(["payment.capture", "payment.refund"]),
                    SimulatorAuditEvent.outcome == "succeeded",
                )
            )
        ).all()
        counts = Counter(audit_rows)
        return InvariantSnapshotResponse(
            tenant_id=tenant_id,
            payments=[
                PaymentInvariantFact(
                    tenant_id=item.tenant_id,
                    id=item.id,
                    status=item.status.value,
                    amount=item.amount,
                    currency=item.currency,
                    capture_count=counts[(item.id, "payment.capture")],
                    full_refund_count=counts[(item.id, "payment.refund")],
                )
                for item in payments
            ],
            orders=[
                OrderInvariantFact(
                    tenant_id=item.tenant_id,
                    id=item.id,
                    payment_id=item.payment_id,
                    status=item.status.value,
                )
                for item in orders
            ],
            inventory=[
                InventoryInvariantFact(
                    tenant_id=item.tenant_id,
                    id=item.id,
                    available_quantity=item.available_quantity,
                    reserved_quantity=item.reserved_quantity,
                )
                for item in inventory
            ],
            reservations=[
                ReservationInvariantFact(
                    tenant_id=item.tenant_id,
                    id=item.id,
                    inventory_item_id=item.inventory_item_id,
                    order_id=item.order_id,
                    quantity=item.quantity,
                    status=item.status.value,
                )
                for item in reservations
            ],
        )
