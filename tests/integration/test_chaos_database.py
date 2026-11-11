from contextlib import suppress
from typing import cast
from uuid import uuid4

import pytest
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    InvariantViolationStatus,
    UserRole,
    UserStatus,
)
from resolveai_api.domain.models import Incident, InvariantViolation, Tenant, User
from resolveai_api.policy.engine import PolicyInvariantEngine
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker


@pytest.mark.asyncio
async def test_database_interruption_rolls_back_and_pool_recovers(admin_engine) -> None:
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    interrupted_tenant_id = uuid4()
    interrupted = sessions()
    await interrupted.begin()
    interrupted.add(
        Tenant(
            id=interrupted_tenant_id,
            slug=f"interrupted-{interrupted_tenant_id.hex[:8]}",
            name="Interrupted transaction",
        )
    )
    await interrupted.flush()
    backend_pid = await interrupted.scalar(text("select pg_backend_pid()"))

    async with sessions() as killer, killer.begin():
        terminated = await killer.scalar(
            text("select pg_terminate_backend(:pid)"), {"pid": backend_pid}
        )
    assert terminated is True

    with pytest.raises(DBAPIError):
        await interrupted.commit()
    with suppress(Exception):
        await interrupted.close()

    async with sessions() as recovered:
        assert await recovered.scalar(text("select 1")) == 1
        assert (
            await recovered.scalar(select(Tenant).where(Tenant.id == interrupted_tenant_id)) is None
        )


@pytest.mark.asyncio
async def test_execution_violation_history_is_tenant_scoped_and_survives_repair(
    admin_engine,
) -> None:
    tenant_id = uuid4()
    other_tenant_id = uuid4()
    user_id = uuid4()
    incident_id = uuid4()
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add_all(
            [
                Tenant(id=tenant_id, slug=f"chaos-{tenant_id.hex[:8]}", name="Chaos"),
                Tenant(
                    id=other_tenant_id,
                    slug=f"other-{other_tenant_id.hex[:8]}",
                    name="Other",
                ),
            ]
        )
        await session.flush()
        session.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                email="chaos-operator@example.test",
                display_name="Chaos operator",
                role=UserRole.OPERATOR,
                status=UserStatus.ACTIVE,
            )
        )
        incident = Incident(
            id=incident_id,
            tenant_id=tenant_id,
            incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
            status=IncidentStatus.VERIFYING,
            severity=IncidentSeverity.HIGH,
            title="Temporal invariant test",
            description="A repaired state must retain execution safety history.",
            correlation_key=f"chaos-history-{uuid4()}",
            version=1,
        )
        session.add(incident)
        await session.flush()
        session.add_all(
            [
                InvariantViolation(
                    tenant_id=tenant_id,
                    incident_id=incident_id,
                    invariant_code="inventory_negative",
                    status=InvariantViolationStatus.RESOLVED,
                    details={
                        "phase": "final",
                        "observed_phases": ["continuous", "final"],
                    },
                ),
                InvariantViolation(
                    tenant_id=tenant_id,
                    incident_id=incident_id,
                    invariant_code="final_only",
                    status=InvariantViolationStatus.RESOLVED,
                    details={"phase": "final", "observed_phases": ["final"]},
                ),
            ]
        )

    context = TenantContext(tenant_id=tenant_id, actor_id=user_id, role=UserRole.OPERATOR)
    database = TenantDatabase(admin_engine)
    async with database.session(context) as session:
        engine = PolicyInvariantEngine(session, cast(SimulatorClient, object()))
        history = await engine.execution_violation_history(context, incident_id)

    assert [record.invariant_code for record in history] == ["inventory_negative"]
    assert all(record.tenant_id == tenant_id for record in history)
