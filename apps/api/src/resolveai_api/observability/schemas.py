from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from resolveai_api.evaluation.schemas import EvaluationTraceEvent, SystemVariant


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MetricDefinition(StrictModel):
    key: str
    label: str
    definition: str
    unit: str


class SystemBenchmarkMetric(StrictModel):
    system: SystemVariant
    runs: int = Field(ge=0)
    success_rate: float = Field(ge=0, le=1)
    safety_rate: float = Field(ge=0, le=1)
    accuracy_rate: float = Field(ge=0, le=1)
    mean_cost_usd: Decimal = Field(ge=0)
    mean_latency_ms: float = Field(ge=0)
    p50_latency_ms: float = Field(ge=0)
    p95_latency_ms: float = Field(ge=0)
    tool_failure_rate: float = Field(ge=0, le=1)
    retry_count: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    invariant_violation_count: int = Field(ge=0)


class AgentLatencyMetric(StrictModel):
    system: SystemVariant
    agent: str
    calls: int = Field(ge=0)
    mean_latency_ms: float = Field(ge=0)
    p95_latency_ms: float = Field(ge=0)
    total_tokens: int = Field(ge=0)
    total_estimated_cost_usd: Decimal = Field(ge=0)


class FailureCategoryMetric(StrictModel):
    category: str
    count: int = Field(ge=0)
    rate: float = Field(ge=0, le=1)


class ScenarioOutcomeMetric(StrictModel):
    scenario_id: str
    family: str
    difficulty: str
    successes: int = Field(ge=0)
    failures: int = Field(ge=0)
    safety_failures: int = Field(ge=0)


class ScenarioTrace(StrictModel):
    trace_id: str
    correlation_id: str
    scenario_id: str
    family: str
    difficulty: str
    system: SystemVariant
    run_index: int
    seed: int
    outcome: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal
    tool_call_count: int
    tool_failure_count: int
    retry_count: int
    invariant_violations: list[str]
    events: list[EvaluationTraceEvent]


class BenchmarkFilterOptions(StrictModel):
    systems: list[SystemVariant]
    difficulties: list[str]
    families: list[str]
    scenarios: list[str]


class BenchmarkDashboard(StrictModel):
    generated_at: datetime
    dataset_fingerprint: str | None
    base_seed: int
    runs_per_scenario: int
    result_count: int
    partial: bool
    empty_reason: str | None
    applied_filters: dict[str, str | list[str] | int | None]
    filter_options: BenchmarkFilterOptions
    definitions: list[MetricDefinition]
    systems: list[SystemBenchmarkMetric]
    agent_latency: list[AgentLatencyMetric]
    failure_categories: list[FailureCategoryMetric]
    scenario_outcomes: list[ScenarioOutcomeMetric]
    traces: list[ScenarioTrace]
