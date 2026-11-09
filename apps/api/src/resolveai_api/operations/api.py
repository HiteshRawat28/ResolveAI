import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from .auth import DemoContext
from .schemas import IncidentDetail, IncidentSummary, ScenarioLaunchRequest, ScenarioLaunchResponse

router = APIRouter(prefix="/operations", tags=["operations-console"])


@router.get("/incidents", response_model=list[IncidentSummary])
async def list_incidents(request: Request, context: DemoContext) -> list[IncidentSummary]:
    return await request.app.state.operations.list_incidents(context)


@router.get("/incidents/{incident_id}", response_model=IncidentDetail)
async def incident_detail(
    incident_id: UUID, request: Request, context: DemoContext
) -> IncidentDetail:
    try:
        return await request.app.state.operations.get_detail(context, incident_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="incident not found") from error


@router.post(
    "/scenarios/payment-captured-order-missing/launch",
    response_model=ScenarioLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def launch_scenario(
    body: ScenarioLaunchRequest,
    request: Request,
    context: DemoContext,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200)],
) -> ScenarioLaunchResponse:
    try:
        launched, created = await request.app.state.operations.launch(
            context, seed=body.seed, idempotency_key=idempotency_key
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (LookupError, RuntimeError) as error:
        raise HTTPException(status_code=503, detail="scenario launch unavailable") from error
    if created:
        task = asyncio.create_task(request.app.state.operations.run_workflow(context, launched))
        request.app.state.workflow_tasks.add(task)
        task.add_done_callback(request.app.state.workflow_tasks.discard)
    return launched


@router.get("/incidents/{incident_id}/events")
async def incident_events(
    incident_id: UUID, request: Request, context: DemoContext
) -> StreamingResponse:
    return StreamingResponse(
        request.app.state.operations.stream_updates(context, incident_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
