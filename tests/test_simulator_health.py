import pytest
from httpx import ASGITransport, AsyncClient
from resolveai_simulator.config import SimulatorSettings
from resolveai_simulator.main import create_app


@pytest.mark.asyncio
async def test_simulator_liveness_reports_service() -> None:
    settings = SimulatorSettings(service_name="resolveai-simulator", environment="test")
    application = create_app(settings)

    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "resolveai-simulator",
        "database": None,
    }
