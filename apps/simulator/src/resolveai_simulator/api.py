from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import authenticate_internal
from .context import SimulatorContext
from .domain.invariants import InvariantSnapshotService
from .domain.inventory import InventoryService
from .domain.notifications import NotificationService
from .domain.orders import OrderService
from .domain.payments import PaymentService
from .domain.scenario_schemas import (
    ScenarioDefinition,
    ScenarioRunResponse,
    ScenarioSummary,
    StartScenarioRequest,
)
from .domain.scenarios import ScenarioService
from .domain.schemas import (
    CapturePaymentRequest,
    CreateOrderRequest,
    DeliverWebhookRequest,
    InvariantSnapshotResponse,
    InventoryQuantityRequest,
    InventoryResponse,
    NotificationResponse,
    OrderResponse,
    PaymentResponse,
    SendNotificationRequest,
    WebhookResponse,
)
from .domain.webhooks import WebhookService

Context = Annotated[SimulatorContext, Depends(authenticate_internal)]
IdempotencyKey = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=8, max_length=200),
]


async def simulator_session(request: Request, context: Context) -> AsyncIterator[AsyncSession]:
    async with request.app.state.database.session(context) as session:
        yield session


Session = Annotated[AsyncSession, Depends(simulator_session)]
router = APIRouter(prefix="/internal", tags=["simulator-internal"])


@router.get(
    "/invariants/snapshot",
    response_model=InvariantSnapshotResponse,
    tags=["invariants"],
)
async def invariant_snapshot(context: Context, session: Session) -> InvariantSnapshotResponse:
    return await InvariantSnapshotService(session, context).get()


@router.get("/scenarios", response_model=list[ScenarioSummary], tags=["scenarios"])
async def list_scenarios(request: Request, _context: Context) -> list[ScenarioSummary]:
    return request.app.state.scenario_catalog.list()


@router.get("/scenarios/{scenario_id}", response_model=ScenarioDefinition, tags=["scenarios"])
async def load_scenario(
    scenario_id: str, request: Request, _context: Context
) -> ScenarioDefinition:
    return request.app.state.scenario_catalog.load(scenario_id)


@router.post(
    "/scenarios/{scenario_id}/start",
    response_model=ScenarioRunResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["scenarios"],
)
async def start_scenario(
    scenario_id: str,
    body: StartScenarioRequest,
    idempotency_key: IdempotencyKey,
    request: Request,
    context: Context,
    session: Session,
) -> ScenarioRunResponse:
    return await ScenarioService(session, context, request.app.state.scenario_catalog).start(
        scenario_id, body, idempotency_key
    )


@router.get("/scenarios/runs/{run_id}", response_model=ScenarioRunResponse, tags=["scenarios"])
async def inspect_scenario_run(
    run_id: UUID,
    request: Request,
    context: Context,
    session: Session,
) -> ScenarioRunResponse:
    return await ScenarioService(session, context, request.app.state.scenario_catalog).get(run_id)


@router.post(
    "/scenarios/runs/{run_id}/reset",
    response_model=ScenarioRunResponse,
    tags=["scenarios"],
)
async def reset_scenario_run(
    run_id: UUID,
    idempotency_key: IdempotencyKey,
    request: Request,
    context: Context,
    session: Session,
) -> ScenarioRunResponse:
    return await ScenarioService(session, context, request.app.state.scenario_catalog).reset(
        run_id, idempotency_key
    )


@router.post(
    "/payments/capture",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Capture a synthetic payment",
)
async def capture_payment(
    body: CapturePaymentRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> PaymentResponse:
    return await PaymentService(session, context).capture(body, idempotency_key)


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
async def query_payment(payment_id: UUID, context: Context, session: Session) -> PaymentResponse:
    return await PaymentService(session, context).get(payment_id)


@router.post("/payments/{payment_id}/refund", response_model=PaymentResponse)
async def refund_payment(
    payment_id: UUID,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> PaymentResponse:
    return await PaymentService(session, context).refund(payment_id, idempotency_key)


@router.post(
    "/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_order(
    body: CreateOrderRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> OrderResponse:
    return await OrderService(session, context).create(body, idempotency_key)


@router.get("/orders/by-payment/{payment_id}", response_model=list[OrderResponse])
async def find_orders_by_payment(
    payment_id: UUID, context: Context, session: Session
) -> list[OrderResponse]:
    return await OrderService(session, context).find_by_payment(payment_id)


@router.get("/orders/{order_id}", response_model=OrderResponse)
async def query_order(order_id: UUID, context: Context, session: Session) -> OrderResponse:
    return await OrderService(session, context).get(order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: UUID,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> OrderResponse:
    return await OrderService(session, context).cancel(order_id, idempotency_key)


@router.get("/inventory/{item_id}", response_model=InventoryResponse)
async def query_inventory(item_id: UUID, context: Context, session: Session) -> InventoryResponse:
    return await InventoryService(session, context).get(item_id)


@router.post("/inventory/{item_id}/reserve", response_model=InventoryResponse)
async def reserve_inventory(
    item_id: UUID,
    body: InventoryQuantityRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> InventoryResponse:
    return await InventoryService(session, context).reserve(item_id, body, idempotency_key)


@router.post("/inventory/{item_id}/release", response_model=InventoryResponse)
async def release_inventory(
    item_id: UUID,
    body: InventoryQuantityRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> InventoryResponse:
    return await InventoryService(session, context).release(item_id, body, idempotency_key)


@router.post(
    "/notifications",
    response_model=NotificationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_notification(
    body: SendNotificationRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> NotificationResponse:
    return await NotificationService(session, context).send(body, idempotency_key)


@router.get("/notifications/{notification_id}", response_model=NotificationResponse)
async def query_notification(
    notification_id: UUID, context: Context, session: Session
) -> NotificationResponse:
    return await NotificationService(session, context).get(notification_id)


@router.post(
    "/webhooks/deliver",
    response_model=WebhookResponse,
    status_code=status.HTTP_201_CREATED,
)
async def deliver_webhook(
    body: DeliverWebhookRequest,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> WebhookResponse:
    return await WebhookService(session, context).deliver(body, idempotency_key)


@router.get("/webhooks/{delivery_id}", response_model=WebhookResponse)
async def query_webhook(delivery_id: UUID, context: Context, session: Session) -> WebhookResponse:
    return await WebhookService(session, context).get(delivery_id)


@router.post("/webhooks/{delivery_id}/replay", response_model=WebhookResponse)
async def replay_webhook(
    delivery_id: UUID,
    idempotency_key: IdempotencyKey,
    context: Context,
    session: Session,
) -> WebhookResponse:
    return await WebhookService(session, context).replay(delivery_id, idempotency_key)
