from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from resolveai_api.config import ApiSettings, DemoPrincipal
from resolveai_api.main import create_app
from resolveai_api.operations.schemas import IncidentSummary
from resolveai_api.security.context import TenantContext

ALPHA_TENANT = UUID("00000000-0000-4000-8000-000000000001")
BETA_TENANT = UUID("00000000-0000-4000-8000-000000000002")
ALPHA_ACTOR = UUID("10000000-0000-4000-8000-000000000001")
BETA_ACTOR = UUID("10000000-0000-4000-8000-000000000002")


class TenantAwareOperations:
    async def list_incidents(self, context: TenantContext) -> list[IncidentSummary]:
        now = datetime.now(UTC)
        return [
            IncidentSummary(
                id=context.tenant_id,
                title=f"Incident for {context.tenant_id}",
                incident_type="other",
                severity="low",
                status="detected",
                correlation_key=f"tenant:{context.tenant_id}",
                created_at=now,
                updated_at=now,
            )
        ]


def operations_app():
    application = create_app(
        ApiSettings(
            service_name="resolveai-api",
            environment="test",
            demo_api_tokens={
                "alpha-token": DemoPrincipal(tenant_id=ALPHA_TENANT, actor_id=ALPHA_ACTOR),
                "beta-token": DemoPrincipal(tenant_id=BETA_TENANT, actor_id=BETA_ACTOR),
            },
        )
    )
    application.state.operations = TenantAwareOperations()
    return application


@pytest.mark.asyncio
async def test_operations_api_requires_authentication() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=operations_app()), base_url="http://test"
    ) as client:
        response = await client.get("/operations/incidents")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_operations_api_derives_tenant_from_bearer_token() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=operations_app()), base_url="http://test"
    ) as client:
        alpha = await client.get(
            "/operations/incidents", headers={"Authorization": "Bearer alpha-token"}
        )
        beta = await client.get(
            "/operations/incidents", headers={"Authorization": "Bearer beta-token"}
        )

    assert alpha.status_code == 200
    assert beta.status_code == 200
    assert alpha.json()[0]["id"] == str(ALPHA_TENANT)
    assert beta.json()[0]["id"] == str(BETA_TENANT)
    assert alpha.json()[0]["id"] != beta.json()[0]["id"]


@pytest.mark.asyncio
async def test_benchmark_dashboard_requires_auth_and_supports_filters() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=operations_app()), base_url="http://test"
    ) as client:
        unauthorized = await client.get("/operations/benchmarks/dashboard")
        response = await client.get(
            "/operations/benchmarks/dashboard",
            params={
                "systems": "multi_agent_with_verifier",
                "scenario_id": "duplicate_webhook_easy",
                "runs_per_scenario": 1,
                "base_seed": 7319,
            },
            headers={"Authorization": "Bearer alpha-token"},
        )

    assert unauthorized.status_code == 401
    assert response.status_code == 200
    payload = response.json()
    assert payload["result_count"] == 1
    assert payload["partial"] is True
    assert payload["systems"][0]["system"] == "multi_agent_with_verifier"
    assert payload["traces"][0]["scenario_id"] == "duplicate_webhook_easy"
