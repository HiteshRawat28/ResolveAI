import asyncio
import os
from datetime import date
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
from resolveai_api.retrieval.schemas import DocumentIngest, KnowledgeCategory
from resolveai_api.retrieval.service import KnowledgeRepository
from resolveai_api.security.context import TenantContext

TENANT_ALPHA_ID = UUID("00000000-0000-4000-8000-000000000001")
TENANT_BETA_ID = UUID("00000000-0000-4000-8000-000000000002")
USER_ALPHA_ID = UUID("10000000-0000-4000-8000-000000000001")
USER_BETA_ID = UUID("10000000-0000-4000-8000-000000000002")
APPROVER_ALPHA_ID = UUID("10000000-0000-4000-8000-000000000011")
APPROVER_BETA_ID = UUID("10000000-0000-4000-8000-000000000012")
ADMIN_ALPHA_ID = UUID("10000000-0000-4000-8000-000000000021")
ADMIN_BETA_ID = UUID("10000000-0000-4000-8000-000000000022")


async def seed() -> None:
    database_url = os.environ.get("MIGRATION_DATABASE_URL")
    if not database_url:
        raise RuntimeError("MIGRATION_DATABASE_URL is required for seed data")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session, session.begin():
            for tenant_id, user_id, approver_id, admin_id, slug, label in (
                (
                    TENANT_ALPHA_ID,
                    USER_ALPHA_ID,
                    APPROVER_ALPHA_ID,
                    ADMIN_ALPHA_ID,
                    "alpha-shop",
                    "Alpha Shop",
                ),
                (
                    TENANT_BETA_ID,
                    USER_BETA_ID,
                    APPROVER_BETA_ID,
                    ADMIN_BETA_ID,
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

                if await session.get(User, admin_id) is None:
                    session.add(
                        User(
                            id=admin_id,
                            tenant_id=tenant_id,
                            email=f"admin@{slug}.example",
                            display_name=f"{label} Administrator",
                            role=UserRole.ADMIN,
                            status=UserStatus.ACTIVE,
                        )
                    )

                knowledge = KnowledgeRepository(
                    session,
                    TenantContext(
                        tenant_id=tenant_id,
                        actor_id=user_id,
                        role=UserRole.OPERATOR,
                    ),
                )
                for document in _knowledge_documents(slug, label):
                    await knowledge.ingest(document)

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


def _knowledge_documents(slug: str, label: str) -> list[DocumentIngest]:
    return [
        DocumentIngest(
            source_id="policy/refund-standard",
            category=KnowledgeCategory.REFUND_POLICY,
            title="Standard refund policy",
            version=1,
            effective_from=date(2025, 1, 1),
            metadata={"policy_key": "refund_window", "scope": "global"},
            content=(
                "A full refund is allowed only after authoritative payment reconciliation. "
                "Refunds above the configured high-value threshold require human approval. "
                "A timeout after success must be queried before another refund attempt."
            ),
        ),
        DocumentIngest(
            source_id="runbook/order-recovery",
            category=KnowledgeCategory.ORDER_RECOVERY_RUNBOOK,
            title="Captured payment order recovery",
            version=1,
            effective_from=date(2025, 1, 1),
            effective_to=date(2026, 1, 1),
            metadata={"incident_type": "payment_captured_order_missing"},
            content=(
                "For a captured payment with no order, verify payment and inventory, then create "
                "one idempotent order and notify the customer."
            ),
        ),
        DocumentIngest(
            source_id="runbook/order-recovery",
            category=KnowledgeCategory.ORDER_RECOVERY_RUNBOOK,
            title="Captured payment order recovery",
            version=2,
            effective_from=date(2026, 1, 1),
            metadata={"incident_type": "payment_captured_order_missing"},
            content=(
                "Confirm the captured payment from the payment service and prove that no active "
                "order references it. Create exactly one order using a stable idempotency key, "
                "send one recovery notification, and independently verify the final state."
            ),
        ),
        DocumentIngest(
            source_id="service/orders-api",
            category=KnowledgeCategory.SERVICE_DOCUMENTATION,
            title="Order service idempotency contract",
            version=3,
            effective_from=date(2026, 2, 1),
            metadata={"service": "orders"},
            content=(
                "Order creation accepts an idempotency key. Reusing the same key and request "
                "fingerprint returns the original order; a different fingerprint is rejected."
            ),
        ),
        DocumentIngest(
            source_id="incident/history/order-missing-001",
            category=KnowledgeCategory.HISTORICAL_INCIDENT,
            title="Resolved captured-payment order gap",
            version=1,
            effective_from=date(2026, 3, 1),
            metadata={"outcome": "resolved", "incident_type": "payment_captured_order_missing"},
            content=(
                "A prior incident converged after payment reconciliation and one idempotent order "
                "creation. Verification found one capture, one active order, and no invariant "
                "breach."
            ),
        ),
        DocumentIngest(
            source_id=f"tenant/{slug}/operating-rules",
            category=KnowledgeCategory.TENANT_OPERATING_RULE,
            title=f"{label} operating rules",
            version=1,
            effective_from=date(2026, 1, 1),
            metadata={"tenant_slug": slug},
            content=(
                f"{label} requires evidence from both payment and order services before recovery. "
                "Operators must not duplicate captures, orders, refunds, or notifications."
            ),
        ),
    ]


if __name__ == "__main__":
    asyncio.run(seed())
