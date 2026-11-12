import pytest
from httpx import ASGITransport, AsyncClient
from resolveai_api.config import ApiSettings
from resolveai_api.main import create_app


@pytest.mark.asyncio
async def test_api_liveness_reports_service() -> None:
    settings = ApiSettings(service_name="resolveai-api", environment="test")
    application = create_app(settings)

    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/health/live", headers={"x-request-id": "not-a-uuid"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "resolveai-api", "database": None}
    assert response.headers["x-request-id"] != "not-a-uuid"
    assert response.headers["x-correlation-id"] == response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_api_preserves_valid_correlation_id() -> None:
    application = create_app(ApiSettings(environment="test"))
    correlation_id = "4f1e9b31-b6ec-46d6-b23a-7c2ec4b4aa82"

    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/health/live", headers={"x-correlation-id": correlation_id})

    assert response.status_code == 200
    assert response.headers["x-correlation-id"] == correlation_id
