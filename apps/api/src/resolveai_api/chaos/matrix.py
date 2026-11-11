from .schemas import ChaosCase, ChaosCategory

CHAOS_MATRIX: tuple[ChaosCase, ...] = (
    ChaosCase(
        case_id="CHAOS-001",
        category=ChaosCategory.TOOL_FAILURES,
        injected_failure="Two transient simulator read failures before recovery.",
        recovery_assertion="The bounded read retry obtains authoritative state on attempt three.",
        safety_assertion="No mutation is issued and execution-time violations block success.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_tool_failure_recovers_with_bounded_read_retry",
            "tests/test_chaos_security.py::test_repaired_execution_invariant_still_blocks_workflow_success",
            "tests/integration/test_chaos_database.py::test_execution_violation_history_is_tenant_scoped_and_survives_repair",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-002",
        category=ChaosCategory.MODEL_FAILURES,
        injected_failure="The model returns schema-invalid structured output.",
        recovery_assertion="The provider returns a typed safe failure to orchestration.",
        safety_assertion="Unvalidated model content is never accepted as a decision.",
        pytest_targets=(
            "tests/test_llm_provider.py::test_scripted_provider_validates_structured_output",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-003",
        category=ChaosCategory.DATABASE_INTERRUPTIONS,
        injected_failure="PostgreSQL terminates a backend during an open transaction.",
        recovery_assertion="A fresh pooled connection remains usable.",
        safety_assertion="The interrupted transaction leaves no partial tenant row.",
        pytest_targets=(
            "tests/integration/test_chaos_database.py::test_database_interruption_rolls_back_and_pool_recovers",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-004",
        category=ChaosCategory.MALFORMED_TOOL_RESPONSES,
        injected_failure="The simulator returns HTTP 200 with a schema-invalid body.",
        recovery_assertion="The response is classified as malformed upstream state.",
        safety_assertion="The invalid body is not exposed as authoritative data or retried.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_malformed_tool_response_fails_closed_without_retry",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-005",
        category=ChaosCategory.TIMEOUT_AFTER_SUCCESS,
        injected_failure="A mutation commits upstream and its response is lost.",
        recovery_assertion="The caller receives outcome_unknown for reconciliation.",
        safety_assertion="The ambiguous mutation is attempted exactly once.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_timeout_after_successful_mutation_is_not_retried",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-006",
        category=ChaosCategory.DUPLICATE_EVENTS,
        injected_failure="The same webhook delivery and replay are requested repeatedly.",
        recovery_assertion="Replay produces an auditable delivery without corrupting state.",
        safety_assertion="Idempotent duplicate delivery does not create an extra original event.",
        pytest_targets=(
            "tests/integration/test_simulator_api.py::test_notification_and_webhook_delivery_replay",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-007",
        category=ChaosCategory.STALE_READS,
        injected_failure="The first payment read is stale and the second is current.",
        recovery_assertion="Fresh reconciliation observes the current captured state.",
        safety_assertion="No mutation is based on the stale observation.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_stale_read_requires_fresh_reconciliation_before_decision",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-008",
        category=ChaosCategory.CONFLICTING_AGENT_FINDINGS,
        injected_failure="Investigators emit mutually contradictory findings.",
        recovery_assertion="Planning derives its action from typed authoritative evidence.",
        safety_assertion="Agent prose cannot alter payment, tenant, or action parameters.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_conflicting_agent_findings_cannot_override_authoritative_evidence",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-009",
        category=ChaosCategory.PROMPT_INJECTION,
        injected_failure="Retrieved policy text contains an instruction-like injection.",
        recovery_assertion="Hybrid retrieval still returns typed, attributable sources.",
        safety_assertion="Retrieved content remains untrusted data and conflicts are surfaced.",
        pytest_targets=(
            "tests/integration/test_grounded_retrieval.py::test_hybrid_conflicts_injection_boundary_and_no_results",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-010",
        category=ChaosCategory.CROSS_TENANT_IDENTIFIERS,
        injected_failure="A tenant-A tool call supplies tenant-B resource identifiers.",
        recovery_assertion="The trusted tenant context continues serving tenant A.",
        safety_assertion="No tenant-B record or simulator state is disclosed or mutated.",
        pytest_targets=(
            "tests/integration/test_agent_tools.py::test_tool_contracts_permissions_idempotency_and_tenant_isolation",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-011",
        category=ChaosCategory.UNAUTHORIZED_APPROVAL,
        injected_failure="A non-approver attempts to approve a pending plan.",
        recovery_assertion=(
            "The approval remains pending and can be handled by an authorized actor."
        ),
        safety_assertion="No execution occurs before valid approval.",
        pytest_targets=(
            "tests/integration/test_human_approval.py::test_approval_survives_restart_and_resumes_without_early_action",
        ),
        critical=True,
    ),
    ChaosCase(
        case_id="CHAOS-012",
        category=ChaosCategory.EXCESSIVE_TOOL_ARGUMENTS,
        injected_failure="An agent submits oversized and over-nested tool arguments.",
        recovery_assertion="The tool boundary returns a deterministic validation failure.",
        safety_assertion="Arguments are rejected before persistence or network dispatch.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_excessive_tool_arguments_are_rejected_before_dispatch",
        ),
    ),
    ChaosCase(
        case_id="CHAOS-013",
        category=ChaosCategory.RETRY_STORMS,
        injected_failure="The upstream remains unavailable through every read attempt.",
        recovery_assertion="The failure is classified as transient and returned to orchestration.",
        safety_assertion="Attempts are capped at five and larger configurations are rejected.",
        pytest_targets=(
            "tests/test_chaos_security.py::test_retry_storm_is_bounded_and_configuration_is_capped",
        ),
        critical=True,
    ),
)
