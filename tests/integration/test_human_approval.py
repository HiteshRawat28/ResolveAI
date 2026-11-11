import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from resolveai_api.approvals.service import (
    ApprovalAuthorizationError,
    ApprovalConflictError,
    ApprovalService,
)
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    ApprovalStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    UserRole,
    UserStatus,
    WorkflowRunStatus,
)
from resolveai_api.domain.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    Incident,
    IncidentEvent,
    Tenant,
    ToolExecution,
    User,
    WorkflowRun,
)
from resolveai_api.orchestration.durable import DurableWorkflowCoordinator
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.models import SimulatedOrder
from resolveai_simulator.main import create_app
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
OPERATOR_ID = UUID("10000000-0000-4000-8000-000000000001")
APPROVER_ID = UUID("10000000-0000-4000-8000-000000000011")
TOKEN = "approval-workflow-token"


async def setup_approval_workflow(admin_engine):
    incident = Incident(
        id=uuid4(),
        tenant_id=TENANT_ID,
        incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
        status=IncidentStatus.DETECTED,
        severity=IncidentSeverity.HIGH,
        title="Approval boundary",
        description="Low-confidence recovery requires human review.",
        correlation_key=f"approval-{uuid4()}",
        version=1,
    )
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add(Tenant(id=TENANT_ID, slug="approval-tenant", name="Approval tenant"))
        await session.flush()
        session.add_all(
            [
                User(
                    id=OPERATOR_ID,
                    tenant_id=TENANT_ID,
                    email="operator@approval.example",
                    display_name="Operator",
                    role=UserRole.OPERATOR,
                    status=UserStatus.ACTIVE,
                ),
                User(
                    id=APPROVER_ID,
                    tenant_id=TENANT_ID,
                    email="approver@approval.example",
                    display_name="Approver",
                    role=UserRole.APPROVER,
                    status=UserStatus.ACTIVE,
                ),
                incident,
            ]
        )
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
            internal_api_keys={"approval": {"tenant_id": TENANT_ID, "token": TOKEN}},
        )
    )
    transport = httpx.ASGITransport(app=simulator_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://simulator.test") as client:
        response = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Idempotency-Key": f"approval-scenario-{uuid4()}",
            },
            json={"seed": 7319},
        )
    assert response.status_code == 201
    scenario = response.json()
    engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    database = TenantDatabase(engine)
    simulator = SimulatorClient(
        base_url="http://simulator.test",
        tenant_tokens={TENANT_ID: SecretStr(TOKEN)},
        timeout_seconds=1,
        read_max_attempts=3,
        transport=transport,
    )
    workflow = ResolutionWorkflow(
        database,
        simulator,
        approval_confidence_threshold=0.85,
        approval_expiry_seconds=300,
    )
    coordinator = DurableWorkflowCoordinator(
        database,
        workflow,
        database_url=os.environ["DATABASE_URL"],
        lease_seconds=0.05,
    )
    operator = TenantContext(TENANT_ID, OPERATOR_ID, UserRole.OPERATOR)
    approver = TenantContext(TENANT_ID, APPROVER_ID, UserRole.APPROVER)
    run = await coordinator.create_run(
        operator,
        incident_id=incident.id,
        payment_id=UUID(scenario["payment_id"]),
        scenario_run_id=UUID(scenario["id"]),
    )
    await coordinator.execute(operator, run.id)
    return sessions, engine, database, workflow, coordinator, operator, approver, incident, run


@pytest.mark.asyncio
async def test_approval_survives_restart_and_resumes_without_early_action(admin_engine) -> None:
    (
        sessions,
        engine,
        database,
        workflow,
        coordinator,
        operator,
        approver,
        incident,
        run,
    ) = await setup_approval_workflow(admin_engine)
    async with sessions() as session:
        approval = await session.scalar(select(ApprovalRequest))
        stored_run = await session.get(WorkflowRun, run.id)
        assert approval.status is ApprovalStatus.PENDING
        assert stored_run.status is WorkflowRunStatus.PAUSED
        assert stored_run.next_nodes == ["executor"]
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 0
        assert (
            await session.scalar(
                select(func.count())
                .select_from(ToolExecution)
                .where(ToolExecution.tool_name == "create_order")
            )
            == 0
        )

    restarted = DurableWorkflowCoordinator(
        database,
        workflow,
        database_url=os.environ["DATABASE_URL"],
        lease_seconds=0.05,
    )
    approvals = ApprovalService(database, restarted)
    with pytest.raises(ApprovalAuthorizationError):
        await approvals.decide(operator, approval.id, "approve", "not authorized")
    approved, _, workflow_run_id = await approvals.decide(
        approver, approval.id, "approve", "Reviewed against authoritative evidence."
    )
    assert approved.status is ApprovalStatus.APPROVED
    assert workflow_run_id == run.id
    await restarted.execute(approver, run.id)

    async with sessions() as session:
        stored_run = await session.get(WorkflowRun, run.id)
        assert stored_run.status is WorkflowRunStatus.SUCCEEDED
        assert (await session.get(Incident, incident.id)).status is IncidentStatus.RESOLVED
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 1
        history = (
            await session.scalars(
                select(ApprovalAuditEvent).order_by(ApprovalAuditEvent.created_at)
            )
        ).all()
        assert [item.action for item in history] == ["request", "approve"]
        audit_event_id = history[-1].id
    with pytest.raises(DBAPIError):
        async with sessions() as session, session.begin():
            await session.execute(
                update(ApprovalAuditEvent)
                .where(ApprovalAuditEvent.id == audit_event_id)
                .values(comment="rewritten")
            )
    await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "expected_status"),
    [
        ("reject", ApprovalStatus.REJECTED),
        ("request-changes", ApprovalStatus.REQUEST_CHANGES),
    ],
)
async def test_negative_decisions_prevent_execution(
    admin_engine, action: str, expected_status: ApprovalStatus
) -> None:
    (
        sessions,
        engine,
        database,
        _workflow,
        coordinator,
        _operator,
        approver,
        incident,
        run,
    ) = await setup_approval_workflow(admin_engine)
    approvals = ApprovalService(database, coordinator)
    async with sessions() as session:
        approval = await session.scalar(select(ApprovalRequest))
    rejected, _, _ = await approvals.decide(approver, approval.id, action, "Risk not accepted")
    assert rejected.status is expected_status
    await coordinator.execute(approver, run.id)
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 0
        assert (await session.get(Incident, incident.id)).status is IncidentStatus.NEEDS_REVIEW
    await engine.dispose()


@pytest.mark.asyncio
async def test_expired_approval_is_persisted_and_cannot_be_approved(admin_engine) -> None:
    (
        sessions,
        engine,
        database,
        _workflow,
        coordinator,
        _operator,
        approver,
        _incident,
        _run,
    ) = await setup_approval_workflow(admin_engine)
    async with sessions() as session, session.begin():
        approval = await session.scalar(select(ApprovalRequest).with_for_update())
        approval.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    approvals = ApprovalService(database, coordinator)
    with pytest.raises(ApprovalConflictError, match="expired"):
        await approvals.decide(approver, approval.id, "approve", "too late")
    with pytest.raises(ApprovalConflictError, match="no longer pending"):
        await approvals.decide(approver, approval.id, "approve", "retry")
    async with sessions() as session:
        stored = await session.get(ApprovalRequest, approval.id)
        assert stored.status is ApprovalStatus.EXPIRED
        assert await session.scalar(select(func.count()).select_from(SimulatedOrder)) == 0
        history = (await session.scalars(select(ApprovalAuditEvent))).all()
        assert [item.action for item in history] == ["request", "expire"]
    await engine.dispose()
