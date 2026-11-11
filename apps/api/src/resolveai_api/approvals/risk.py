from collections.abc import Sequence
from typing import Any

from resolveai_api.policy.schemas import PolicyDecision

DESTRUCTIVE_TOOLS = {"refund_payment", "cancel_order", "release_inventory"}


def approval_risks(
    *,
    actions: Sequence[dict[str, Any]],
    root_causes: Sequence[Any],
    evidence_ids: set[str],
    policy_decisions: Sequence[Any],
    confidence_threshold: float,
) -> list[dict[str, Any]]:
    """Return stable, machine-readable reasons that require human approval."""
    risks: list[dict[str, Any]] = []
    high_value_action_indices = {
        item.action_index
        for item in policy_decisions
        if any(
            str(getattr(violation.code, "value", violation.code))
            == "HIGH_VALUE_REFUND_APPROVAL_REQUIRED"
            for violation in item.violations
        )
    }
    for index, action in enumerate(actions):
        tool = str(action.get("tool", ""))
        payload = action.get("input") if isinstance(action.get("input"), dict) else action
        if tool in DESTRUCTIVE_TOOLS:
            risks.append(
                {
                    "code": "DESTRUCTIVE_ACTION",
                    "action_index": index,
                    "explanation": f"{tool} changes or reverses existing business state.",
                }
            )
        if tool == "refund_payment" and (
            index in high_value_action_indices or bool(payload.get("high_value"))
        ):
            risks.append(
                {
                    "code": "HIGH_VALUE_REFUND",
                    "action_index": index,
                    "explanation": "The refund is classified as high value by policy.",
                }
            )

    confidences = [float(item.confidence) for item in root_causes]
    if not confidences or max(confidences) < confidence_threshold:
        risks.append(
            {
                "code": "LOW_CONFIDENCE_PLAN",
                "explanation": (
                    "The strongest root-cause confidence is below the approval threshold."
                ),
                "confidence": max(confidences) if confidences else None,
                "threshold": confidence_threshold,
            }
        )

    referenced = {evidence_id for item in root_causes for evidence_id in item.evidence_ids}
    missing = sorted(referenced - evidence_ids)
    if not referenced or missing:
        risks.append(
            {
                "code": "INCOMPLETE_EVIDENCE",
                "explanation": "The plan lacks complete, resolvable evidence references.",
                "missing_evidence_ids": missing,
            }
        )

    if any(item.decision is PolicyDecision.REQUIRE_APPROVAL for item in policy_decisions):
        risks.append(
            {
                "code": "POLICY_EXCEPTION",
                "explanation": "A deterministic policy rule requires a human exception decision.",
            }
        )
    return risks
