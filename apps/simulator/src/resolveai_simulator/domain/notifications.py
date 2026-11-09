from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import RecordNotFound
from .idempotency import MutationCoordinator
from .models import NotificationStatus, SimulatedNotification
from .schemas import NotificationResponse, SendNotificationRequest


class NotificationService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context
        self.mutations = MutationCoordinator(session, context)

    async def get(self, notification_id) -> NotificationResponse:
        notification = await self.session.scalar(
            select(SimulatedNotification).where(
                SimulatedNotification.tenant_id == self.context.tenant_id,
                SimulatedNotification.id == notification_id,
            )
        )
        if notification is None:
            raise RecordNotFound("notification not found")
        return NotificationResponse.model_validate(notification)

    async def send(
        self, request: SendNotificationRequest, idempotency_key: str
    ) -> NotificationResponse:
        async def mutate() -> tuple[str, NotificationResponse]:
            notification = SimulatedNotification(
                tenant_id=self.context.tenant_id,
                **request.model_dump(),
                status=NotificationStatus.SENT,
            )
            self.session.add(notification)
            await self.session.flush()
            await self.session.refresh(notification)
            return "notification", NotificationResponse.model_validate(notification)

        return await self.mutations.execute(
            operation="notification.send",
            idempotency_key=idempotency_key,
            payload=request.model_dump(mode="json"),
            response_type=NotificationResponse,
            mutate=mutate,
        )
