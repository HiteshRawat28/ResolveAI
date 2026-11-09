from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from .context import SimulatorContext


class SimulatorDatabase:
    def __init__(self, engine: AsyncEngine) -> None:
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self, context: SimulatorContext) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session, session.begin():
            await session.execute(
                select(func.set_config("app.current_tenant_id", str(context.tenant_id), True))
            )
            await session.execute(
                select(func.set_config("app.current_actor_id", context.principal, True))
            )
            yield session
