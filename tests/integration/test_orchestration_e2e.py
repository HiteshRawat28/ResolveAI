import os
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    AgentRunStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    InvariantViolationStatus,
    ResolutionPlanStatus,
    UserRole,
    UserStatus,
)
from resolveai_api.domain.models import (
    AgentRun,
    Incident,
    IncidentEvent,
    InvariantViolation,
    ResolutionPlan,
    Tenant,
    ToolExecution,
    User,
)
from resolveai_api.orchestration.schemas import WorkflowFinalStatus
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.models import (
    SimulatedNotification,
    SimulatedOrder,
    SimulatedPayment,
    SimulatorAuditEvent,
)
from resolveai_simulator.main import create_app
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
TOKEN = "orchestration-tenant-a-token"


@pytest.mark.asyncio
async def test_payment_captured_order_missing_reaches_verified_resolution(admin_engine) -> None:
    user = User(
        id=uuid4(),
        tenant_id=TENANT_ID,
        email="workflow-operator@example.test",
        display_name="Workflow Operator",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    incident = Incident(
        id=uuid4(),
        tenant_id=TENANT_ID,
        incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
        status=IncidentStatus.DETECTED,
        severity=IncidentSeverity.HIGH,
        title="Payment captured, order missing",
        description="Scenario trigger timed out after payment capture committed.",
        correlation_key=f"workflow-{uuid4()}",
        version=1,
    )
    admin_sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with admin_sessions() as session, session.begin():
        session.add(Tenant(id=TENANT_ID, slug="workflow-tenant", name="Workflow tenant"))
        await session.flush()
        session.add_all([user, incident])
        await session.flush()
        session.add(
            IncidentEvent(
                tenant_id=TENANT_ID,
                incident_id=incident.id,
                sequence=1,
                event_type="incident_detected",
                actor_type=ActorType.SYSTEM,
                payload={"scenario": "payment_captured_order_missing"},
            )
        )

    simulator_app = create_app(
        SimulatorSettings(
            environment="test",
            database_url=os.environ["DATABASE_URL"],
            internal_api_keys={
                "workflow-a": {"tenant_id": TENANT_ID, "token": TOKEN},
            },
        )
    )
    transport = httpx.ASGITransport(app=simulator_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://simulator.test") as client:
        launched = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Idempotency-Key": "workflow-scenario-start-7319",
            },
            json={"seed": 7319},
        )
        assert launched.status_code == 201
        scenario = launched.json()
        assert scenario["state"]["trigger"]["client_outcome"] == "timeout_after_success"

    tenant = TenantContext(tenant_id=TENANT_ID, actor_id=user.id, role=user.role)
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    simulator_client = SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_ID: SecretStr(TOKEN)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=transport,
    )
    try:
        workflow = ResolutionWorkflow(TenantDatabase(app_engine), simulator_client)
        state = await workflow.run(
            tenant,
            incident_id=incident.id,
            payment_id=UUID(scenario["payment_id"]),
            scenario_run_id=UUID(scenario["id"]),
        )
    finally:
        await app_engine.dispose()

    assert state["final_status"] is WorkflowFinalStatus.RESOLVED
    assert state["incident"].status is IncidentStatus.RESOLVED
    assert all(task.status == "completed" for task in state["investigation_tasks"])
    assert state["candidate_root_causes"][0].code == ("CAPTURE_COMMITTED_ORDER_CREATE_MISSING")
    assert state["resolution_plan"] is not None
    assert state["resolution_plan"].status == ResolutionPlanStatus.COMPLETED.value
    assert all(decision.decision.value == "allow" for decision in state["risk_decisions"])
    assert len(state["tool_executions"]) == 8
    assert all(result.passed for result in state["verification_results"])
    assert set(state["completed_nodes"]) == {
        "supervisor",
        "payment_investigator",
        "order_investigator",
        "inventory_investigator",
        "planner",
        "policy_risk_check",
        "executor",
        "verifier",
    }

    payment_id = UUID(scenario["payment_id"])
    async with admin_sessions() as session:
        payments = (
            await session.scalars(
                select(SimulatedPayment).where(SimulatedPayment.tenant_id == TENANT_ID)
            )
        ).all()
        orders = (
            await session.scalars(
                select(SimulatedOrder).where(SimulatedOrder.tenant_id == TENANT_ID)
            )
        ).all()
        notifications = (
            await session.scalars(
                select(SimulatedNotification).where(SimulatedNotification.tenant_id == TENANT_ID)
            )
        ).all()
        capture_audits = await session.scalar(
            select(func.count())
            .select_from(SimulatorAuditEvent)
            .where(
                SimulatorAuditEvent.tenant_id == TENANT_ID,
                SimulatorAuditEvent.operation == "payment.capture",
            )
        )
        order_audits = await session.scalar(
            select(func.count())
            .select_from(SimulatorAuditEvent)
            .where(
                SimulatorAuditEvent.tenant_id == TENANT_ID,
                SimulatorAuditEvent.operation == "order.create",
            )
        )
        persisted_incident = await session.get(Incident, incident.id)
        plans = (
            await session.scalars(
                select(ResolutionPlan).where(ResolutionPlan.tenant_id == TENANT_ID)
            )
        ).all()
        runs = (
            await session.scalars(select(AgentRun).where(AgentRun.tenant_id == TENANT_ID))
        ).all()
        executions = (
            await session.scalars(select(ToolExecution).where(ToolExecution.tenant_id == TENANT_ID))
        ).all()
        open_violations = await session.scalar(
            select(func.count())
            .select_from(InvariantViolation)
            .where(
                InvariantViolation.tenant_id == TENANT_ID,
                InvariantViolation.status == InvariantViolationStatus.OPEN,
            )
        )

    assert len(payments) == 1
    assert payments[0].id == payment_id
    assert payments[0].status.value == "captured"
    assert len(orders) == 1
    assert orders[0].payment_id == payment_id
    assert orders[0].status.value == "created"
    assert len(notifications) == 1
    assert notifications[0].status.value == "sent"
    assert capture_audits == order_audits == 1
    assert persisted_incident.status is IncidentStatus.RESOLVED
    assert len(plans) == 1 and plans[0].status is ResolutionPlanStatus.COMPLETED
    assert len(runs) == 7 and all(run.status is AgentRunStatus.SUCCEEDED for run in runs)
    model_runs = [
        run for run in runs if run.role.value in {"supervisor", "investigator", "planner"}
    ]
    assert len(model_runs) == 5
    assert all(run.input_summary.get("prompt_version") for run in model_runs)
    assert all((run.output_summary or {}).get("model_call") for run in model_runs)
    assert all(
        (run.output_summary or {})["model_call"]["estimated_cost_usd"] == "0" for run in model_runs
    )
    assert len(executions) == 8
    assert open_violations == 0
