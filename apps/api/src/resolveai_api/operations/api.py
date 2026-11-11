import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from resolveai_api.retrieval.schemas import (
    DocumentIngest,
    IngestedDocument,
    RetrievalQuery,
    RetrievalResponse,
)

from .auth import DemoContext
from .schemas import (
    ApprovalDecisionRequest,
    ApprovalView,
    CheckpointReplayRequest,
    IncidentDetail,
    IncidentSummary,
    ScenarioLaunchRequest,
    ScenarioLaunchResponse,
    WorkflowRecoveryView,
)

router = APIRouter(prefix="/operations", tags=["operations-console"])


@router.post(
    "/knowledge/documents",
    response_model=IngestedDocument,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_knowledge(
    body: DocumentIngest, request: Request, context: DemoContext
) -> IngestedDocument:
    try:
        return await request.app.state.knowledge.ingest(context, body)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/knowledge/search", response_model=RetrievalResponse)
async def search_knowledge(
    body: RetrievalQuery, request: Request, context: DemoContext
) -> RetrievalResponse:
    return await request.app.state.knowledge.retrieve(context, body)


@router.get("/approvals", response_model=list[ApprovalView])
async def approval_inbox(request: Request, context: DemoContext) -> list[ApprovalView]:
    return await request.app.state.operations.list_approvals(context)


@router.post("/approvals/{approval_id}/{action}", response_model=ApprovalView)
async def decide_approval(
    approval_id: UUID,
    action: str,
    body: ApprovalDecisionRequest,
    request: Request,
    context: DemoContext,
) -> ApprovalView:
    try:
        _, _incident_id, workflow_run_id = await request.app.state.approvals.decide(
            context, approval_id, action, body.comment
        )
        if action == "approve" and workflow_run_id is not None:
            task = asyncio.create_task(
                request.app.state.workflow_coordinator.execute(context, workflow_run_id)
            )
            request.app.state.workflow_tasks.add(task)
            task.add_done_callback(request.app.state.workflow_tasks.discard)
        approvals = await request.app.state.operations.list_approvals(context)
        return next(item for item in approvals if item.id == approval_id)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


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


@router.get("/incidents/{incident_id}/workflow/checkpoints")
async def workflow_checkpoints(
    incident_id: UUID, request: Request, context: DemoContext
) -> list[dict]:
    try:
        return await request.app.state.operations.workflow_checkpoints(context, incident_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="workflow not found") from error


@router.post("/incidents/{incident_id}/workflow/replay")
async def replay_workflow_checkpoint(
    incident_id: UUID,
    body: CheckpointReplayRequest,
    request: Request,
    context: DemoContext,
) -> dict:
    try:
        return await request.app.state.operations.replay_checkpoint(
            context, incident_id, body.checkpoint_id
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail="checkpoint not found") from error


@router.post("/incidents/{incident_id}/workflow/{action}", response_model=WorkflowRecoveryView)
async def control_workflow(
    incident_id: UUID, action: str, request: Request, context: DemoContext
) -> WorkflowRecoveryView:
    try:
        recovery = await request.app.state.operations.workflow_control(context, incident_id, action)
        if action in {"resume", "cancel"}:
            task = asyncio.create_task(
                request.app.state.workflow_coordinator.execute(context, recovery.run_id)
            )
            request.app.state.workflow_tasks.add(task)
            task.add_done_callback(request.app.state.workflow_tasks.discard)
        return recovery
    except LookupError as error:
        raise HTTPException(status_code=404, detail="workflow not found") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
