import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel
from resolveai_common.logging import log_context
from resolveai_common.tracing import tracer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.db.repositories import (
    AgentRunRepository,
    IncidentEventRepository,
    IncidentRepository,
    ResolutionPlanRepository,
)
from resolveai_api.domain.enums import AgentRole, ToolExecutionStatus
from resolveai_api.domain.models import InvariantViolation, ToolExecution
from resolveai_api.policy.engine import PolicyInvariantEngine
from resolveai_api.policy.schemas import PolicyDecision, PolicyEvaluation, PolicyViolation
from resolveai_api.security.context import TenantContext

from .client import SimulatorClient, SimulatorResult
from .registry import TOOL_DEFINITIONS, ToolDefinition
from .schemas import (
    CreateOrderInput,
    FindOrderByPaymentInput,
    IncidentEventRecord,
    IncidentEventsToolOutput,
    InventoryRecord,
    InventoryToolOutput,
    NotificationRecord,
    NotificationToolOutput,
    OrderRecord,
    OrdersToolOutput,
    OrderToolOutput,
    PaymentRecord,
    PaymentToolOutput,
    QueryInventoryInput,
    QueryNotificationInput,
    QueryPaymentInput,
    RefundPaymentInput,
    ReleaseInventoryInput,
    ReserveInventoryInput,
    RetrieveIncidentEventsInput,
    SendNotificationInput,
    ToolError,
    ToolErrorCode,
    ToolOutcome,
    ToolOutput,
)

MAX_TOOL_ARGUMENT_BYTES = 32 * 1024
MAX_TOOL_ARGUMENT_DEPTH = 8
MAX_TOOL_ARGUMENT_NODES = 256
logger = logging.getLogger(__name__)
tool_tracer = tracer(__name__)


@dataclass(frozen=True, slots=True)
class ToolCallContext:
    tenant: TenantContext
    agent_role: AgentRole
    incident_id: UUID
    agent_run_id: UUID | None = None
    resolution_plan_id: UUID | None = None
    correlation_id: str | None = None


class AgentToolLayer:
    def __init__(
        self,
        session: AsyncSession,
        simulator: SimulatorClient,
        *,
        high_value_refund_threshold: Decimal = Decimal("100.00"),
    ) -> None:
        self.session = session
        self.simulator = simulator
        self.policy = PolicyInvariantEngine(
            session,
            simulator,
            high_value_refund_threshold=high_value_refund_threshold,
        )

    @staticmethod
    def tools_for_role(role: AgentRole) -> dict[str, ToolDefinition]:
        return {
            name: definition
            for name, definition in TOOL_DEFINITIONS.items()
            if role in definition.allowed_roles
        }

    async def invoke(
        self,
        tool_name: str,
        raw_input: BaseModel | dict[str, Any],
        context: ToolCallContext,
    ) -> ToolOutput:
        started = perf_counter()
        with (
            log_context(
                correlation_id=context.correlation_id,
                incident_id=str(context.incident_id),
                agent_run_id=str(context.agent_run_id) if context.agent_run_id else None,
                agent_role=context.agent_role.value,
                tool_name=tool_name,
            ),
            tool_tracer.start_as_current_span(
                f"tool.{tool_name}",
                attributes={
                    "resolveai.correlation_id": context.correlation_id or "",
                    "resolveai.incident_id": str(context.incident_id),
                    "resolveai.agent_role": context.agent_role.value,
                    "resolveai.tool.name": tool_name,
                    "resolveai.tenant_id": str(context.tenant.tenant_id),
                },
            ) as span,
        ):
            try:
                output = await self._invoke(tool_name, raw_input, context)
            except Exception:
                logger.exception("agent_tool_call_failed")
                raise
            duration_ms = round((perf_counter() - started) * 1000, 3)
            span.set_attribute("resolveai.tool.execution_id", str(output.execution_id))
            span.set_attribute("resolveai.tool.outcome", output.outcome.value)
            span.set_attribute("resolveai.tool.attempts", output.attempts)
            span.set_attribute("resolveai.duration_ms", duration_ms)
            span.set_attribute("resolveai.invariant_violation_count", len(output.violations))
            if output.error is not None:
                span.set_attribute("error.type", output.error.code.value)
            logger.info(
                "agent_tool_call_completed",
                extra={
                    "tool_execution_id": str(output.execution_id),
                    "outcome": output.outcome.value,
                    "attempts": output.attempts,
                    "retry_count": max(output.attempts - 1, 0),
                    "duration_ms": duration_ms,
                    "invariant_violation_count": len(output.violations),
                },
            )
            return output

    async def _invoke(
        self,
        tool_name: str,
        raw_input: BaseModel | dict[str, Any],
        context: ToolCallContext,
    ) -> ToolOutput:
        definition = TOOL_DEFINITIONS.get(tool_name)
        if definition is None:
            raise ValueError("unknown agent tool")
        self._validate_argument_budget(raw_input)
        tool_input = definition.input_model.model_validate(raw_input)
        payload = tool_input.model_dump(mode="json")
        fingerprint = self._fingerprint(tool_name, payload)
        idempotency_key = (
            str(payload["idempotency_key"]) if definition.mutation else f"read-{uuid4()}"
        )

        incident = await IncidentRepository(self.session, context.tenant).get(context.incident_id)
        if incident is None:
            raise LookupError("incident not found in trusted tenant context")
        if context.agent_run_id is not None:
            agent_run = await AgentRunRepository(self.session, context.tenant).get(
                context.agent_run_id
            )
            if (
                agent_run is None
                or agent_run.incident_id != context.incident_id
                or agent_run.role is not context.agent_role
            ):
                raise LookupError("agent run does not match trusted tool context")
        if context.resolution_plan_id is not None:
            plan = await ResolutionPlanRepository(self.session, context.tenant).get(
                context.resolution_plan_id
            )
            if plan is None or plan.incident_id != context.incident_id:
                raise LookupError("resolution plan does not match trusted tool context")

        if definition.mutation:
            await self._lock_idempotency_key(idempotency_key, context)
        existing = await self._existing_execution(idempotency_key, context)
        if existing is not None:
            return self._replay_or_conflict(existing, definition, fingerprint)

        execution = ToolExecution(
            tenant_id=context.tenant.tenant_id,
            incident_id=context.incident_id,
            resolution_plan_id=context.resolution_plan_id,
            agent_run_id=context.agent_run_id,
            tool_name=tool_name,
            status=ToolExecutionStatus.RUNNING,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            input_payload=payload,
            started_at=datetime.now(UTC),
        )
        self.session.add(execution)
        await self.session.flush()

        if context.agent_role not in definition.allowed_roles:
            output = self._failure(
                definition,
                execution.id,
                ToolError(
                    code=ToolErrorCode.PERMISSION_DENIED,
                    message="agent role is not permitted to invoke this tool",
                ),
                attempts=0,
            )
            await self._complete(execution, output)
            return output

        if definition.mutation:
            policy_evaluation = await self.policy.preconditions(
                tool_name=definition.name,
                tool_input=tool_input,
                tenant=context.tenant,
                incident_id=context.incident_id,
                resolution_plan_id=context.resolution_plan_id,
            )
            if policy_evaluation.decision is not PolicyDecision.ALLOW:
                await self.policy.record_evaluation(
                    context.tenant, context.incident_id, policy_evaluation
                )
                error_code = (
                    ToolErrorCode.APPROVAL_REQUIRED
                    if policy_evaluation.decision is PolicyDecision.REQUIRE_APPROVAL
                    else ToolErrorCode.POLICY_DENIED
                )
                output = self._failure(
                    definition,
                    execution.id,
                    ToolError(
                        code=error_code,
                        message="deterministic policy rejected the proposed tool request",
                    ),
                    attempts=0,
                    violations=policy_evaluation.violations,
                )
                await self._complete(execution, output)
                return output

        output = await self._dispatch(definition, tool_input, context, execution.id)
        if definition.mutation and output.outcome is ToolOutcome.SUCCEEDED:
            continuous = await self.policy.continuous(context.tenant, context.incident_id)
            output.violations = continuous.violations
        await self._complete(execution, output)
        return output

    async def verify_final(self, context: ToolCallContext) -> PolicyEvaluation:
        return await self.policy.verify_final(context.tenant, context.incident_id)

    async def execution_violation_history(
        self, context: ToolCallContext
    ) -> list[InvariantViolation]:
        return await self.policy.execution_violation_history(context.tenant, context.incident_id)

    @staticmethod
    def _validate_argument_budget(raw_input: BaseModel | dict[str, Any]) -> None:
        payload = (
            raw_input.model_dump(mode="json") if isinstance(raw_input, BaseModel) else raw_input
        )
        nodes = 0

        def visit(value: Any, depth: int) -> None:
            nonlocal nodes
            nodes += 1
            if depth > MAX_TOOL_ARGUMENT_DEPTH or nodes > MAX_TOOL_ARGUMENT_NODES:
                raise ValueError("agent tool arguments exceed safety limits")
            if isinstance(value, dict):
                for key, item in value.items():
                    visit(key, depth + 1)
                    visit(item, depth + 1)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    visit(item, depth + 1)

        visit(payload, 0)
        try:
            encoded = json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as error:
            raise ValueError("agent tool arguments are not serializable") from error
        if len(encoded) > MAX_TOOL_ARGUMENT_BYTES:
            raise ValueError("agent tool arguments exceed safety limits")

    async def _dispatch(
        self,
        definition: ToolDefinition,
        tool_input: BaseModel,
        context: ToolCallContext,
        execution_id: UUID,
    ) -> ToolOutput:
        tenant_id = context.tenant.tenant_id
        if definition.name == "retrieve_incident_events":
            request = RetrieveIncidentEventsInput.model_validate(tool_input)
            if request.incident_id != context.incident_id:
                return self._failure(
                    definition,
                    execution_id,
                    ToolError(
                        code=ToolErrorCode.PERMISSION_DENIED,
                        message="incident event reads are bound to the active incident",
                    ),
                    attempts=0,
                )
            events = await IncidentEventRepository(self.session, context.tenant).list_for_incident(
                request.incident_id
            )
            return IncidentEventsToolOutput(
                execution_id=execution_id,
                outcome=ToolOutcome.SUCCEEDED,
                attempts=1,
                events=[
                    IncidentEventRecord.model_validate(event, from_attributes=True)
                    for event in events
                ],
            )

        method, path, body, response_model, response_is_list = self._simulator_request(
            definition.name, tool_input
        )
        idempotency_key = (
            tool_input.idempotency_key if definition.mutation else None  # type: ignore[attr-defined]
        )
        result = await self.simulator.request(
            tenant_id=tenant_id,
            method=method,
            path=path,
            body=body,
            idempotency_key=idempotency_key,
            correlation_id=context.correlation_id,
            response_model=response_model,
            response_is_list=response_is_list,
        )
        if result.error is not None:
            return self._failure(definition, execution_id, result.error, result.attempts)
        return self._success(definition, execution_id, result)

    @staticmethod
    def _simulator_request(
        tool_name: str, tool_input: BaseModel
    ) -> tuple[str, str, dict[str, Any] | None, type[BaseModel], bool]:
        if tool_name == "query_payment":
            request = QueryPaymentInput.model_validate(tool_input)
            return "GET", f"/internal/payments/{request.payment_id}", None, PaymentRecord, False
        if tool_name == "find_order_by_payment":
            request = FindOrderByPaymentInput.model_validate(tool_input)
            return (
                "GET",
                f"/internal/orders/by-payment/{request.payment_id}",
                None,
                OrderRecord,
                True,
            )
        if tool_name == "query_inventory":
            request = QueryInventoryInput.model_validate(tool_input)
            return "GET", f"/internal/inventory/{request.item_id}", None, InventoryRecord, False
        if tool_name == "query_notification":
            request = QueryNotificationInput.model_validate(tool_input)
            return (
                "GET",
                f"/internal/notifications/{request.notification_id}",
                None,
                NotificationRecord,
                False,
            )
        if tool_name == "create_order":
            request = CreateOrderInput.model_validate(tool_input)
            return (
                "POST",
                "/internal/orders",
                request.model_dump(mode="json", exclude={"idempotency_key"}),
                OrderRecord,
                False,
            )
        if tool_name in {"reserve_inventory", "release_inventory"}:
            request_type = (
                ReserveInventoryInput if tool_name == "reserve_inventory" else ReleaseInventoryInput
            )
            request = request_type.model_validate(tool_input)
            action = "reserve" if tool_name == "reserve_inventory" else "release"
            return (
                "POST",
                f"/internal/inventory/{request.item_id}/{action}",
                {"order_id": str(request.order_id), "quantity": request.quantity},
                InventoryRecord,
                False,
            )
        if tool_name == "refund_payment":
            request = RefundPaymentInput.model_validate(tool_input)
            return (
                "POST",
                f"/internal/payments/{request.payment_id}/refund",
                None,
                PaymentRecord,
                False,
            )
        if tool_name == "send_notification":
            request = SendNotificationInput.model_validate(tool_input)
            return (
                "POST",
                "/internal/notifications",
                request.model_dump(mode="json", exclude={"idempotency_key"}),
                NotificationRecord,
                False,
            )
        raise ValueError("tool has no simulator operation")

    @staticmethod
    def _success(
        definition: ToolDefinition, execution_id: UUID, result: SimulatorResult
    ) -> ToolOutput:
        common = {
            "execution_id": execution_id,
            "outcome": ToolOutcome.SUCCEEDED,
            "attempts": result.attempts,
        }
        if definition.output_model is PaymentToolOutput:
            return PaymentToolOutput(**common, payment=result.payload)
        if definition.output_model is OrdersToolOutput:
            return OrdersToolOutput(**common, orders=result.payload)
        if definition.output_model is OrderToolOutput:
            return OrderToolOutput(**common, order=result.payload)
        if definition.output_model is InventoryToolOutput:
            return InventoryToolOutput(**common, inventory=result.payload)
        if definition.output_model is NotificationToolOutput:
            return NotificationToolOutput(**common, notification=result.payload)
        raise ValueError("tool output mapping is incomplete")

    @staticmethod
    def _failure(
        definition: ToolDefinition,
        execution_id: UUID,
        error: ToolError,
        attempts: int,
        violations: list[PolicyViolation] | None = None,
    ) -> ToolOutput:
        outcome = (
            ToolOutcome.OUTCOME_UNKNOWN
            if error.code is ToolErrorCode.OUTCOME_UNKNOWN
            else ToolOutcome.FAILED
        )
        return definition.output_model.model_validate(
            {
                "execution_id": execution_id,
                "outcome": outcome,
                "attempts": attempts,
                "error": error.model_dump(mode="json"),
                "violations": [violation.model_dump(mode="json") for violation in violations or []],
            }
        )

    async def _complete(self, execution: ToolExecution, output: ToolOutput) -> None:
        execution.status = {
            ToolOutcome.SUCCEEDED: ToolExecutionStatus.SUCCEEDED,
            ToolOutcome.FAILED: ToolExecutionStatus.FAILED,
            ToolOutcome.OUTCOME_UNKNOWN: ToolExecutionStatus.OUTCOME_UNKNOWN,
        }[output.outcome]
        execution.output_payload = output.model_dump(mode="json")
        execution.error_code = output.error.code.value if output.error else None
        execution.completed_at = datetime.now(UTC)
        await self.session.flush()

    async def _existing_execution(
        self, idempotency_key: str, context: ToolCallContext
    ) -> ToolExecution | None:
        return await self.session.scalar(
            select(ToolExecution).where(
                ToolExecution.tenant_id == context.tenant.tenant_id,
                ToolExecution.idempotency_key == idempotency_key,
            )
        )

    async def _lock_idempotency_key(self, idempotency_key: str, context: ToolCallContext) -> None:
        material = f"agent-tool:{context.tenant.tenant_id}:{idempotency_key}".encode()
        lock_id = int.from_bytes(hashlib.sha256(material).digest()[:8], signed=True)
        await self.session.execute(select(func.pg_advisory_xact_lock(lock_id)))

    def _replay_or_conflict(
        self,
        execution: ToolExecution,
        definition: ToolDefinition,
        fingerprint: str,
    ) -> ToolOutput:
        if execution.tool_name != definition.name or execution.request_fingerprint != fingerprint:
            return self._failure(
                definition,
                execution.id,
                ToolError(
                    code=ToolErrorCode.IDEMPOTENCY_CONFLICT,
                    message="idempotency key was already used for another request",
                ),
                attempts=0,
            )
        if execution.output_payload is None:
            return self._failure(
                definition,
                execution.id,
                ToolError(
                    code=ToolErrorCode.OUTCOME_UNKNOWN,
                    message="prior tool execution has no completed outcome",
                ),
                attempts=0,
            )
        return definition.output_model.model_validate(execution.output_payload)

    @staticmethod
    def _fingerprint(tool_name: str, payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            {"tool": tool_name, "input": payload},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()
