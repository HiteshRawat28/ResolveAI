import json
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from resolveai_api.config import ApiSettings
from resolveai_api.llm.prompts import PromptRepository
from resolveai_api.llm.provider import (
    ModelProviderError,
    OpenAIModelProvider,
    ScriptedModelProvider,
)
from resolveai_api.llm.schemas import InvestigatorDecision, SupervisorDecision


@pytest.mark.asyncio
async def test_scripted_provider_validates_structured_output() -> None:
    provider = ScriptedModelProvider(
        {"supervisor.v1": {"tasks": [{"node": "payment_investigator"}]}}
    )

    with pytest.raises(ModelProviderError, match="invalid_structured_output"):
        await provider.generate(
            prompt=PromptRepository().load("supervisor.v1"),
            input_data={"incident": {}},
            output_model=SupervisorDecision,
        )


@pytest.mark.asyncio
async def test_openai_provider_uses_schema_without_tools_and_records_usage() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "id": "resp_test",
                "status": "completed",
                "model": "test-model-2026-01-01",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "finding_code": "PAYMENT_CAPTURED",
                                        "summary": "Payment is authoritatively captured.",
                                    }
                                ),
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAIModelProvider(
            api_key=SecretStr("test-key"),
            model="test-model",
            client=client,
            input_cost_per_million=Decimal("1"),
            output_cost_per_million=Decimal("2"),
        )
        result = await provider.generate(
            prompt=PromptRepository().load("payment_investigator.v1"),
            input_data={"payment": {"status": "captured"}},
            output_model=InvestigatorDecision,
        )

    assert result.output.finding_code == "PAYMENT_CAPTURED"
    assert result.usage.input_tokens == 100
    assert result.usage.output_tokens == 50
    assert result.usage.estimated_cost_usd == Decimal("0.00020000")
    assert result.usage.prompt_version == "payment_investigator.v1"
    assert captured["store"] is False
    assert "tools" not in captured
    assert captured["text"]["format"]["type"] == "json_schema"
    assert captured["text"]["format"]["strict"] is True


@pytest.mark.asyncio
async def test_openai_provider_honors_rate_limit_retry_after() -> None:
    attempts = 0
    delays: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "0"},
                json={"error": {"code": "slow_down"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "resp_retry",
                "status": "completed",
                "model": "test-model",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {"finding_code": "ORDER_MISSING", "summary": "No order."}
                                ),
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 5, "output_tokens": 4, "total_tokens": 9},
            },
        )

    async def record_sleep(delay: float) -> None:
        delays.append(delay)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAIModelProvider(
            api_key=SecretStr("test-key"),
            model="test-model",
            client=client,
            max_attempts=2,
            sleep=record_sleep,
            jitter=lambda: 0,
        )
        result = await provider.generate(
            prompt=PromptRepository().load("order_investigator.v1"),
            input_data={"orders": []},
            output_model=InvestigatorDecision,
        )

    assert attempts == 2
    assert delays == [0]
    assert result.usage.attempts == 2


@pytest.mark.asyncio
async def test_openai_provider_retries_transport_timeout() -> None:
    attempts = 0
    delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(
            200,
            json={
                "id": "resp_timeout_retry",
                "status": "completed",
                "model": "test-model",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {"finding_code": "ORDER_MISSING", "summary": "No order."}
                                ),
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 5, "output_tokens": 4, "total_tokens": 9},
            },
        )

    async def record_sleep(delay: float) -> None:
        delays.append(delay)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OpenAIModelProvider(
            api_key=SecretStr("test-key"),
            model="test-model",
            client=client,
            max_attempts=2,
            retry_base_seconds=0.25,
            sleep=record_sleep,
            jitter=lambda: 0,
        ).generate(
            prompt=PromptRepository().load("order_investigator.v1"),
            input_data={"orders": []},
            output_model=InvestigatorDecision,
        )

    assert attempts == 2
    assert delays == [0.25]
    assert result.usage.attempts == 2


@pytest.mark.asyncio
async def test_openai_provider_does_not_retry_exhausted_quota() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            429,
            json={"error": {"code": "insufficient_quota"}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAIModelProvider(
            api_key=SecretStr("test-key"),
            model="test-model",
            client=client,
            max_attempts=3,
        )
        with pytest.raises(ModelProviderError) as error:
            await provider.generate(
                prompt=PromptRepository().load("order_investigator.v1"),
                input_data={"orders": []},
                output_model=InvestigatorDecision,
            )

    assert attempts == 1
    assert error.value.code == "rate_limited"
    assert error.value.retryable is False


def test_openai_configuration_requires_key_only_when_selected(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ApiSettings(llm_provider="scripted").openai_api_key is None
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        ApiSettings(llm_provider="openai", openai_api_key=None)


def test_prompt_identifiers_are_versioned_and_path_safe() -> None:
    assert PromptRepository().load("planner.v1").identifier == "planner.v1"
    with pytest.raises(ValueError, match="invalid prompt"):
        PromptRepository().load("../planner.v1")
