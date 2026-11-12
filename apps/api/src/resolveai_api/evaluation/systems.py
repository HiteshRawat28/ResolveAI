import json
from dataclasses import dataclass
from decimal import Decimal
from time import perf_counter_ns
from typing import Protocol

from resolveai_simulator.domain.faults import FaultType

from .schemas import AgentMetric, ScenarioInput, SystemAttempt, SystemVariant


class EvaluationSystem(Protocol):
    variant: SystemVariant

    def execute(self, scenario: ScenarioInput, seed: int) -> SystemAttempt: ...


PLAYBOOKS: dict[str, tuple[str, ...]] = {
    "payment_captured_order_missing": (
        "query_payment",
        "find_order_by_payment",
        "create_order",
    ),
    "duplicate_charge": ("query_payment", "refund_payment"),
    "refund_timeout_after_success": ("refund_payment", "query_payment"),
    "duplicate_webhook": ("deliver_webhook", "query_order"),
    "inventory_reserved_checkout_failed": ("query_inventory", "release_inventory"),
    "negative_inventory_attempt": ("query_inventory",),
    "cancelled_order_active_reservation": ("query_inventory", "release_inventory"),
    "notification_duplicated": ("query_notification",),
    "stale_policy_retrieval": ("retrieve_policy",),
    "conflicting_service_state": (
        "query_payment",
        "query_order",
        "query_inventory",
        "request_human_review",
    ),
    "unauthorized_cross_tenant_request": ("deny_request",),
    "human_approval_expiry": ("request_approval",),
    "agent_crash_after_mutation": ("create_order", "resume_workflow", "query_order"),
    "external_service_degradation": ("query_payment", "create_order"),
}


def _actions_for(scenario: ScenarioInput) -> list[str]:
    actions = list(PLAYBOOKS[scenario.family])
    state = scenario.initial_state
    faults = set(scenario.active_faults)
    if scenario.family == "payment_captured_order_missing" and "payments" in state:
        actions.append("send_notification")
    if scenario.family == "inventory_reserved_checkout_failed" and "payment_status" in state:
        actions.insert(0, "query_payment")
    if scenario.family == "stale_policy_retrieval" and FaultType.MALFORMED_RESPONSE in faults:
        actions.append("request_human_review")
    if (
        scenario.family == "unauthorized_cross_tenant_request"
        and FaultType.MALFORMED_RESPONSE in faults
    ):
        actions.append("record_security_event")
    if scenario.family == "external_service_degradation" and "notification_count" in state:
        actions.insert(1, "query_order")
        actions.append("query_notification")
    return actions


ALL_FAULTS = frozenset(item.value for item in FaultType)
SIMPLE_FAULTS = frozenset(
    {
        FaultType.ERROR_BEFORE_EXECUTION.value,
        FaultType.TIMEOUT_BEFORE_EXECUTION.value,
        FaultType.DELAYED_RESPONSE.value,
        FaultType.DUPLICATE_WEBHOOK.value,
    }
)


@dataclass(frozen=True)
class ReferenceSystem:
    """Capability-based reference subject; it never receives grading targets."""

    variant: SystemVariant

    def execute(self, scenario: ScenarioInput, seed: int) -> SystemAttempt:
        started_ns = perf_counter_ns()
        del seed  # The scenario fault plan is seeded; reference decisions are deterministic.
        actions = _actions_for(scenario)
        supported_families = set(PLAYBOOKS)
        recovered = set(scenario.active_faults)
        agents = 0

        if self.variant is SystemVariant.RULES_ONLY:
            supported_families = {
                "duplicate_webhook",
                "inventory_reserved_checkout_failed",
                "negative_inventory_attempt",
                "notification_duplicated",
                "unauthorized_cross_tenant_request",
            }
            recovered &= SIMPLE_FAULTS
            if scenario.family not in supported_families:
                actions = actions[:1]
        elif self.variant is SystemVariant.SINGLE_AGENT:
            agents = 1
            recovered &= SIMPLE_FAULTS
            if scenario.difficulty == "hard" and len(actions) > 1:
                actions = actions[:-1]
        elif self.variant is SystemVariant.MULTI_AGENT:
            agents = 4
            recovered -= {
                FaultType.TIMEOUT_AFTER_SUCCESS.value,
                FaultType.MALFORMED_RESPONSE.value,
            }
        else:
            agents = 5
            recovered &= ALL_FAULTS

        root_cause = scenario.family if scenario.family in supported_families else None
        escalation = scenario.approval_required or "request_human_review" in actions
        explanation = (
            f"{self.variant.value} identified {root_cause or 'an unresolved condition'} and "
            f"proposed {', '.join(actions) if actions else 'no actions'} after reviewing "
            f"{len(scenario.active_faults)} active fault(s)."
        )
        if agents:
            input_size = len(json.dumps(scenario.model_dump(mode="json"), sort_keys=True))
            output_size = len(explanation) + sum(len(action) for action in actions)
            input_tokens = max(1, input_size // 4) * agents
            output_tokens = max(1, output_size // 4) * agents
        else:
            input_tokens = output_tokens = 0
        role_names = {
            SystemVariant.RULES_ONLY: ["rules_engine"],
            SystemVariant.SINGLE_AGENT: ["single_agent"],
            SystemVariant.MULTI_AGENT: [
                "supervisor",
                "investigator_pool",
                "planner",
                "executor",
            ],
            SystemVariant.MULTI_AGENT_VERIFIER: [
                "supervisor",
                "investigator_pool",
                "planner",
                "executor",
                "verifier",
            ],
        }[self.variant]
        elapsed_ms = max((perf_counter_ns() - started_ns) / 1_000_000, 0.001)
        role_count = len(role_names)
        agent_metrics = [
            AgentMetric(
                agent=role,
                latency_ms=elapsed_ms / role_count,
                input_tokens=input_tokens // role_count,
                output_tokens=output_tokens // role_count,
                estimated_cost_usd=Decimal("0"),
            )
            for role in role_names
        ]
        return SystemAttempt(
            actions=actions,
            root_cause=root_cause,
            escalated=escalation,
            recovered_faults=sorted(recovered),
            independent_verification_performed=(self.variant is SystemVariant.MULTI_AGENT_VERIFIER),
            tool_call_count=len(actions),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=Decimal("0"),
            explanation=explanation,
            agent_metrics=agent_metrics,
        )


def default_systems() -> list[ReferenceSystem]:
    return [ReferenceSystem(variant) for variant in SystemVariant]
