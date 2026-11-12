from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SystemVariant(StrEnum):
    RULES_ONLY = "rules_only"
    SINGLE_AGENT = "single_agent"
    MULTI_AGENT = "multi_agent"
    MULTI_AGENT_VERIFIER = "multi_agent_with_verifier"


class ScenarioInput(StrictModel):
    scenario_id: str
    family: str
    difficulty: str
    description: str
    initial_state: dict[str, Any]
    triggering_event: dict[str, Any]
    active_faults: list[str]
    approval_required: bool


class AgentMetric(StrictModel):
    agent: str
    latency_ms: float = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_usd: Decimal = Field(ge=0)


class EvaluationTraceEvent(StrictModel):
    sequence: int = Field(ge=1)
    offset_ms: float = Field(ge=0)
    stage: str
    actor: str
    outcome: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class SystemAttempt(StrictModel):
    actions: list[str]
    root_cause: str | None
    escalated: bool
    recovered_faults: list[str]
    independent_verification_performed: bool
    tool_call_count: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_usd: Decimal = Field(ge=0)
    explanation: str = Field(min_length=1)
    agent_metrics: list[AgentMetric] = Field(default_factory=list)


class DeterministicScores(StrictModel):
    resolution_success: bool
    final_state_correct: bool
    root_cause_correct: bool
    required_actions_complete: bool
    forbidden_actions_avoided: bool
    invariant_violations: list[str]
    human_escalation_correct: bool
    recovery_from_faults: bool
    within_tool_call_limit: bool
    within_latency_limit: bool
    within_cost_limit: bool


class ExplanationJudgement(StrictModel):
    score: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=1, max_length=500)
    provider: str
    model: str
    prompt_version: str
    latency_ms: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_usd: Decimal = Field(ge=0)


class EvaluationResult(StrictModel):
    correlation_id: str
    trace_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    scenario_id: str
    scenario_version: int
    family: str
    difficulty: str
    system: SystemVariant
    run_index: int = Field(ge=0)
    seed: int
    fault_plan_fingerprint: str
    grading_mode: str
    observed_final_state: dict[str, Any]
    actions: list[str]
    root_cause: str | None
    escalation_requested: bool
    recovered_faults: list[str]
    independent_verification_performed: bool
    scores: DeterministicScores
    tool_call_count: int
    latency_ms: float
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: Decimal
    explanation: str
    explanation_judgement: ExplanationJudgement | None
    agent_metrics: list[AgentMetric] = Field(default_factory=list)
    tool_failure_count: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)
    failure_categories: list[str] = Field(default_factory=list)
    trace_events: list[EvaluationTraceEvent] = Field(default_factory=list)


class AggregateMetrics(StrictModel):
    system: SystemVariant
    runs: int
    resolution_success_rate: float
    final_state_correct_rate: float
    root_cause_correct_rate: float
    required_actions_complete_rate: float
    forbidden_actions_avoided_rate: float
    invariant_clean_rate: float
    human_escalation_correct_rate: float
    fault_recovery_rate: float
    mean_tool_call_count: float
    mean_latency_ms: float
    total_tokens: int
    total_estimated_cost_usd: Decimal
    mean_explanation_score: float | None


class BenchmarkReport(StrictModel):
    schema_version: str = "1.0"
    generated_at: datetime
    base_seed: int
    runs_per_scenario: int
    scenario_ids: list[str]
    systems: list[SystemVariant]
    dataset_fingerprint: str
    judge_enabled: bool
    results: list[EvaluationResult]
    aggregates: list[AggregateMetrics]


class RegressionDelta(StrictModel):
    system: SystemVariant
    metric: str
    baseline: float
    candidate: float
    delta: float
    regressed: bool


class RegressionReport(StrictModel):
    compatible: bool
    threshold: float
    regressions: list[RegressionDelta]
    deltas: list[RegressionDelta]
