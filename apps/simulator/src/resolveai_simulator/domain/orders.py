from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import DomainConflict, InvalidTransition, RecordNotFound
from .idempotency import MutationCoordinator
from .models import OrderStatus, SimulatedOrder, SimulatedPayment
from .schemas import CreateOrderRequest, OrderResponse


class OrderService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context
        self.mutations = MutationCoordinator(session, context)

    async def get(self, order_id) -> OrderResponse:
        return OrderResponse.model_validate(await self._get(order_id))

    async def find_by_payment(self, payment_id) -> list[OrderResponse]:
        orders = await self.session.scalars(
            select(SimulatedOrder)
            .where(
                SimulatedOrder.tenant_id == self.context.tenant_id,
                SimulatedOrder.payment_id == payment_id,
            )
            .order_by(SimulatedOrder.created_at, SimulatedOrder.id)
        )
        return [OrderResponse.model_validate(order) for order in orders.all()]

    async def create(self, request: CreateOrderRequest, idempotency_key: str) -> OrderResponse:
        async def mutate() -> tuple[str, OrderResponse]:
            duplicate = await self.session.scalar(
                select(SimulatedOrder.id).where(
                    SimulatedOrder.tenant_id == self.context.tenant_id,
                    SimulatedOrder.external_ref == request.external_ref,
                )
            )
            if duplicate is not None:
                raise DomainConflict("order external_ref already exists")
            if request.payment_id is not None:
                payment = await self.session.scalar(
                    select(SimulatedPayment.id).where(
                        SimulatedPayment.tenant_id == self.context.tenant_id,
                        SimulatedPayment.id == request.payment_id,
                    )
                )
                if payment is None:
                    raise RecordNotFound("payment not found")
            order = SimulatedOrder(
                tenant_id=self.context.tenant_id,
                **request.model_dump(),
                status=OrderStatus.CREATED,
            )
            self.session.add(order)
            await self.session.flush()
            await self.session.refresh(order)
            return "order", OrderResponse.model_validate(order)

        return await self.mutations.execute(
            operation="order.create",
            idempotency_key=idempotency_key,
            payload=request.model_dump(mode="json"),
            response_type=OrderResponse,
            mutate=mutate,
        )

    async def cancel(self, order_id, idempotency_key: str) -> OrderResponse:
        async def mutate() -> tuple[str, OrderResponse]:
            order = await self._get(order_id, for_update=True)
            if order.status is not OrderStatus.CREATED:
                raise InvalidTransition("only created orders can be cancelled")
            order.status = OrderStatus.CANCELLED
            order.cancelled_at = datetime.now(UTC)
            await self.session.flush()
            await self.session.refresh(order)
            return "order", OrderResponse.model_validate(order)

        return await self.mutations.execute(
            operation="order.cancel",
            idempotency_key=idempotency_key,
            payload={"order_id": str(order_id)},
            response_type=OrderResponse,
            mutate=mutate,
        )

    async def _get(self, order_id, *, for_update: bool = False) -> SimulatedOrder:
        statement = select(SimulatedOrder).where(
            SimulatedOrder.tenant_id == self.context.tenant_id,
            SimulatedOrder.id == order_id,
        )
        if for_update:
            statement = statement.with_for_update()
        order = await self.session.scalar(statement)
        if order is None:
            raise RecordNotFound("order not found")
        return order
