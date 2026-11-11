from types import SimpleNamespace

from resolveai_api.approvals.risk import approval_risks
from resolveai_api.policy.schemas import PolicyDecision, ViolationCode


def test_risk_assessment_covers_all_human_approval_reasons() -> None:
    risks = approval_risks(
        actions=[
            {
                "tool": "refund_payment",
                "input": {"amount": None, "high_value": True},
            }
        ],
        root_causes=[SimpleNamespace(confidence=0.4, evidence_ids=["missing-evidence"])],
        evidence_ids={"observed-evidence"},
        policy_decisions=[
            SimpleNamespace(
                action_index=0,
                decision=PolicyDecision.REQUIRE_APPROVAL,
                violations=[
                    SimpleNamespace(code=ViolationCode.HIGH_VALUE_REFUND_APPROVAL_REQUIRED)
                ],
            )
        ],
        confidence_threshold=0.85,
    )

    assert {item["code"] for item in risks} == {
        "HIGH_VALUE_REFUND",
        "DESTRUCTIVE_ACTION",
        "LOW_CONFIDENCE_PLAN",
        "INCOMPLETE_EVIDENCE",
        "POLICY_EXCEPTION",
    }
