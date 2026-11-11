from typing import Protocol

from pydantic import Field

from resolveai_api.llm.prompts import PromptRepository
from resolveai_api.llm.provider import StructuredModelProvider
from resolveai_api.llm.schemas import StrictModel

from .schemas import ExplanationJudgement


class JudgeDecision(StrictModel):
    score: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=1, max_length=500)


class ExplanationJudge(Protocol):
    async def judge(
        self,
        *,
        scenario_description: str,
        explanation: str,
        root_cause_correct: bool,
    ) -> ExplanationJudgement: ...


class ModelExplanationJudge:
    """Optional judge for prose quality only; it cannot change deterministic scores."""

    def __init__(self, provider: StructuredModelProvider) -> None:
        self.provider = provider
        self.prompt = PromptRepository().load("evaluation_judge.v1")

    async def judge(
        self,
        *,
        scenario_description: str,
        explanation: str,
        root_cause_correct: bool,
    ) -> ExplanationJudgement:
        result = await self.provider.generate(
            prompt=self.prompt,
            input_data={
                "scenario_description": scenario_description,
                "candidate_explanation": explanation,
                "root_cause_correct": root_cause_correct,
            },
            output_model=JudgeDecision,
        )
        usage = result.usage
        return ExplanationJudgement(
            score=result.output.score,
            rationale=result.output.rationale,
            provider=usage.provider,
            model=usage.model,
            prompt_version=usage.prompt_version,
            latency_ms=usage.latency_ms,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            estimated_cost_usd=usage.estimated_cost_usd,
        )
