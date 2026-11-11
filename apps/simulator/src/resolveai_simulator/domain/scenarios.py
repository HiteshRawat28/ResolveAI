from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import InvalidTransition, RecordNotFound
from .faults import FaultDecision, FaultType, build_fault_plan, fault_effect, fault_plan_fingerprint
from .idempotency import MutationCoordinator
from .models import ScenarioRun, ScenarioRunStatus
from .payments import PaymentService
from .scenario_catalog import ScenarioCatalog
from .scenario_schemas import (
    ScenarioDefinition,
    ScenarioExecutionMode,
    ScenarioRunResponse,
    StartScenarioRequest,
)
from .schemas import CapturePaymentRequest


class ScenarioService:
    def __init__(
        self,
        session: AsyncSession,
        context: SimulatorContext,
        catalog: ScenarioCatalog,
    ) -> None:
        self.session = session
        self.context = context
        self.catalog = catalog
        self.mutations = MutationCoordinator(session, context)

    async def get(self, run_id: UUID) -> ScenarioRunResponse:
        return self._response(await self._get(run_id))

    async def start(
        self,
        scenario_id: str,
        request: StartScenarioRequest,
        idempotency_key: str,
    ) -> ScenarioRunResponse:
        definition = self.catalog.load(scenario_id)
        decisions = build_fault_plan(
            definition.id, definition.version, request.seed, definition.injected_faults
        )

        async def mutate() -> tuple[str, ScenarioRunResponse]:
            run_id = uuid4()
            run = ScenarioRun(
                id=run_id,
                tenant_id=self.context.tenant_id,
                scenario_id=definition.id,
                scenario_version=definition.version,
                seed=request.seed,
                status=ScenarioRunStatus.STARTED,
                definition=definition.model_dump(mode="json"),
                fault_plan=[decision.model_dump(mode="json") for decision in decisions],
                fault_plan_fingerprint=fault_plan_fingerprint(decisions),
                state={"phase": "starting"},
            )
            self.session.add(run)
            await self.session.flush()

            if definition.execution_mode is ScenarioExecutionMode.DECLARATIVE:
                run.state = self._declarative_state(definition, decisions)
                await self.session.flush()
                await self.session.refresh(run)
                return "scenario_run", self._response(run)

            trigger_payload = dict(definition.triggering_event.payload)
            trigger_payload["external_ref"] = f"{trigger_payload['external_ref']}-{run_id.hex[:12]}"
            payment = await PaymentService(self.session, self.context).capture(
                CapturePaymentRequest.model_validate(trigger_payload),
                f"scenario-trigger-{run_id}",
                scenario_run_id=run_id,
            )
            timeout = next(
                (
                    decision
                    for decision in decisions
                    if decision.active
                    and decision.type is FaultType.TIMEOUT_AFTER_SUCCESS
                    and decision.operation == definition.triggering_event.operation
                ),
                None,
            )
            effect = fault_effect(timeout) if timeout else None
            run.payment_id = payment.id
            run.state = {
                "authoritative": {
                    "payment": {"id": str(payment.id), "status": payment.status.value},
                    "order": None,
                },
                "trigger": {
                    "operation": definition.triggering_event.operation,
                    "effect_committed": True,
                    "client_outcome": effect.client_outcome if effect else "success",
                    "timeout_ms": effect.delay_ms if effect else None,
                },
            }
            await self.session.flush()
            await self.session.refresh(run)
            return "scenario_run", self._response(run)

        return await self.mutations.execute(
            operation="scenario.start",
            idempotency_key=idempotency_key,
            payload={"scenario_id": scenario_id, **request.model_dump(mode="json")},
            response_type=ScenarioRunResponse,
            mutate=mutate,
        )

    @staticmethod
    def _declarative_state(definition: ScenarioDefinition, decisions: list[FaultDecision]) -> dict:
        matching = [
            decision
            for decision in decisions
            if decision.active and decision.operation == definition.triggering_event.operation
        ]
        effects = [fault_effect(decision) for decision in matching]
        return {
            "mode": "declarative_fixture",
            "initial_state": definition.initial_state,
            "trigger": {
                "operation": definition.triggering_event.operation,
                "effect_committed": all(effect.execute_operation for effect in effects),
                "client_outcomes": [effect.client_outcome for effect in effects] or ["success"],
                "effects": [effect.model_dump(mode="json") for effect in effects],
            },
            "evaluation_target": definition.expected_final_state,
        }

    async def reset(self, run_id: UUID, idempotency_key: str) -> ScenarioRunResponse:
        async def mutate() -> tuple[str, ScenarioRunResponse]:
            run = await self._get(run_id, for_update=True)
            if run.status is ScenarioRunStatus.RESET:
                raise InvalidTransition("scenario run is already reset")
            deleted = await PaymentService(self.session, self.context).delete_for_scenario(run.id)
            run.status = ScenarioRunStatus.RESET
            run.payment_id = None
            run.reset_at = datetime.now(UTC)
            definition = ScenarioDefinition.model_validate(run.definition)
            run.state = {
                "phase": "reset",
                "initial_state": definition.initial_state,
                "removed_resources": {"payments": deleted},
            }
            await self.session.flush()
            await self.session.refresh(run)
            return "scenario_run", self._response(run)

        return await self.mutations.execute(
            operation="scenario.reset",
            idempotency_key=idempotency_key,
            payload={"run_id": str(run_id)},
            response_type=ScenarioRunResponse,
            mutate=mutate,
        )

    async def _get(self, run_id: UUID, *, for_update: bool = False) -> ScenarioRun:
        statement = select(ScenarioRun).where(
            ScenarioRun.tenant_id == self.context.tenant_id,
            ScenarioRun.id == run_id,
        )
        if for_update:
            statement = statement.with_for_update()
        run = await self.session.scalar(statement)
        if run is None:
            raise RecordNotFound("scenario run not found")
        return run

    @staticmethod
    def _response(run: ScenarioRun) -> ScenarioRunResponse:
        return ScenarioRunResponse.model_validate(run)
