from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SupervisorTaskDecision(StrictModel):
    node: Literal["payment_investigator", "order_investigator", "inventory_investigator"]
    objective: str = Field(min_length=1, max_length=300)


class SupervisorDecision(StrictModel):
    tasks: list[SupervisorTaskDecision] = Field(min_length=3, max_length=3)


class InvestigatorDecision(StrictModel):
    finding_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,99}$")
    summary: str = Field(min_length=1, max_length=500)


class RootCauseProposal(StrictModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,99}$")
    summary: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1, max_length=10)


class PlannerDecision(StrictModel):
    recommended_actions: list[Literal["create_order", "send_notification"]] = Field(
        min_length=1,
        max_length=2,
    )
    verification_criteria: list[str] = Field(min_length=1, max_length=10)
    root_causes: list[RootCauseProposal] = Field(min_length=1, max_length=5)


class ModelUsage(StrictModel):
    provider: str
    model: str
    prompt_version: str
    prompt_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    response_id: str | None
    attempts: int = Field(ge=1)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    estimated_cost_usd: Decimal = Field(ge=0)


class ModelCallResult[OutputT: BaseModel](StrictModel):
    output: OutputT
    usage: ModelUsage
