import asyncio
import os
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    UserRole,
    UserStatus,
    WorkflowRunStatus,
)
from resolveai_api.domain.models import Incident, IncidentEvent, Tenant, User, WorkflowRun
from resolveai_api.orchestration.durable import (
    DurableWorkflowCoordinator,
    SimulatedWorkerTermination,
)
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.models import SimulatedOrder, SimulatorAuditEvent
from resolveai_simulator.main import create_app
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
OTHER_TENANT_ID = UUID("00000000-0000-4000-8000-000000000002")
TOKEN = "durable-workflow-token"


@pytest.mark.asyncio
async def test_restart_after_mutation_resumes_without_duplicate_effect(admin_engine) -> None:
    user = User(
        id=uuid4(),
        tenant_id=TENANT_ID,
        email="durable-worker@example.test",
        display_name="Durable Worker",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    incident = Incident(
        id=uuid4(),
        tenant_id=TENANT_ID,
        incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
        status=IncidentStatus.DETECTED,
        severity=IncidentSeverity.HIGH,
        title="Durable recovery boundary",
        description="Worker terminates after mutations and before verification.",
        correlation_key=f"durable-{uuid4()}",
        version=1,
    )
    admin_sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with admin_sessions() as session, session.begin():
        session.add(Tenant(id=TENANT_ID, slug="durable-tenant", name="Durable tenant"))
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
            internal_api_keys={"durable": {"tenant_id": TENANT_ID, "token": TOKEN}},
        )
    )
    transport = httpx.ASGITransport(app=simulator_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://simulator.test") as client:
        launched = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Idempotency-Key": "durable-scenario-start-7319",
            },
            json={"seed": 7319},
        )
    assert launched.status_code == 201
    scenario = launched.json()

    context = TenantContext(tenant_id=TENANT_ID, actor_id=user.id, role=user.role)
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    database = TenantDatabase(app_engine)
    simulator = SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_ID: SecretStr(TOKEN)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=transport,
    )
    workflow = ResolutionWorkflow(database, simulator)
    first_worker = DurableWorkflowCoordinator(
        database,
        workflow,
        database_url=os.environ["DATABASE_URL"],
        lease_seconds=0.05,
    )
    run = await first_worker.create_run(
        context,
        incident_id=incident.id,
        payment_id=UUID(scenario["payment_id"]),
        scenario_run_id=UUID(scenario["id"]),
    )
    assert (await first_worker.pause(context, incident.id)).status is WorkflowRunStatus.PAUSED
    await first_worker.execute(context, run.id)
    async with admin_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 0
    assert (await first_worker.resume(context, incident.id)).status is WorkflowRunStatus.PENDING

    with pytest.raises(SimulatedWorkerTermination, match="executor"):
        await first_worker.execute(context, run.id, stop_after_node="executor")

    interrupted = await first_worker.get_by_id(context, run.id)
    assert interrupted.status is WorkflowRunStatus.RUNNING
    assert interrupted.current_node == "executor"
    assert interrupted.next_nodes == ["verifier"]

    async with admin_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 1
        assert (
            await session.scalar(
                select(func.count())
                .select_from(SimulatorAuditEvent)
                .where(SimulatorAuditEvent.operation == "order.create")
            )
            == 1
        )
        interrupted = await session.get(WorkflowRun, run.id)
        assert interrupted.status is WorkflowRunStatus.RUNNING
        assert interrupted.current_node == "executor"
        assert interrupted.next_nodes == ["verifier"]

    restarted_worker = DurableWorkflowCoordinator(
        database,
        workflow,
        database_url=os.environ["DATABASE_URL"],
        lease_seconds=0.05,
    )
    await asyncio.sleep(0.06)
    await restarted_worker.execute(context, run.id)

    async with admin_sessions() as session:
        recovered = await session.get(WorkflowRun, run.id)
        assert recovered.status is WorkflowRunStatus.SUCCEEDED
        assert recovered.current_node == "verifier"
        assert recovered.attempt_count == 2
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 1
        assert (
            await session.scalar(
                select(func.count())
                .select_from(SimulatorAuditEvent)
                .where(SimulatorAuditEvent.operation == "order.create")
            )
            == 1
        )
        assert (await session.get(Incident, incident.id)).status is IncidentStatus.RESOLVED

    checkpoints = await restarted_worker.checkpoints(context, incident.id)
    assert checkpoints
    replay = await restarted_worker.replay(context, incident.id, checkpoints[-1]["checkpoint_id"])
    assert replay["mode"] == "read_only"
    assert "state" in replay

    foreign_context = TenantContext(tenant_id=OTHER_TENANT_ID, actor_id=user.id, role=user.role)
    assert await restarted_worker.get_run(foreign_context, incident.id) is None
    with pytest.raises(LookupError, match="workflow run not found"):
        await restarted_worker.checkpoints(foreign_context, incident.id)
    await app_engine.dispose()
