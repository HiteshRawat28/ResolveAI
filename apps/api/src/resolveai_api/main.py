import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from resolveai_common.health import create_health_router
from resolveai_common.logging import RequestLoggingMiddleware, configure_logging
from sqlalchemy.ext.asyncio import create_async_engine

from .config import ApiSettings
from .db.session import TenantDatabase
from .llm.factory import build_model_provider
from .operations.api import router as operations_router
from .operations.service import OperationsService
from .orchestration.service import ResolutionWorkflow
from .tools.client import SimulatorClient


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    resolved_settings = settings or ApiSettings()
    configure_logging(
        resolved_settings.service_name,
        resolved_settings.environment,
        resolved_settings.log_level,
    )
    engine = create_async_engine(resolved_settings.database_url, pool_pre_ping=True)
    database = TenantDatabase(engine)
    simulator = SimulatorClient(
        base_url=resolved_settings.simulator_base_url,
        tenant_tokens=resolved_settings.simulator_tenant_tokens,
        timeout_seconds=resolved_settings.simulator_timeout_seconds,
        read_max_attempts=resolved_settings.simulator_read_max_attempts,
    )
    model_provider = build_model_provider(resolved_settings)
    workflow = ResolutionWorkflow(
        database,
        simulator,
        model_provider=model_provider,
        high_value_refund_threshold=resolved_settings.high_value_refund_threshold,
    )
    workflow_tasks: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            for task in workflow_tasks:
                task.cancel()
            await asyncio.gather(*workflow_tasks, return_exceptions=True)
            await engine.dispose()

    application = FastAPI(
        title="ResolveAI Control Plane",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.database_engine = engine
    application.state.database = database
    application.state.simulator_client = simulator
    application.state.model_provider = model_provider
    application.state.workflow = workflow
    application.state.operations = OperationsService(database, simulator, workflow)
    application.state.workflow_tasks = workflow_tasks
    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["authorization", "content-type", "idempotency-key", "x-request-id"],
    )
    application.include_router(create_health_router(resolved_settings.service_name, engine))
    application.include_router(operations_router)

    @application.get("/", tags=["service"])
    async def service_info() -> dict[str, str]:
        return {"service": resolved_settings.service_name, "status": "scaffold"}

    return application


app = create_app()
