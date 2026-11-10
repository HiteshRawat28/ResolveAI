import os
from decimal import Decimal

import pytest
from pydantic import SecretStr
from resolveai_api.llm.prompts import PromptRepository
from resolveai_api.llm.provider import OpenAIModelProvider
from resolveai_api.llm.schemas import InvestigatorDecision

pytestmark = pytest.mark.live_model


@pytest.mark.asyncio
async def test_openai_structured_output_live() -> None:
    if os.getenv("RUN_LIVE_MODEL_TESTS") != "1":
        pytest.skip("set RUN_LIVE_MODEL_TESTS=1 to enable live model tests")
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        pytest.skip("OPENAI_API_KEY is required for the opt-in live test")

    provider = OpenAIModelProvider(
        api_key=SecretStr(api_key),
        model=os.getenv("LLM_MODEL", "gpt-4.1-mini"),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
        max_attempts=int(os.getenv("LLM_MAX_ATTEMPTS", "3")),
        input_cost_per_million=Decimal(os.getenv("LLM_INPUT_COST_PER_MILLION", "0")),
        output_cost_per_million=Decimal(os.getenv("LLM_OUTPUT_COST_PER_MILLION", "0")),
    )
    result = await provider.generate(
        prompt=PromptRepository().load("payment_investigator.v1"),
        input_data={
            "payment": {"status": "captured", "amount": "25.00", "currency": "USD"},
            "evidence_id": "live.payment",
        },
        output_model=InvestigatorDecision,
    )

    assert result.output.finding_code
    assert result.usage.input_tokens > 0
    assert result.usage.output_tokens > 0
