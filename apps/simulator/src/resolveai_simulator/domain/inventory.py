from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import InvalidTransition, RecordNotFound
from .idempotency import MutationCoordinator
from .models import (
    OrderStatus,
    ReservationStatus,
    SimulatedInventoryItem,
    SimulatedInventoryReservation,
    SimulatedOrder,
)
from .schemas import InventoryQuantityRequest, InventoryResponse


class InventoryService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context
        self.mutations = MutationCoordinator(session, context)

    async def get(self, item_id) -> InventoryResponse:
        return InventoryResponse.model_validate(await self._get(item_id))

    async def reserve(
        self, item_id, request: InventoryQuantityRequest, idempotency_key: str
    ) -> InventoryResponse:
        async def mutate() -> tuple[str, InventoryResponse]:
            item = await self._get(item_id, for_update=True)
            order = await self.session.scalar(
                select(SimulatedOrder).where(
                    SimulatedOrder.tenant_id == self.context.tenant_id,
                    SimulatedOrder.id == request.order_id,
                )
            )
            if order is None:
                raise RecordNotFound("order not found")
            if order.status is not OrderStatus.CREATED:
                raise InvalidTransition("inventory cannot be reserved for a cancelled order")
            if item.available_quantity < request.quantity:
                raise InvalidTransition("insufficient available inventory")
            item.available_quantity -= request.quantity
            item.reserved_quantity += request.quantity
            reservation = await self.session.scalar(
                select(SimulatedInventoryReservation).where(
                    SimulatedInventoryReservation.tenant_id == self.context.tenant_id,
                    SimulatedInventoryReservation.inventory_item_id == item_id,
                    SimulatedInventoryReservation.order_id == request.order_id,
                    SimulatedInventoryReservation.status == ReservationStatus.ACTIVE,
                )
            )
            if reservation is None:
                self.session.add(
                    SimulatedInventoryReservation(
                        tenant_id=self.context.tenant_id,
                        inventory_item_id=item_id,
                        order_id=request.order_id,
                        quantity=request.quantity,
                        status=ReservationStatus.ACTIVE,
                    )
                )
            else:
                reservation.quantity += request.quantity
            await self.session.flush()
            await self.session.refresh(item)
            return "inventory_item", InventoryResponse.model_validate(item)

        return await self.mutations.execute(
            operation="inventory.reserve",
            idempotency_key=idempotency_key,
            payload={"item_id": str(item_id), **request.model_dump(mode="json")},
            response_type=InventoryResponse,
            mutate=mutate,
        )

    async def release(
        self, item_id, request: InventoryQuantityRequest, idempotency_key: str
    ) -> InventoryResponse:
        async def mutate() -> tuple[str, InventoryResponse]:
            item = await self._get(item_id, for_update=True)
            reservation = await self.session.scalar(
                select(SimulatedInventoryReservation)
                .where(
                    SimulatedInventoryReservation.tenant_id == self.context.tenant_id,
                    SimulatedInventoryReservation.inventory_item_id == item_id,
                    SimulatedInventoryReservation.order_id == request.order_id,
                    SimulatedInventoryReservation.status == ReservationStatus.ACTIVE,
                )
                .with_for_update()
            )
            if reservation is None or reservation.quantity < request.quantity:
                raise InvalidTransition("cannot release more than the order reservation")
            if item.reserved_quantity < request.quantity:
                raise InvalidTransition("cannot release more inventory than is reserved")
            item.reserved_quantity -= request.quantity
            item.available_quantity += request.quantity
            reservation.quantity -= request.quantity
            if reservation.quantity == 0:
                reservation.status = ReservationStatus.RELEASED
                reservation.released_at = datetime.now(UTC)
            await self.session.flush()
            await self.session.refresh(item)
            return "inventory_item", InventoryResponse.model_validate(item)

        return await self.mutations.execute(
            operation="inventory.release",
            idempotency_key=idempotency_key,
            payload={"item_id": str(item_id), **request.model_dump(mode="json")},
            response_type=InventoryResponse,
            mutate=mutate,
        )

    async def _get(self, item_id, *, for_update: bool = False) -> SimulatedInventoryItem:
        statement = select(SimulatedInventoryItem).where(
            SimulatedInventoryItem.tenant_id == self.context.tenant_id,
            SimulatedInventoryItem.id == item_id,
        )
        if for_update:
            statement = statement.with_for_update()
        item = await self.session.scalar(statement)
        if item is None:
            raise RecordNotFound("inventory item not found")
        return item
