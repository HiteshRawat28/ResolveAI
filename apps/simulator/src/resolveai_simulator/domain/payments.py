from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import DomainConflict, InvalidTransition, RecordNotFound
from .idempotency import MutationCoordinator
from .models import PaymentStatus, SimulatedPayment
from .schemas import CapturePaymentRequest, PaymentResponse


class PaymentService:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context
        self.mutations = MutationCoordinator(session, context)

    async def get(self, payment_id) -> PaymentResponse:
        payment = await self._get(payment_id)
        return PaymentResponse.model_validate(payment)

    async def capture(
        self,
        request: CapturePaymentRequest,
        idempotency_key: str,
        *,
        scenario_run_id=None,
    ) -> PaymentResponse:
        async def mutate() -> tuple[str, PaymentResponse]:
            duplicate = await self.session.scalar(
                select(SimulatedPayment.id).where(
                    SimulatedPayment.tenant_id == self.context.tenant_id,
                    SimulatedPayment.external_ref == request.external_ref,
                )
            )
            if duplicate is not None:
                raise DomainConflict("payment external_ref already exists")
            payment = SimulatedPayment(
                tenant_id=self.context.tenant_id,
                **request.model_dump(),
                status=PaymentStatus.CAPTURED,
                scenario_run_id=scenario_run_id,
            )
            self.session.add(payment)
            await self.session.flush()
            await self.session.refresh(payment)
            return "payment", PaymentResponse.model_validate(payment)

        return await self.mutations.execute(
            operation="payment.capture",
            idempotency_key=idempotency_key,
            payload=request.model_dump(mode="json"),
            response_type=PaymentResponse,
            mutate=mutate,
        )

    async def refund(self, payment_id, idempotency_key: str) -> PaymentResponse:
        async def mutate() -> tuple[str, PaymentResponse]:
            payment = await self._get(payment_id, for_update=True)
            if payment.status is not PaymentStatus.CAPTURED:
                raise InvalidTransition("only captured payments can be refunded")
            payment.status = PaymentStatus.REFUNDED
            payment.refunded_at = datetime.now(UTC)
            await self.session.flush()
            await self.session.refresh(payment)
            return "payment", PaymentResponse.model_validate(payment)

        return await self.mutations.execute(
            operation="payment.refund",
            idempotency_key=idempotency_key,
            payload={"payment_id": str(payment_id)},
            response_type=PaymentResponse,
            mutate=mutate,
        )

    async def _get(self, payment_id, *, for_update: bool = False) -> SimulatedPayment:
        statement = select(SimulatedPayment).where(
            SimulatedPayment.tenant_id == self.context.tenant_id,
            SimulatedPayment.id == payment_id,
        )
        if for_update:
            statement = statement.with_for_update()
        payment = await self.session.scalar(statement)
        if payment is None:
            raise RecordNotFound("payment not found")
        return payment

    async def delete_for_scenario(self, scenario_run_id) -> int:
        result = await self.session.execute(
            delete(SimulatedPayment).where(
                SimulatedPayment.tenant_id == self.context.tenant_id,
                SimulatedPayment.scenario_run_id == scenario_run_id,
            )
        )
        return result.rowcount
