import os
from uuid import uuid4

import pytest
from resolveai_api.db.repositories import CustomerRepository, TenantScopeError
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import UserRole, UserStatus
from resolveai_api.domain.models import Customer, Order, Tenant, User
from resolveai_api.security.context import TenantContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def create_two_tenants(admin_engine):
    tenant_a = Tenant(id=uuid4(), slug=f"tenant-a-{uuid4()}", name="Tenant A")
    tenant_b = Tenant(id=uuid4(), slug=f"tenant-b-{uuid4()}", name="Tenant B")
    user_a = User(
        id=uuid4(),
        tenant_id=tenant_a.id,
        email=f"a-{uuid4()}@example.test",
        display_name="Operator A",
        role=UserRole.OPERATOR,
        status=UserStatus.ACTIVE,
    )
    customer_a = Customer(
        id=uuid4(),
        tenant_id=tenant_a.id,
        external_ref=f"customer-a-{uuid4()}",
        email=f"customer-a-{uuid4()}@example.test",
        name="Customer A",
    )
    customer_b = Customer(
        id=uuid4(),
        tenant_id=tenant_b.id,
        external_ref=f"customer-b-{uuid4()}",
        email=f"customer-b-{uuid4()}@example.test",
        name="Customer B",
    )
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add_all([tenant_a, tenant_b])
        await session.flush()
        session.add_all([user_a, customer_a, customer_b])
    return tenant_a, tenant_b, user_a, customer_a, customer_b


@pytest.mark.asyncio
async def test_repository_and_rls_hide_other_tenant_records(admin_engine) -> None:
    tenant_a, _, user_a, customer_a, customer_b = await create_two_tenants(admin_engine)
    context = TenantContext(tenant_id=tenant_a.id, actor_id=user_a.id, role=user_a.role)
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    database = TenantDatabase(app_engine)
    try:
        async with database.session(context) as session:
            repository = CustomerRepository(session, context)

            assert await repository.get(customer_a.id) is not None
            assert await repository.get(customer_b.id) is None
            assert [customer.id for customer in await repository.list()] == [customer_a.id]

            direct_cross_tenant = await session.scalar(
                select(Customer).where(Customer.id == customer_b.id)
            )
            assert direct_cross_tenant is None

            with pytest.raises(TenantScopeError):
                repository.add(customer_b)
    finally:
        await app_engine.dispose()


@pytest.mark.asyncio
async def test_composite_foreign_key_rejects_cross_tenant_relationship(admin_engine) -> None:
    tenant_a, _, user_a, _, customer_b = await create_two_tenants(admin_engine)
    context = TenantContext(tenant_id=tenant_a.id, actor_id=user_a.id, role=user_a.role)
    app_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    database = TenantDatabase(app_engine)
    try:
        with pytest.raises(IntegrityError):
            async with database.session(context) as session:
                session.add(
                    Order(
                        tenant_id=tenant_a.id,
                        customer_id=customer_b.id,
                        external_ref=f"cross-tenant-{uuid4()}",
                        total_amount=10,
                        currency="USD",
                    )
                )
                await session.flush()
    finally:
        await app_engine.dispose()
