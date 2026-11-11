import asyncio
import os
from logging.config import fileConfig

from alembic import context
from resolveai_api.domain.models import Base
from resolveai_simulator.domain.models import SimulatorBase
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

database_url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError("MIGRATION_DATABASE_URL or DATABASE_URL is required")
config.set_main_option("sqlalchemy.url", database_url)

target_metadata = [Base.metadata, SimulatorBase.metadata]
EXTERNALLY_MANAGED_TABLES = {
    "checkpoint_migrations",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
}


def include_object(object_, name, type_, reflected, compare_to) -> bool:
    """Keep LangGraph-owned checkpoint tables outside Alembic autogeneration."""
    del object_, reflected, compare_to
    return not (type_ == "table" and name in EXTERNALLY_MANAGED_TABLES)


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
