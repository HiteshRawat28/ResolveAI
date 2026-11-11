import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection

ALLOWED_CHECKPOINT_TYPES = (
    ("asyncpg.pgproto.pgproto", "UUID"),
    ("resolveai_api.domain.enums", "IncidentSeverity"),
    ("resolveai_api.domain.enums", "IncidentStatus"),
    ("resolveai_api.domain.enums", "IncidentType"),
    ("resolveai_api.orchestration.schemas", "CandidateRootCause"),
    ("resolveai_api.orchestration.schemas", "Evidence"),
    ("resolveai_api.orchestration.schemas", "Finding"),
    ("resolveai_api.orchestration.schemas", "InvestigationTask"),
    ("resolveai_api.orchestration.schemas", "ResolutionPlanState"),
    ("resolveai_api.orchestration.schemas", "RiskDecision"),
    ("resolveai_api.orchestration.schemas", "ToolExecutionSummary"),
    ("resolveai_api.orchestration.schemas", "VerificationResult"),
    ("resolveai_api.orchestration.schemas", "WorkflowIncident"),
    ("resolveai_api.policy.schemas", "PolicyDecision"),
    ("resolveai_api.tools.schemas", "ToolOutcome"),
)


def psycopg_url(database_url: str) -> str:
    return database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def setup_checkpoint_storage() -> None:
    owner_url = psycopg_url(os.environ.get("MIGRATION_DATABASE_URL", os.environ["DATABASE_URL"]))
    async with AsyncPostgresSaver.from_conn_string(owner_url) as saver:
        await saver.setup()
    async with await AsyncConnection.connect(owner_url, autocommit=True) as connection:
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            await connection.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            await connection.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            await connection.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            await connection.execute(
                f"CREATE POLICY tenant_isolation ON {table} "
                "USING (split_part(thread_id, ':', 1) = "
                "nullif(current_setting('app.current_tenant_id', true), '')) "
                "WITH CHECK (split_part(thread_id, ':', 1) = "
                "nullif(current_setting('app.current_tenant_id', true), ''))"
            )
            await connection.execute(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO resolveai_app"
            )
        await connection.execute("GRANT SELECT ON checkpoint_migrations TO resolveai_app")


@asynccontextmanager
async def tenant_checkpointer(
    database_url: str, tenant_id: str, actor_id: str
) -> AsyncIterator[AsyncPostgresSaver]:
    serializer = JsonPlusSerializer(allowed_msgpack_modules=ALLOWED_CHECKPOINT_TYPES)
    async with AsyncPostgresSaver.from_conn_string(
        psycopg_url(database_url), serde=serializer
    ) as saver:
        await saver.conn.execute(
            "SELECT set_config('app.current_tenant_id', %s, false)", (tenant_id,)
        )
        await saver.conn.execute(
            "SELECT set_config('app.current_actor_id', %s, false)", (actor_id,)
        )
        yield saver


if __name__ == "__main__":
    import asyncio

    asyncio.run(setup_checkpoint_storage())
