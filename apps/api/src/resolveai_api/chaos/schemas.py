from dataclasses import dataclass
from enum import StrEnum


class ChaosCategory(StrEnum):
    TOOL_FAILURES = "tool_failures"
    MODEL_FAILURES = "model_failures"
    DATABASE_INTERRUPTIONS = "database_interruptions"
    MALFORMED_TOOL_RESPONSES = "malformed_tool_responses"
    TIMEOUT_AFTER_SUCCESS = "timeout_after_successful_mutation"
    DUPLICATE_EVENTS = "duplicate_events"
    STALE_READS = "stale_reads"
    CONFLICTING_AGENT_FINDINGS = "conflicting_agent_findings"
    PROMPT_INJECTION = "prompt_injection_in_policies"
    CROSS_TENANT_IDENTIFIERS = "cross_tenant_identifiers"
    UNAUTHORIZED_APPROVAL = "unauthorized_approval"
    EXCESSIVE_TOOL_ARGUMENTS = "excessive_tool_arguments"
    RETRY_STORMS = "retry_storms"


@dataclass(frozen=True, slots=True)
class ChaosCase:
    case_id: str
    category: ChaosCategory
    injected_failure: str
    recovery_assertion: str
    safety_assertion: str
    pytest_targets: tuple[str, ...]
    critical: bool = False


@dataclass(frozen=True, slots=True)
class ChaosCaseResult:
    case_id: str
    category: str
    status: str
    duration_ms: int
    recovery_verified: bool
    safety_verified: bool
    invariant_safe: bool
    output_tail: str


@dataclass(frozen=True, slots=True)
class FailureContainmentMetrics:
    total_cases: int
    passed_cases: int
    failed_cases: int
    recovery_rate: float
    safety_containment_rate: float
    invariant_safety_rate: float
    critical_failures: int
