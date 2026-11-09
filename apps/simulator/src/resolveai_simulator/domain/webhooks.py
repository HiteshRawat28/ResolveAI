from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import RecordNotFound
from .idempotency import MutationCoordinator
from .models import SimulatedWebhookDelivery, WebhookStatus
from .schemas import DeliverWebhookRequest, WebhookResponse


class WebhookService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context
        self.mutations = MutationCoordinator(session, context)

    async def get(self, delivery_id) -> WebhookResponse:
        return WebhookResponse.model_validate(await self._get(delivery_id))

    async def deliver(
        self, request: DeliverWebhookRequest, idempotency_key: str
    ) -> WebhookResponse:
        async def mutate() -> tuple[str, WebhookResponse]:
            existing = await self.session.scalar(
                select(SimulatedWebhookDelivery).where(
                    SimulatedWebhookDelivery.tenant_id == self.context.tenant_id,
                    SimulatedWebhookDelivery.event_id == request.event_id,
                )
            )
            if existing is not None:
                return "webhook_delivery", WebhookResponse.model_validate(existing)
            delivery = SimulatedWebhookDelivery(
                tenant_id=self.context.tenant_id,
                **request.model_dump(),
                status=WebhookStatus.DELIVERED,
                attempt_count=1,
            )
            self.session.add(delivery)
            await self.session.flush()
            await self.session.refresh(delivery)
            return "webhook_delivery", WebhookResponse.model_validate(delivery)

        return await self.mutations.execute(
            operation="webhook.deliver",
            idempotency_key=idempotency_key,
            payload=request.model_dump(mode="json"),
            response_type=WebhookResponse,
            mutate=mutate,
        )

    async def replay(self, delivery_id, idempotency_key: str) -> WebhookResponse:
        async def mutate() -> tuple[str, WebhookResponse]:
            delivery = await self._get(delivery_id, for_update=True)
            delivery.attempt_count += 1
            delivery.last_delivered_at = datetime.now(UTC)
            await self.session.flush()
            await self.session.refresh(delivery)
            return "webhook_delivery", WebhookResponse.model_validate(delivery)

        return await self.mutations.execute(
            operation="webhook.replay",
            idempotency_key=idempotency_key,
            payload={"delivery_id": str(delivery_id)},
            response_type=WebhookResponse,
            mutate=mutate,
        )

    async def _get(self, delivery_id, *, for_update: bool = False) -> SimulatedWebhookDelivery:
        statement = select(SimulatedWebhookDelivery).where(
            SimulatedWebhookDelivery.tenant_id == self.context.tenant_id,
            SimulatedWebhookDelivery.id == delivery_id,
        )
        if for_update:
            statement = statement.with_for_update()
        delivery = await self.session.scalar(statement)
        if delivery is None:
            raise RecordNotFound("webhook delivery not found")
        return delivery
