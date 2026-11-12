import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from resolveai_common.health import create_health_router
from resolveai_common.logging import RequestLoggingMiddleware, configure_logging
from resolveai_common.tracing import configure_tracing
from sqlalchemy.ext.asyncio import create_async_engine

from .approvals.service import ApprovalService
from .config import ApiSettings
from .db.session import TenantDatabase
from .llm.factory import build_model_provider
from .observability.service import BenchmarkDashboardService
from .operations.api import router as operations_router
from .operations.service import OperationsService
from .orchestration.durable import DurableWorkflowCoordinator
from .orchestration.service import ResolutionWorkflow
from .retrieval.application import KnowledgeApplication
from .security.context import TenantContext
from .tools.client import SimulatorClient

logger = logging.getLogger(__name__)


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    resolved_settings = settings or ApiSettings()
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
        approval_confidence_threshold=resolved_settings.plan_approval_confidence_threshold,
        approval_expiry_seconds=resolved_settings.approval_expiry_seconds,
    )
    workflow_coordinator = DurableWorkflowCoordinator(
        database,
        workflow,
        database_url=resolved_settings.database_url,
        timeout_seconds=resolved_settings.workflow_timeout_seconds,
        max_attempts=resolved_settings.workflow_max_attempts,
        lease_seconds=resolved_settings.workflow_lease_seconds,
    )
    workflow_tasks: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async def recover_workflows() -> None:
            while True:
                try:
                    principals = {
                        (principal.tenant_id, principal.actor_id)
                        for principal in resolved_settings.demo_api_tokens.values()
                    }
                    for tenant_id, actor_id in principals:
                        principal = next(
                            item
                            for item in resolved_settings.demo_api_tokens.values()
                            if item.tenant_id == tenant_id and item.actor_id == actor_id
                        )
                        context = TenantContext(
                            tenant_id=tenant_id, actor_id=actor_id, role=principal.role
                        )
                        for run_id in await workflow_coordinator.recoverable_run_ids(context):
                            await workflow_coordinator.execute(context, run_id)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("workflow_recovery_scan_failed")
                await asyncio.sleep(min(resolved_settings.workflow_lease_seconds, 5))

        try:
            recovery_task = asyncio.create_task(recover_workflows())
            workflow_tasks.add(recovery_task)
            recovery_task.add_done_callback(workflow_tasks.discard)
            yield
        finally:
            for task in list(workflow_tasks):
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
    application.state.workflow_coordinator = workflow_coordinator
    application.state.operations = OperationsService(
        database, simulator, workflow, workflow_coordinator
    )
    application.state.approvals = ApprovalService(database, workflow_coordinator)
    application.state.knowledge = KnowledgeApplication(database)
    application.state.benchmarks = BenchmarkDashboardService()
    application.state.workflow_tasks = workflow_tasks
    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "authorization",
            "content-type",
            "idempotency-key",
            "x-correlation-id",
            "x-request-id",
        ],
    )
    application.include_router(create_health_router(resolved_settings.service_name, engine))
    application.include_router(operations_router)

    @application.get("/", tags=["service"])
    async def service_info() -> dict[str, str]:
        return {"service": resolved_settings.service_name, "status": "scaffold"}

    return application


app = create_app()
