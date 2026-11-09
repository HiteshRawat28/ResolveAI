import os
from uuid import uuid4

import pytest
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    UserRole,
    UserStatus,
)
from resolveai_api.domain.models import Incident, IncidentEvent, Tenant, User
from resolveai_api.domain.services import IncidentService
from resolveai_api.security.context import TenantContext
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_incident_transition_persists_state_and_event(admin_engine) -> None:
    tenant = Tenant(id=uuid4(), slug=f"tenant-{uuid4()}", name="Tenant")
    user = User(
        id=uuid4(),
        tenant_id=tenant.id,
        email=f"operator-{uuid4()}@example.test",
        display_name="Operator",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    incident = Incident(
        id=uuid4(),
        tenant_id=tenant.id,
        incident_type=IncidentType.AMBIGUOUS_API_OUTCOME,
        status=IncidentStatus.DETECTED,
        severity=IncidentSeverity.HIGH,
        title="Ambiguous outcome",
        description="The simulator timed out after accepting a request.",
        correlation_key=f"incident-{uuid4()}",
        version=1,
    )
    admin_sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with admin_sessions() as session, session.begin():
        session.add(tenant)
        await session.flush()
        session.add_all([user, incident])

    context = TenantContext(tenant_id=tenant.id, actor_id=user.id, role=user.role)
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        async with TenantDatabase(app_engine).session(context) as session:
            event = await IncidentService(session, context).transition(
                incident.id,
                IncidentStatus.INVESTIGATING,
                expected_version=1,
                actor_type=ActorType.USER,
                actor_id=user.id,
            )
            assert event.payload == {"from": "detected", "to": "investigating"}

        async with admin_sessions() as session:
            persisted_incident = await session.get(Incident, incident.id)
            persisted_event = await session.get(IncidentEvent, event.id)
            assert persisted_incident is not None
            assert persisted_incident.status is IncidentStatus.INVESTIGATING
            assert persisted_incident.version == 2
            assert persisted_event is not None
            assert persisted_event.sequence == 1
    finally:
        await app_engine.dispose()
