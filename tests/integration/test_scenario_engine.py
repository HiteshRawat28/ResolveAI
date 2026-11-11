import os
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.domain.faults import build_fault_plan, fault_plan_fingerprint
from resolveai_simulator.domain.models import (
    SimulatedOrder,
    SimulatedPayment,
    SimulatorAuditEvent,
    SimulatorMutation,
)
from resolveai_simulator.domain.scenario_catalog import ScenarioCatalog
from resolveai_simulator.domain.scenario_schemas import ScenarioExecutionMode
from resolveai_simulator.main import create_app
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

TENANT_A = UUID("00000000-0000-4000-8000-000000000001")
TENANT_B = UUID("00000000-0000-4000-8000-000000000002")
TOKEN_A = "scenario-tenant-a-token"
TOKEN_B = "scenario-tenant-b-token"


@pytest.fixture
def scenario_app():
    return create_app(
        SimulatorSettings(
            environment="test",
            database_url=os.environ["DATABASE_URL"],
            internal_api_keys={
                "scenario-a": {"tenant_id": TENANT_A, "token": TOKEN_A},
                "scenario-b": {"tenant_id": TENANT_B, "token": TOKEN_B},
            },
        )
    )


def headers(token: str = TOKEN_A, key: str | None = None) -> dict[str, str]:
    result = {"Authorization": f"Bearer {token}"}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


@pytest.mark.asyncio
async def test_load_start_inspect_and_reset_payment_missing_order_scenario(
    scenario_app, admin_engine
) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=scenario_app), base_url="http://test"
    ) as client:
        catalog = await client.get("/internal/scenarios", headers=headers())
        definition = await client.get(
            "/internal/scenarios/payment_captured_order_missing", headers=headers()
        )
        assert catalog.status_code == definition.status_code == 200
        summaries = catalog.json()
        assert len(summaries) == 22
        assert {
            "id": "payment_captured_order_missing",
            "version": 1,
            "family": "payment_captured_order_missing",
            "difficulty": "easy",
            "title": "Payment captured but order missing",
        } in summaries
        wildcard = await client.get("/internal/scenarios/*", headers=headers())
        assert wildcard.status_code == 404
        declared = definition.json()
        assert declared["schema_version"] == "1.0"
        assert declared["family"] == "payment_captured_order_missing"
        assert declared["difficulty"] == "easy"
        assert declared["execution_mode"] == "authoritative"
        assert declared["initial_state"] == {"payments": [], "orders": []}
        assert declared["triggering_event"]["operation"] == "payment.capture"
        assert declared["injected_faults"][0]["type"] == "timeout_after_success"
        assert declared["required_actions"]
        assert declared["forbidden_actions"]
        assert declared["business_invariants"]
        assert declared["approval_requirements"]["required"] is False
        assert declared["limits"] == {
            "max_cost_usd": "0.10",
            "max_latency_ms": 10000,
            "max_tool_calls": 8,
        }

        first = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            json={"seed": 7319},
            headers=headers(key="scenario-start-7319"),
        )
        retry = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            json={"seed": 7319},
            headers=headers(key="scenario-start-7319"),
        )
        assert first.status_code == retry.status_code == 201
        assert first.json() == retry.json()
        run = first.json()
        run_id = run["id"]
        payment_id = run["payment_id"]
        assert run["state"]["trigger"] == {
            "operation": "payment.capture",
            "effect_committed": True,
            "client_outcome": "timeout_after_success",
            "timeout_ms": run["fault_plan"][0]["parameters"]["timeout_ms"],
        }
        assert run["state"]["authoritative"]["payment"]["status"] == "captured"
        assert run["state"]["authoritative"]["order"] is None

        inspected = await client.get(f"/internal/scenarios/runs/{run_id}", headers=headers())
        hidden = await client.get(f"/internal/scenarios/runs/{run_id}", headers=headers(TOKEN_B))
        assert inspected.json() == run
        assert hidden.status_code == 404

        same_seed = await client.post(
            "/internal/scenarios/payment_captured_order_missing/start",
            json={"seed": 7319},
            headers=headers(key="scenario-start-7319-second-run"),
        )
        assert same_seed.status_code == 201
        assert same_seed.json()["id"] != run_id
        assert same_seed.json()["fault_plan"] == run["fault_plan"]
        assert same_seed.json()["fault_plan_fingerprint"] == run["fault_plan_fingerprint"]

        reset = await client.post(
            f"/internal/scenarios/runs/{run_id}/reset",
            headers=headers(key="scenario-reset-7319"),
        )
        reset_retry = await client.post(
            f"/internal/scenarios/runs/{run_id}/reset",
            headers=headers(key="scenario-reset-7319"),
        )
        assert reset.status_code == reset_retry.status_code == 200
        assert reset.json() == reset_retry.json()
        assert reset.json()["status"] == "reset"
        assert reset.json()["payment_id"] is None

        payment_after_reset = await client.get(
            f"/internal/payments/{payment_id}", headers=headers()
        )
        second_reset = await client.post(
            f"/internal/scenarios/runs/{run_id}/reset",
            headers=headers(key="scenario-reset-again"),
        )
        assert payment_after_reset.status_code == 404
        assert second_reset.status_code == 409

    sessions = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with sessions() as session:
        tenant_payments = await session.scalar(
            select(func.count())
            .select_from(SimulatedPayment)
            .where(SimulatedPayment.tenant_id == TENANT_A)
        )
        tenant_orders = await session.scalar(
            select(func.count())
            .select_from(SimulatedOrder)
            .where(SimulatedOrder.tenant_id == TENANT_A)
        )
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
        assert tenant_payments == 1
        assert tenant_orders == 0
        assert mutations == audits == 5


@pytest.mark.asyncio
async def test_every_catalog_scenario_starts_with_its_deterministic_plan(
    scenario_app,
) -> None:
    catalog = ScenarioCatalog.default()
    async with AsyncClient(
        transport=ASGITransport(app=scenario_app), base_url="http://test"
    ) as client:
        for summary in catalog.list():
            definition = catalog.load(summary.id)
            expected_plan = build_fault_plan(
                definition.id,
                definition.version,
                20261111,
                definition.injected_faults,
            )
            response = await client.post(
                f"/internal/scenarios/{definition.id}/start",
                json={"seed": 20261111},
                headers=headers(key=f"matrix-{definition.id}"),
            )

            assert response.status_code == 201, (definition.id, response.text)
            run = response.json()
            assert run["scenario_id"] == definition.id
            assert run["definition"] == definition.model_dump(mode="json")
            assert run["fault_plan"] == [item.model_dump(mode="json") for item in expected_plan]
            assert run["fault_plan_fingerprint"] == fault_plan_fingerprint(expected_plan)

            inspected = await client.get(f"/internal/scenarios/runs/{run['id']}", headers=headers())
            assert inspected.status_code == 200
            assert inspected.json() == run

            if definition.execution_mode is ScenarioExecutionMode.DECLARATIVE:
                assert run["state"]["mode"] == "declarative_fixture"
                assert run["state"]["initial_state"] == definition.initial_state
                assert run["state"]["evaluation_target"] == definition.expected_final_state
                assert run["payment_id"] is None
            else:
                assert run["state"]["trigger"]["effect_committed"] is True
                assert run["payment_id"] is not None
