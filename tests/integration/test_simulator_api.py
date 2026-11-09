import os
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.models import (
    SimulatedInventoryItem,
    SimulatedOrder,
    SimulatedPayment,
    SimulatedWebhookDelivery,
    SimulatorAuditEvent,
    SimulatorMutation,
)
from resolveai_simulator.main import create_app
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker

TENANT_A = UUID("00000000-0000-4000-8000-000000000001")
TENANT_B = UUID("00000000-0000-4000-8000-000000000002")
TOKEN_A = "tenant-a-internal-token"
TOKEN_B = "tenant-b-internal-token"


@pytest.fixture
def simulator_app():
    settings = SimulatorSettings(
        environment="test",
        database_url=os.environ["DATABASE_URL"],
        internal_api_keys={
            "test-a": {"tenant_id": TENANT_A, "token": TOKEN_A},
            "test-b": {"tenant_id": TENANT_B, "token": TOKEN_B},
        },
    )
    return create_app(settings)


def auth(token: str = TOKEN_A, key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


@pytest.mark.asyncio
async def test_payment_execution_retries_conflicts_and_invalid_transition(
    simulator_app, admin_engine
) -> None:
    transport = ASGITransport(app=simulator_app)
    capture = {
        "external_ref": "pay-1001",
        "customer_ref": "customer-1",
        "amount": "42.50",
        "currency": "USD",
    }
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.post("/internal/payments/capture", json=capture)).status_code == 401

        first = await client.post(
            "/internal/payments/capture", json=capture, headers=auth(key="capture-1001")
        )
        retry = await client.post(
            "/internal/payments/capture", json=capture, headers=auth(key="capture-1001")
        )
        assert first.status_code == retry.status_code == 201
        assert first.json() == retry.json()
        payment_id = first.json()["id"]

        query = await client.get(f"/internal/payments/{payment_id}", headers=auth())
        hidden = await client.get(f"/internal/payments/{payment_id}", headers=auth(TOKEN_B))
        assert query.status_code == 200
        assert hidden.status_code == 404

        conflict_payload = {**capture, "amount": "43.00"}
        conflict = await client.post(
            "/internal/payments/capture",
            json=conflict_payload,
            headers=auth(key="capture-1001"),
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "idempotency_conflict"

        other_tenant = await client.post(
            "/internal/payments/capture",
            json={**capture, "external_ref": "tenant-b-pay", "amount": "43.00"},
            headers=auth(TOKEN_B, key="capture-1001"),
        )
        assert other_tenant.status_code == 201

        refund = await client.post(
            f"/internal/payments/{payment_id}/refund", headers=auth(key="refund-1001")
        )
        refund_retry = await client.post(
            f"/internal/payments/{payment_id}/refund", headers=auth(key="refund-1001")
        )
        invalid = await client.post(
            f"/internal/payments/{payment_id}/refund", headers=auth(key="refund-1001-again")
        )
        assert refund.status_code == refund_retry.status_code == 200
        assert refund.json() == refund_retry.json()
        assert refund.json()["status"] == "refunded"
        assert invalid.status_code == 409
        assert invalid.json()["error"]["code"] == "invalid_transition"

    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session:
        payment = await session.get(SimulatedPayment, UUID(payment_id))
        mutations = await session.scalar(
            select(func.count())
            .select_from(SimulatorMutation)
            .where(SimulatorMutation.tenant_id == TENANT_A)
        )
        audits = await session.scalar(
            select(func.count())
            .select_from(SimulatorAuditEvent)
            .where(SimulatorAuditEvent.tenant_id == TENANT_A)
        )
        assert payment is not None and payment.status.value == "refunded"
        assert mutations == audits == 2

        audit_id = await session.scalar(
            select(SimulatorAuditEvent.id).where(SimulatorAuditEvent.tenant_id == TENANT_A)
        )

    with pytest.raises(DBAPIError):
        async with sessions() as session, session.begin():
            await session.execute(
                delete(SimulatorAuditEvent).where(SimulatorAuditEvent.id == audit_id)
            )


@pytest.mark.asyncio
async def test_order_create_cancel_and_idempotent_retry(simulator_app, admin_engine) -> None:
    body = {
        "external_ref": "order-1001",
        "customer_ref": "customer-1",
        "total_amount": "15.00",
        "currency": "USD",
    }
    async with AsyncClient(
        transport=ASGITransport(app=simulator_app), base_url="http://test"
    ) as client:
        created = await client.post("/internal/orders", json=body, headers=auth(key="order-create"))
        retried = await client.post("/internal/orders", json=body, headers=auth(key="order-create"))
        assert created.status_code == retried.status_code == 201
        assert created.json() == retried.json()
        order_id = created.json()["id"]

        cancelled = await client.post(
            f"/internal/orders/{order_id}/cancel", headers=auth(key="order-cancel")
        )
        cancel_retry = await client.post(
            f"/internal/orders/{order_id}/cancel", headers=auth(key="order-cancel")
        )
        invalid = await client.post(
            f"/internal/orders/{order_id}/cancel", headers=auth(key="order-cancel-again")
        )
        assert cancelled.json() == cancel_retry.json()
        assert cancelled.json()["status"] == "cancelled"
        assert invalid.status_code == 409

    async with async_sessionmaker(admin_engine, expire_on_commit=False)() as session:
        order = await session.get(SimulatedOrder, UUID(order_id))
        assert order is not None and order.status.value == "cancelled"


@pytest.mark.asyncio
async def test_inventory_reservation_release_and_bounds(simulator_app, admin_engine) -> None:
    item = SimulatedInventoryItem(
        tenant_id=TENANT_A,
        sku=f"sku-{uuid4()}",
        name="Synthetic item",
        available_quantity=10,
        reserved_quantity=0,
    )
    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        session.add(item)

    async with AsyncClient(
        transport=ASGITransport(app=simulator_app), base_url="http://test"
    ) as client:
        order = await client.post(
            "/internal/orders",
            json={
                "external_ref": f"inventory-order-{uuid4()}",
                "customer_ref": "customer-1",
                "total_amount": "0.00",
                "currency": "USD",
            },
            headers=auth(key="inventory-order-create"),
        )
        assert order.status_code == 201
        order_id = order.json()["id"]
        reserved = await client.post(
            f"/internal/inventory/{item.id}/reserve",
            json={"order_id": order_id, "quantity": 4},
            headers=auth(key="reserve-four"),
        )
        retry = await client.post(
            f"/internal/inventory/{item.id}/reserve",
            json={"order_id": order_id, "quantity": 4},
            headers=auth(key="reserve-four"),
        )
        assert reserved.json() == retry.json()
        assert reserved.json()["available_quantity"] == 6
        assert reserved.json()["reserved_quantity"] == 4

        released = await client.post(
            f"/internal/inventory/{item.id}/release",
            json={"order_id": order_id, "quantity": 3},
            headers=auth(key="release-three"),
        )
        invalid = await client.post(
            f"/internal/inventory/{item.id}/release",
            json={"order_id": order_id, "quantity": 2},
            headers=auth(key="release-too-many"),
        )
        assert released.status_code == 200
        assert invalid.status_code == 409

    async with sessions() as session:
        persisted = await session.get(SimulatedInventoryItem, item.id)
        assert persisted is not None
        assert persisted.available_quantity == 9
        assert persisted.reserved_quantity == 1


@pytest.mark.asyncio
async def test_notification_and_webhook_delivery_replay(simulator_app, admin_engine) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=simulator_app), base_url="http://test"
    ) as client:
        notification_body = {
            "recipient_ref": "customer-1",
            "channel": "email",
            "template": "order-confirmed",
            "payload": {"order_ref": "order-1"},
        }
        sent = await client.post(
            "/internal/notifications",
            json=notification_body,
            headers=auth(key="notify-order-1"),
        )
        sent_retry = await client.post(
            "/internal/notifications",
            json=notification_body,
            headers=auth(key="notify-order-1"),
        )
        assert sent.status_code == sent_retry.status_code == 201
        assert sent.json() == sent_retry.json()
        queried = await client.get(f"/internal/notifications/{sent.json()['id']}", headers=auth())
        assert queried.json()["status"] == "sent"

        webhook_body = {
            "event_id": "event-1001",
            "event_type": "order.created",
            "destination": "simulator://webhook-sink",
            "payload": {"order_ref": "order-1"},
        }
        delivered = await client.post(
            "/internal/webhooks/deliver",
            json=webhook_body,
            headers=auth(key="deliver-event-1001"),
        )
        delivery_retry = await client.post(
            "/internal/webhooks/deliver",
            json=webhook_body,
            headers=auth(key="deliver-event-1001"),
        )
        assert delivered.json() == delivery_retry.json()
        delivery_id = delivered.json()["id"]

        replay = await client.post(
            f"/internal/webhooks/{delivery_id}/replay",
            headers=auth(key="replay-event-1001"),
        )
        replay_retry = await client.post(
            f"/internal/webhooks/{delivery_id}/replay",
            headers=auth(key="replay-event-1001"),
        )
        assert replay.json() == replay_retry.json()
        assert replay.json()["attempt_count"] == 2

    async with async_sessionmaker(admin_engine, expire_on_commit=False)() as session:
        persisted = await session.get(SimulatedWebhookDelivery, UUID(delivery_id))
        assert persisted is not None and persisted.attempt_count == 2
        mutation_count = await session.scalar(select(func.count()).select_from(SimulatorMutation))
        audit_count = await session.scalar(select(func.count()).select_from(SimulatorAuditEvent))
        assert mutation_count == audit_count == 3
