import asyncio
import os
from uuid import NAMESPACE_URL, UUID, uuid5

from resolveai_simulator.domain.models import SimulatedInventoryItem
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from resolveai_api.domain.enums import (
    ActorType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    UserRole,
    UserStatus,
)
from resolveai_api.domain.models import (
    Customer,
    Incident,
    IncidentEvent,
    InventoryItem,
    Tenant,
    User,
)

TENANT_ALPHA_ID = UUID("00000000-0000-4000-8000-000000000001")
TENANT_BETA_ID = UUID("00000000-0000-4000-8000-000000000002")
USER_ALPHA_ID = UUID("10000000-0000-4000-8000-000000000001")
USER_BETA_ID = UUID("10000000-0000-4000-8000-000000000002")
APPROVER_ALPHA_ID = UUID("10000000-0000-4000-8000-000000000011")
APPROVER_BETA_ID = UUID("10000000-0000-4000-8000-000000000012")


async def seed() -> None:
    database_url = os.environ.get("MIGRATION_DATABASE_URL")
    if not database_url:
        raise RuntimeError("MIGRATION_DATABASE_URL is required for seed data")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session, session.begin():
            for tenant_id, user_id, approver_id, slug, label in (
                (
                    TENANT_ALPHA_ID,
                    USER_ALPHA_ID,
                    APPROVER_ALPHA_ID,
                    "alpha-shop",
                    "Alpha Shop",
                ),
                (
                    TENANT_BETA_ID,
                    USER_BETA_ID,
                    APPROVER_BETA_ID,
                    "beta-market",
                    "Beta Market",
                ),
            ):
                customer_id = uuid5(NAMESPACE_URL, f"resolveai:{slug}:customer")
                inventory_id = uuid5(NAMESPACE_URL, f"resolveai:{slug}:inventory")
                incident_id = uuid5(NAMESPACE_URL, f"resolveai:{slug}:incident")
                event_id = uuid5(NAMESPACE_URL, f"resolveai:{slug}:event")
                if await session.get(Tenant, tenant_id) is None:
                    session.add(Tenant(id=tenant_id, slug=slug, name=label))
                    await session.flush()
                    session.add_all(
                        [
                            User(
                                id=user_id,
                                tenant_id=tenant_id,
                                email=f"operator@{slug}.example",
                                display_name=f"{label} Operator",
                                role=UserRole.OPERATOR,
                                status=UserStatus.ACTIVE,
                            ),
                            Customer(
                                id=customer_id,
                                tenant_id=tenant_id,
                                external_ref=f"{slug}-customer-1",
                                email=f"customer@{slug}.example",
                                name=f"{label} Test Customer",
                            ),
                            InventoryItem(
                                id=inventory_id,
                                tenant_id=tenant_id,
                                sku=f"{slug}-sku-1",
                                name="Seed Product",
                                available_quantity=10,
                                reserved_quantity=0,
                            ),
                            Incident(
                                id=incident_id,
                                tenant_id=tenant_id,
                                incident_type=IncidentType.OTHER,
                                status=IncidentStatus.DETECTED,
                                severity=IncidentSeverity.LOW,
                                title="Seed incident",
                                description="Synthetic record for local development only.",
                                correlation_key=f"{slug}-seed-incident",
                                version=1,
                            ),
                        ]
                    )
                    await session.flush()
                    session.add(
                        IncidentEvent(
                            id=event_id,
                            tenant_id=tenant_id,
                            incident_id=incident_id,
                            sequence=1,
                            event_type="incident_detected",
                            actor_type=ActorType.SYSTEM,
                            payload={"source": "seed"},
                        )
                    )

                if await session.get(User, approver_id) is None:
                    session.add(
                        User(
                            id=approver_id,
                            tenant_id=tenant_id,
                            email=f"approver@{slug}.example",
                            display_name=f"{label} Approver",
                            role=UserRole.APPROVER,
                            status=UserStatus.ACTIVE,
                        )
                    )

                simulator_inventory_exists = await session.scalar(
                    select(SimulatedInventoryItem.id).where(
                        SimulatedInventoryItem.tenant_id == tenant_id,
                        SimulatedInventoryItem.sku == f"{slug}-sku-1",
                    )
                )
                if simulator_inventory_exists is None:
                    session.add(
                        SimulatedInventoryItem(
                            tenant_id=tenant_id,
                            sku=f"{slug}-sku-1",
                            name="Seed Product",
                            available_quantity=10,
                            reserved_quantity=0,
                        )
                    )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
