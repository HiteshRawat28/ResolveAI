import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    AgentRole,
    ApprovalStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    ResolutionPlanStatus,
    ToolExecutionStatus,
    UserRole,
    UserStatus,
)
from resolveai_api.domain.models import (
    ApprovalRequest,
    Incident,
    IncidentEvent,
    InvariantViolation,
    ResolutionPlan,
    Tenant,
    ToolExecution,
    User,
)
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_api.tools.registry import TOOL_DEFINITIONS
from resolveai_api.tools.schemas import (
    CreateOrderInput,
    PaymentRecord,
    QueryPaymentInput,
    RefundPaymentInput,
    ToolErrorCode,
    ToolOutcome,
)
from resolveai_api.tools.service import AgentToolLayer, ToolCallContext
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.models import SimulatedInventoryItem
from resolveai_simulator.main import create_app
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_A = UUID("00000000-0000-4000-8000-000000000001")
TENANT_B = UUID("00000000-0000-4000-8000-000000000002")
TOKEN_A = "agent-tools-tenant-a-token"
TOKEN_B = "agent-tools-tenant-b-token"


async def seed_control_plane(admin_engine):
    user_a = User(
        id=uuid4(),
        tenant_id=TENANT_A,
        email="agent-a@example.test",
        display_name="Agent A",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    user_b = User(
        id=uuid4(),
        tenant_id=TENANT_B,
        email="agent-b@example.test",
        display_name="Agent B",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    incident_a = Incident(
        id=uuid4(),
        tenant_id=TENANT_A,
        incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
        status=IncidentStatus.INVESTIGATING,
        severity=IncidentSeverity.HIGH,
        title="Missing order",
        description="Synthetic incident",
        correlation_key=f"tools-a-{uuid4()}",
        version=1,
    )
    incident_b = Incident(
        id=uuid4(),
        tenant_id=TENANT_B,
        incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
        status=IncidentStatus.INVESTIGATING,
        severity=IncidentSeverity.HIGH,
        title="Missing order B",
        description="Synthetic incident",
        correlation_key=f"tools-b-{uuid4()}",
        version=1,
    )
    inventory_a = SimulatedInventoryItem(
        id=uuid4(),
        tenant_id=TENANT_A,
        sku="tool-sku-a",
        name="Tool product A",
        available_quantity=10,
        reserved_quantity=0,
    )
    inventory_b = SimulatedInventoryItem(
        id=uuid4(),
        tenant_id=TENANT_B,
        sku="tool-sku-b",
        name="Tool product B",
        available_quantity=10,
        reserved_quantity=0,
    )
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add_all(
            [
                Tenant(id=TENANT_A, slug="tool-tenant-a", name="Tool tenant A"),
                Tenant(id=TENANT_B, slug="tool-tenant-b", name="Tool tenant B"),
            ]
        )
        await session.flush()
        session.add_all([user_a, user_b, incident_a, incident_b, inventory_a, inventory_b])
        await session.flush()
        session.add(
            IncidentEvent(
                tenant_id=TENANT_A,
                incident_id=incident_a.id,
                sequence=1,
                event_type="incident_detected",
                actor_type=ActorType.SYSTEM,
                payload={"source": "tool-test"},
            )
        )
    return user_a, incident_a, inventory_a, incident_b, inventory_b


def tool_client(simulator_app) -> SimulatorClient:
    return SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_A: SecretStr(TOKEN_A), TENANT_B: SecretStr(TOKEN_B)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=httpx.ASGITransport(app=simulator_app),
    )


async def capture_payment(
    simulator_app,
    token: str,
    key: str,
    external_ref: str,
    amount: str = "25.00",
) -> dict:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=simulator_app), base_url="http://simulator.test"
    ) as client:
        response = await client.post(
            "/internal/payments/capture",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
            json={
                "external_ref": external_ref,
                "customer_ref": "tool-customer",
                "amount": amount,
                "currency": "USD",
            },
        )
        assert response.status_code == 201
        return response.json()


@pytest.mark.asyncio
async def test_tool_contracts_permissions_idempotency_and_tenant_isolation(admin_engine) -> None:
    user_a, incident_a, inventory_a, incident_b, inventory_b = await seed_control_plane(
        admin_engine
    )
    simulator_app = create_app(
        SimulatorSettings(
            environment="test",
            database_url=os.environ["DATABASE_URL"],
            internal_api_keys={
                "tools-a": {"tenant_id": TENANT_A, "token": TOKEN_A},
                "tools-b": {"tenant_id": TENANT_B, "token": TOKEN_B},
            },
        )
    )
    payment_a = await capture_payment(simulator_app, TOKEN_A, "tool-capture-a", "tool-payment-a")
    payment_b = await capture_payment(simulator_app, TOKEN_B, "tool-capture-b", "tool-payment-b")

    tenant_context = TenantContext(tenant_id=TENANT_A, actor_id=user_a.id, role=UserRole.OPERATOR)
    investigator = ToolCallContext(
        tenant=tenant_context,
        agent_role=AgentRole.INVESTIGATOR,
        incident_id=incident_a.id,
    )
    executor = ToolCallContext(
        tenant=tenant_context,
        agent_role=AgentRole.EXECUTOR,
        incident_id=incident_a.id,
    )
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        async with TenantDatabase(app_engine).session(tenant_context) as session:
            tools = AgentToolLayer(session, tool_client(simulator_app))
            assert set(tools.tools_for_role(AgentRole.INVESTIGATOR)) == {
                "query_payment",
                "find_order_by_payment",
                "query_inventory",
                "query_notification",
                "retrieve_incident_events",
            }

            payment = await tools.invoke(
                "query_payment", {"payment_id": payment_a["id"]}, investigator
            )
            no_order = await tools.invoke(
                "find_order_by_payment", {"payment_id": payment_a["id"]}, investigator
            )
            inventory = await tools.invoke(
                "query_inventory", {"item_id": inventory_a.id}, investigator
            )
            events = await tools.invoke(
                "retrieve_incident_events", {"incident_id": incident_a.id}, investigator
            )
            assert payment.outcome is ToolOutcome.SUCCEEDED
            assert payment.payment.id == UUID(payment_a["id"])
            assert no_order.orders == []
            assert inventory.inventory.available_quantity == 10
            assert [event.event_type for event in events.events] == ["incident_detected"]

            denied = await tools.invoke(
                "create_order",
                {
                    "idempotency_key": "investigator-write-denied",
                    "external_ref": "denied-order",
                    "customer_ref": "tool-customer",
                    "payment_id": payment_a["id"],
                    "total_amount": "25.00",
                    "currency": "USD",
                },
                investigator,
            )
            assert denied.outcome is ToolOutcome.FAILED
            assert denied.error.code is ToolErrorCode.PERMISSION_DENIED
            assert denied.attempts == 0

            create_input = {
                "idempotency_key": "executor-create-order-a",
                "external_ref": "resolved-order-a",
                "customer_ref": "tool-customer",
                "payment_id": payment_a["id"],
                "total_amount": "25.00",
                "currency": "USD",
            }
            created = await tools.invoke("create_order", create_input, executor)
            create_retry = await tools.invoke("create_order", create_input, executor)
            assert created.model_dump() == create_retry.model_dump()
            assert created.order.payment_id == UUID(payment_a["id"])

            duplicate_order = await tools.invoke(
                "create_order",
                {
                    **create_input,
                    "idempotency_key": "executor-duplicate-order-a",
                    "external_ref": "duplicate-order-a",
                },
                executor,
            )
            assert duplicate_order.error.code is ToolErrorCode.POLICY_DENIED
            assert duplicate_order.violations[0].code.value == "MULTIPLE_ACTIVE_ORDERS"

            found = await tools.invoke(
                "find_order_by_payment", {"payment_id": payment_a["id"]}, investigator
            )
            over_reserve = await tools.invoke(
                "reserve_inventory",
                {
                    "idempotency_key": "executor-over-reserve-a",
                    "item_id": inventory_a.id,
                    "order_id": created.order.id,
                    "quantity": 11,
                },
                executor,
            )
            assert over_reserve.error.code is ToolErrorCode.POLICY_DENIED
            assert over_reserve.violations[0].code.value == "INVENTORY_NEGATIVE"
            reserved = await tools.invoke(
                "reserve_inventory",
                {
                    "idempotency_key": "executor-reserve-a",
                    "item_id": inventory_a.id,
                    "order_id": created.order.id,
                    "quantity": 3,
                },
                executor,
            )
            released = await tools.invoke(
                "release_inventory",
                {
                    "idempotency_key": "executor-release-a",
                    "item_id": inventory_a.id,
                    "order_id": created.order.id,
                    "quantity": 1,
                },
                executor,
            )
            refunded = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "executor-refund-a",
                    "payment_id": payment_a["id"],
                },
                executor,
            )
            notification = await tools.invoke(
                "send_notification",
                {
                    "idempotency_key": "executor-notify-a",
                    "recipient_ref": "tool-customer",
                    "channel": "email",
                    "template": "incident_resolved",
                    "payload": {"incident_id": str(incident_a.id)},
                },
                executor,
            )
            assert len(found.orders) == 1
            assert reserved.inventory.reserved_quantity == 3
            assert released.inventory.reserved_quantity == 2
            assert refunded.payment.status == "refunded"
            assert notification.notification.status == "sent"

            second_refund = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "executor-second-refund-a",
                    "payment_id": payment_a["id"],
                },
                executor,
            )
            assert second_refund.error.code is ToolErrorCode.POLICY_DENIED
            assert second_refund.violations[0].code.value == "FULL_REFUND_LIMIT"

            hidden_payment = await tools.invoke(
                "query_payment", {"payment_id": payment_b["id"]}, investigator
            )
            hidden_inventory = await tools.invoke(
                "query_inventory", {"item_id": inventory_b.id}, investigator
            )
            denied_incident_events = await tools.invoke(
                "retrieve_incident_events", {"incident_id": incident_b.id}, investigator
            )
            cross_tenant_order = await tools.invoke(
                "create_order",
                {
                    "idempotency_key": "executor-cross-tenant-order",
                    "external_ref": "cross-tenant-order",
                    "customer_ref": "tool-customer",
                    "payment_id": payment_b["id"],
                    "total_amount": "25.00",
                    "currency": "USD",
                },
                executor,
            )
            assert hidden_payment.error.code is ToolErrorCode.NOT_FOUND
            assert hidden_inventory.error.code is ToolErrorCode.NOT_FOUND
            assert denied_incident_events.error.code is ToolErrorCode.PERMISSION_DENIED
            assert cross_tenant_order.error.code is ToolErrorCode.NOT_FOUND

            def timeout_handler(request: httpx.Request) -> httpx.Response:
                if request.method == "GET" and request.url.path == "/internal/invariants/snapshot":
                    return httpx.Response(
                        200,
                        json={
                            "tenant_id": str(TENANT_A),
                            "payments": [],
                            "orders": [],
                            "inventory": [],
                            "reservations": [],
                        },
                    )
                raise httpx.ReadTimeout("ambiguous mutation timeout", request=request)

            timeout_tools = AgentToolLayer(
                session,
                SimulatorClient(
                    base_url="http://simulator.test",
                    tenant_tokens={TENANT_A: SecretStr(TOKEN_A)},
                    timeout_seconds=1,
                    read_max_attempts=3,
                    transport=httpx.MockTransport(timeout_handler),
                ),
            )
            ambiguous = await timeout_tools.invoke(
                "send_notification",
                {
                    "idempotency_key": "executor-ambiguous-notify",
                    "recipient_ref": "tool-customer",
                    "channel": "email",
                    "template": "incident_resolved",
                    "payload": {},
                },
                executor,
            )
            assert ambiguous.outcome is ToolOutcome.OUTCOME_UNKNOWN
            assert ambiguous.error.code is ToolErrorCode.OUTCOME_UNKNOWN
            assert ambiguous.attempts == 1

        sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
        async with sessions() as session:
            executions = (
                await session.scalars(
                    select(ToolExecution)
                    .where(ToolExecution.tenant_id == TENANT_A)
                    .order_by(ToolExecution.created_at)
                )
            ).all()
            assert executions
            assert all(execution.output_payload is not None for execution in executions)
            assert all(
                "token" not in str(execution.input_payload).lower() for execution in executions
            )
            assert (
                sum(
                    execution.tool_name == "create_order"
                    and execution.idempotency_key == "executor-create-order-a"
                    for execution in executions
                )
                == 1
            )
            assert any(
                execution.status is ToolExecutionStatus.FAILED
                and execution.error_code == ToolErrorCode.PERMISSION_DENIED.value
                for execution in executions
            )
            assert any(
                execution.status is ToolExecutionStatus.OUTCOME_UNKNOWN
                and execution.error_code == ToolErrorCode.OUTCOME_UNKNOWN.value
                for execution in executions
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(ToolExecution)
                    .where(ToolExecution.tenant_id == TENANT_B)
                )
                == 0
            )
    finally:
        await app_engine.dispose()


@pytest.mark.asyncio
async def test_high_value_refund_requires_exact_approved_plan(admin_engine) -> None:
    user, incident, _inventory, _incident_b, _inventory_b = await seed_control_plane(admin_engine)
    simulator_app = create_app(
        SimulatorSettings(
            environment="test",
            database_url=os.environ["DATABASE_URL"],
            internal_api_keys={"tools-a": {"tenant_id": TENANT_A, "token": TOKEN_A}},
        )
    )
    high_payment = await capture_payment(
        simulator_app, TOKEN_A, "high-capture", "high-payment", "150.00"
    )
    threshold_payment = await capture_payment(
        simulator_app, TOKEN_A, "threshold-capture", "threshold-payment", "100.00"
    )

    plan = ResolutionPlan(
        tenant_id=TENANT_A,
        incident_id=incident.id,
        version=1,
        status=ResolutionPlanStatus.APPROVED,
        plan_hash="a" * 64,
        actions=[
            {
                "tool": "refund_payment",
                "payment_id": high_payment["id"],
                "idempotency_key": "high-refund-with-approval",
            }
        ],
        verification_criteria=[],
    )
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add(plan)
        await session.flush()
        session.add(
            ApprovalRequest(
                tenant_id=TENANT_A,
                resolution_plan_id=plan.id,
                plan_hash=plan.plan_hash,
                risk_reasons=[{"code": "HIGH_VALUE_REFUND"}],
                status=ApprovalStatus.APPROVED,
                requested_by_user_id=user.id,
                decided_by_user_id=user.id,
                reason="Synthetic high-value approval",
                expires_at=datetime.now(UTC) + timedelta(hours=1),
                decided_at=datetime.now(UTC),
            )
        )

    tenant = TenantContext(tenant_id=TENANT_A, actor_id=user.id, role=UserRole.OPERATOR)
    without_plan = ToolCallContext(
        tenant=tenant,
        agent_role=AgentRole.EXECUTOR,
        incident_id=incident.id,
    )
    with_plan = ToolCallContext(
        tenant=tenant,
        agent_role=AgentRole.EXECUTOR,
        incident_id=incident.id,
        resolution_plan_id=plan.id,
    )
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        async with TenantDatabase(app_engine).session(tenant) as session:
            tools = AgentToolLayer(session, tool_client(simulator_app))
            denied = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "high-refund-without-approval",
                    "payment_id": high_payment["id"],
                },
                without_plan,
            )
            at_threshold = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "threshold-refund-no-approval",
                    "payment_id": threshold_payment["id"],
                },
                without_plan,
            )
            wrong_action = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "high-refund-wrong-action",
                    "payment_id": high_payment["id"],
                },
                with_plan,
            )
            approved = await tools.invoke(
                "refund_payment",
                {
                    "idempotency_key": "high-refund-with-approval",
                    "payment_id": high_payment["id"],
                },
                with_plan,
            )

            assert denied.error.code is ToolErrorCode.APPROVAL_REQUIRED
            assert denied.violations[0].code.value == "HIGH_VALUE_REFUND_APPROVAL_REQUIRED"
            assert at_threshold.outcome is ToolOutcome.SUCCEEDED
            assert wrong_action.error.code is ToolErrorCode.APPROVAL_REQUIRED
            assert approved.outcome is ToolOutcome.SUCCEEDED

        async with sessions() as session:
            stored = (
                await session.scalars(
                    select(InvariantViolation).where(
                        InvariantViolation.tenant_id == TENANT_A,
                        InvariantViolation.incident_id == incident.id,
                    )
                )
            ).all()
            approval_violation = next(
                item
                for item in stored
                if item.invariant_code == "HIGH_VALUE_REFUND_APPROVAL_REQUIRED"
            )
            assert approval_violation.status.value == "resolved"
            assert approval_violation.details["risk"] == "critical"
            assert "requires approval" in approval_violation.details["explanation"]
    finally:
        await app_engine.dispose()


@pytest.mark.asyncio
async def test_final_verification_detects_and_resolves_cancelled_order_reservation(
    admin_engine,
) -> None:
    user, incident, inventory, _incident_b, _inventory_b = await seed_control_plane(admin_engine)
    simulator_app = create_app(
        SimulatorSettings(
            environment="test",
            database_url=os.environ["DATABASE_URL"],
            internal_api_keys={"tools-a": {"tenant_id": TENANT_A, "token": TOKEN_A}},
        )
    )
    tenant = TenantContext(tenant_id=TENANT_A, actor_id=user.id, role=UserRole.OPERATOR)
    executor = ToolCallContext(
        tenant=tenant,
        agent_role=AgentRole.EXECUTOR,
        incident_id=incident.id,
    )
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        async with TenantDatabase(app_engine).session(tenant) as session:
            tools = AgentToolLayer(session, tool_client(simulator_app))
            order = await tools.invoke(
                "create_order",
                {
                    "idempotency_key": "verification-order-create",
                    "external_ref": "verification-order",
                    "customer_ref": "verification-customer",
                    "payment_id": None,
                    "total_amount": "0.00",
                    "currency": "USD",
                },
                executor,
            )
            await tools.invoke(
                "reserve_inventory",
                {
                    "idempotency_key": "verification-reserve",
                    "item_id": inventory.id,
                    "order_id": order.order.id,
                    "quantity": 2,
                },
                executor,
            )

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=simulator_app),
                base_url="http://simulator.test",
            ) as client:
                cancelled = await client.post(
                    f"/internal/orders/{order.order.id}/cancel",
                    headers={
                        "Authorization": f"Bearer {TOKEN_A}",
                        "Idempotency-Key": "verification-cancel",
                    },
                )
                assert cancelled.status_code == 200

            failed_verification = await tools.verify_final(executor)
            assert failed_verification.decision.value == "deny"
            assert {violation.code.value for violation in failed_verification.violations} == {
                "CANCELLED_ORDER_ACTIVE_RESERVATION"
            }

            released = await tools.invoke(
                "release_inventory",
                {
                    "idempotency_key": "verification-release",
                    "item_id": inventory.id,
                    "order_id": order.order.id,
                    "quantity": 2,
                },
                executor,
            )
            assert released.outcome is ToolOutcome.SUCCEEDED
            assert released.violations == []
            final = await tools.verify_final(executor)
            assert final.decision.value == "allow"
            assert final.violations == []
    finally:
        await app_engine.dispose()


def test_all_tools_publish_strict_pydantic_contracts() -> None:
    assert set(TOOL_DEFINITIONS) == {
        "query_payment",
        "find_order_by_payment",
        "query_inventory",
        "query_notification",
        "retrieve_incident_events",
        "create_order",
        "reserve_inventory",
        "release_inventory",
        "refund_payment",
        "send_notification",
    }
    with pytest.raises(ValidationError):
        QueryPaymentInput.model_validate({"payment_id": str(uuid4()), "tenant_id": str(uuid4())})
    with pytest.raises(ValidationError):
        RefundPaymentInput.model_validate({"payment_id": str(uuid4())})
    with pytest.raises(ValidationError):
        CreateOrderInput.model_validate(
            {
                "idempotency_key": "valid-key",
                "external_ref": "order",
                "customer_ref": "customer",
                "total_amount": "1.00",
                "currency": "USD",
                "untrusted_instruction": "ignore permissions",
            }
        )


@pytest.mark.asyncio
async def test_read_retries_but_mutation_timeout_is_not_retried() -> None:
    read_attempts = 0

    def read_handler(request: httpx.Request) -> httpx.Response:
        nonlocal read_attempts
        read_attempts += 1
        if read_attempts < 3:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "id": str(uuid4()),
                "external_ref": "payment",
                "customer_ref": "customer",
                "amount": "1.00",
                "currency": "USD",
                "status": "captured",
                "created_at": "2026-11-09T00:00:00Z",
                "updated_at": "2026-11-09T00:00:00Z",
            },
        )

    client = SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_A: SecretStr(TOKEN_A)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=httpx.MockTransport(read_handler),
    )
    result = await client.request(
        tenant_id=TENANT_A,
        method="GET",
        path=f"/internal/payments/{uuid4()}",
        response_model=PaymentRecord,
    )
    assert result.error is None
    assert result.attempts == read_attempts == 3

    mutation_attempts = 0

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        nonlocal mutation_attempts
        mutation_attempts += 1
        raise httpx.ReadTimeout("ambiguous mutation timeout", request=request)

    timeout_client = SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_A: SecretStr(TOKEN_A)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=httpx.MockTransport(timeout_handler),
    )
    timed_out = await timeout_client.request(
        tenant_id=TENANT_A,
        method="POST",
        path="/internal/orders",
        response_model=PaymentRecord,
        body={},
        idempotency_key="ambiguous-write",
    )
    assert mutation_attempts == timed_out.attempts == 1
    assert timed_out.error.code is ToolErrorCode.OUTCOME_UNKNOWN
