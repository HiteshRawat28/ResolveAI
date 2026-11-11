import os
from collections.abc import AsyncIterator

import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

TABLES = (
    "simulator_mutations",
    "simulator_audit_events",
    "scenario_runs",
    "simulated_orders",
    "simulated_inventory_reservations",
    "simulated_payments",
    "simulated_notifications",
    "simulated_webhook_deliveries",
    "simulated_inventory_items",
    "agent_source_uses",
    "knowledge_chunks",
    "knowledge_documents",
    "tool_executions",
    "order_items",
    "approval_audit_events",
    "approval_requests",
    "resolution_plans",
    "orders",
    "payments",
    "invariant_violations",
    "incident_events",
    "agent_runs",
    "users",
    "inventory_items",
    "incidents",
    "customers",
    "tenants",
)


@pytest_asyncio.fixture
async def admin_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(os.environ["MIGRATION_DATABASE_URL"], pool_pre_ping=True)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_domain_tables(admin_engine: AsyncEngine) -> AsyncIterator[None]:
    statement = "TRUNCATE TABLE " + ", ".join(TABLES) + " CASCADE"
    async with admin_engine.begin() as connection:
        await connection.execute(text(statement))
    yield
    async with admin_engine.begin() as connection:
        await connection.execute(text(statement))
