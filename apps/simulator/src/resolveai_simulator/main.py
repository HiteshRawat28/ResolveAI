from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from resolveai_common.health import create_health_router
from resolveai_common.logging import RequestLoggingMiddleware, configure_logging
from resolveai_common.tracing import configure_tracing
from sqlalchemy.ext.asyncio import create_async_engine

from .api import router as simulator_router
from .config import SimulatorSettings
from .database import SimulatorDatabase
from .domain.errors import SimulatorDomainError
from .domain.scenario_catalog import ScenarioCatalog


def create_app(settings: SimulatorSettings | None = None) -> FastAPI:
    resolved_settings = settings or SimulatorSettings()
    configure_logging(
        resolved_settings.service_name,
        resolved_settings.environment,
        resolved_settings.log_level,
    )
    configure_tracing(
        resolved_settings.service_name,
        resolved_settings.environment,
        endpoint=resolved_settings.otel_exporter_otlp_traces_endpoint,
        sample_ratio=resolved_settings.otel_trace_sample_ratio,
    )
    engine = create_async_engine(resolved_settings.database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    application = FastAPI(
        title="ResolveAI Business Simulator",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.database_engine = engine
    application.state.database = SimulatorDatabase(engine)
    application.state.scenario_catalog = ScenarioCatalog.default()
    application.add_middleware(RequestLoggingMiddleware)
    application.include_router(create_health_router(resolved_settings.service_name, engine))
    application.include_router(simulator_router)

    @application.exception_handler(SimulatorDomainError)
    async def domain_error_handler(_request: Request, exc: SimulatorDomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @application.get("/", tags=["service"])
    async def service_info() -> dict[str, str]:
        return {"service": resolved_settings.service_name, "status": "ready"}

    return application


app = create_app()
