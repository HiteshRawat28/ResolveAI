from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from resolveai_api.domain.enums import (
    AgentRole,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    UserRole,
)
from resolveai_api.llm.schemas import PlannerDecision
from resolveai_api.orchestration.schemas import Finding
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_api.tools.schemas import PaymentRecord, ToolErrorCode
from resolveai_api.tools.service import AgentToolLayer, ToolCallContext
from sqlalchemy.ext.asyncio import AsyncSession
from test_orchestration_graph import scripted_state

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
TOKEN = "chaos-test-token"


def client(handler, *, attempts: int = 3) -> SimulatorClient:
    return SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_ID: SecretStr(TOKEN)},
        timeout_seconds=1,
        read_max_attempts=attempts,
        transport=httpx.MockTransport(handler),
    )


def payment_payload(status: str = "captured") -> dict:
    now = datetime.now(UTC).isoformat()
    return {
        "id": str(uuid4()),
        "external_ref": "payment-chaos",
        "customer_ref": "customer-chaos",
        "amount": "25.00",
        "currency": "USD",
        "status": status,
        "created_at": now,
        "updated_at": now,
    }


@pytest.mark.asyncio
async def test_simulator_request_propagates_workflow_correlation_id() -> None:
    observed_correlation_id = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal observed_correlation_id
        observed_correlation_id = request.headers.get("x-correlation-id")
        return httpx.Response(200, json=payment_payload())

    correlation_id = "4f1e9b31-b6ec-46d6-b23a-7c2ec4b4aa82"
    result = await client(handler).request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
        correlation_id=correlation_id,
    )

    assert result.error is None
    assert observed_correlation_id == correlation_id


@pytest.mark.asyncio
async def test_tool_failure_recovers_with_bounded_read_retry() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503) if attempts < 3 else httpx.Response(200, json=payment_payload())

    result = await client(handler).request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )

    assert result.error is None
    assert result.payload.status == "captured"
    assert result.attempts == attempts == 3


@pytest.mark.asyncio
async def test_malformed_tool_response_fails_closed_without_retry() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, json={"status": "captured", "unexpected": True})

    result = await client(handler).request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )

    assert result.payload is None
    assert result.error is not None
    assert result.error.code is ToolErrorCode.MALFORMED_UPSTREAM
    assert result.attempts == attempts == 1


@pytest.mark.asyncio
async def test_timeout_after_successful_mutation_is_not_retried() -> None:
    committed_side_effects = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal committed_side_effects
        committed_side_effects += 1
        raise httpx.ReadTimeout("response lost after commit", request=request)

    result = await client(handler).request(
        tenant_id=TENANT_ID,
        method="POST",
        path="/internal/orders",
        response_model=PaymentRecord,
        body={"synthetic": True},
        idempotency_key="chaos-timeout-after-success",
    )

    assert committed_side_effects == result.attempts == 1
    assert result.error is not None
    assert result.error.code is ToolErrorCode.OUTCOME_UNKNOWN


@pytest.mark.asyncio
async def test_stale_read_requires_fresh_reconciliation_before_decision() -> None:
    reads = 0
    mutation_requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal reads, mutation_requests
        if request.method != "GET":
            mutation_requests += 1
        reads += 1
        status = "pending" if reads == 1 else "captured"
        return httpx.Response(200, json=payment_payload(status))

    simulator = client(handler)
    stale = await simulator.request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )
    fresh = await simulator.request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )

    assert stale.payload.status == "pending"
    assert fresh.payload.status == "captured"
    assert reads == 2
    assert mutation_requests == 0


def test_conflicting_agent_findings_cannot_override_authoritative_evidence() -> None:
    state = scripted_state()
    state["findings"] = [
        Finding(
            id="agent.order_exists",
            node="order_investigator",
            summary="An order exists.",
            evidence_ids=["order.by_payment"],
        ),
        Finding(
            id="agent.order_missing",
            node="payment_investigator",
            summary="No order exists.",
            evidence_ids=["order.by_payment"],
        ),
    ]
    decision = PlannerDecision.model_validate(
        {
            "recommended_actions": ["create_order", "send_notification"],
            "verification_criteria": ["authoritative state is repaired"],
            "root_causes": [
                {
                    "code": "ORDER_MISSING",
                    "summary": "Order creation is missing.",
                    "confidence": 0.9,
                    "evidence_ids": ["payment.state", "order.by_payment"],
                }
            ],
        }
    )

    plan = ResolutionWorkflow._compile_plan(state, decision)

    assert [action.tool for action in plan.actions] == ["create_order", "send_notification"]
    assert plan.actions[0].input.payment_id == state["incident"].payment_id


def test_repaired_execution_invariant_still_blocks_workflow_success() -> None:
    verification = ResolutionWorkflow._execution_safety_verification(1)

    assert verification.code == "NO_EXECUTION_INVARIANT_VIOLATIONS"
    assert verification.passed is False


@pytest.mark.asyncio
async def test_excessive_tool_arguments_are_rejected_before_dispatch() -> None:
    tools = AgentToolLayer(
        cast(AsyncSession, object()),
        cast(SimulatorClient, object()),
    )
    context = ToolCallContext(
        tenant=TenantContext(
            tenant_id=TENANT_ID,
            actor_id=uuid4(),
            role=UserRole.OPERATOR,
        ),
        agent_role=AgentRole.EXECUTOR,
        incident_id=uuid4(),
    )
    with pytest.raises(ValueError, match="safety limits"):
        await tools.invoke(
            "send_notification",
            {
                "idempotency_key": "chaos-large-payload",
                "recipient_ref": "customer",
                "channel": "email",
                "template": "recovered",
                "payload": {"body": "x" * (33 * 1024)},
            },
            context,
        )

    nested: object = "value"
    for _ in range(10):
        nested = {"nested": nested}
    with pytest.raises(ValueError, match="safety limits"):
        await tools.invoke(
            "send_notification",
            {
                "idempotency_key": "chaos-deep-payload",
                "recipient_ref": "customer",
                "channel": "email",
                "template": "recovered",
                "payload": nested,
            },
            context,
        )


@pytest.mark.asyncio
async def test_retry_storm_is_bounded_and_configuration_is_capped() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    result = await client(handler, attempts=5).request(
        tenant_id=TENANT_ID,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )

    assert result.error is not None
    assert result.error.code is ToolErrorCode.TRANSIENT_UPSTREAM
    assert result.attempts == attempts == 5
    with pytest.raises(ValueError, match="between 1 and 5"):
        client(handler, attempts=6)


def test_workflow_incident_fixture_remains_strict() -> None:
    # Guard the chaos fixtures themselves against silently drifting into invalid state.
    incident = scripted_state()["incident"]
    assert incident.incident_type is IncidentType.PAYMENT_CAPTURED_ORDER_MISSING
    assert incident.status is IncidentStatus.INVESTIGATING
    assert incident.severity is IncidentSeverity.HIGH
