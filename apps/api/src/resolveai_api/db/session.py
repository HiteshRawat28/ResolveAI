from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from resolveai_api.security.context import TenantContext


def create_database_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_pre_ping=True)


class TenantDatabase:
    """Creates transactions with PostgreSQL tenant context set locally."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self, context: TenantContext) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session, session.begin():
            await session.execute(
                select(func.set_config("app.current_tenant_id", str(context.tenant_id), True))
            )
            await session.execute(
                select(func.set_config("app.current_actor_id", str(context.actor_id), True))
            )
            yield session
