from resolveai_simulator.domain.faults import (
    FaultSpec,
    FaultType,
    build_fault_plan,
    fault_effect,
    fault_plan_fingerprint,
)


def test_all_fault_types_are_seeded_and_repeatable() -> None:
    specs = [
        FaultSpec(
            type=FaultType.ERROR_BEFORE_EXECUTION,
            operation="payment.capture",
            parameters={"error_codes": ["declined", "processor_error"]},
        ),
        FaultSpec(
            type=FaultType.TIMEOUT_BEFORE_EXECUTION,
            operation="order.create",
            parameters={"timeout_ms_min": 100, "timeout_ms_max": 900},
        ),
        FaultSpec(
            type=FaultType.TIMEOUT_AFTER_SUCCESS,
            operation="payment.capture",
            parameters={"timeout_ms_min": 700, "timeout_ms_max": 1700},
        ),
        FaultSpec(type=FaultType.MALFORMED_RESPONSE, operation="payment.query"),
        FaultSpec(
            type=FaultType.DELAYED_RESPONSE,
            operation="inventory.query",
            parameters={"delay_ms_min": 10, "delay_ms_max": 300},
        ),
        FaultSpec(
            type=FaultType.DUPLICATE_WEBHOOK,
            operation="webhook.deliver",
            parameters={"copies_min": 2, "copies_max": 5},
        ),
        FaultSpec(
            type=FaultType.STALE_READ,
            operation="order.query",
            parameters={"stale_reads_min": 1, "stale_reads_max": 4},
        ),
        FaultSpec(
            type=FaultType.SERVICE_UNAVAILABLE,
            operation="notification.send",
            parameters={"attempts_min": 1, "attempts_max": 5},
        ),
    ]

    first = build_fault_plan("all_faults", 1, 424242, specs)
    repeated = build_fault_plan("all_faults", 1, 424242, specs)
    another_seed = build_fault_plan("all_faults", 1, 424243, specs)

    assert first == repeated
    assert fault_plan_fingerprint(first) == fault_plan_fingerprint(repeated)
    assert first != another_seed
    assert {decision.type for decision in first} == set(FaultType)
    assert all(decision.active for decision in first)

    effects = {decision.type: fault_effect(decision) for decision in first}
    assert effects[FaultType.ERROR_BEFORE_EXECUTION].execute_operation is False
    assert effects[FaultType.ERROR_BEFORE_EXECUTION].error_code
    assert effects[FaultType.TIMEOUT_BEFORE_EXECUTION].execute_operation is False
    assert effects[FaultType.TIMEOUT_BEFORE_EXECUTION].delay_ms > 0
    assert effects[FaultType.TIMEOUT_AFTER_SUCCESS].execute_operation is True
    assert effects[FaultType.TIMEOUT_AFTER_SUCCESS].delay_ms > 0
    assert effects[FaultType.MALFORMED_RESPONSE].malformed_variant
    assert effects[FaultType.DELAYED_RESPONSE].delay_ms > 0
    assert effects[FaultType.DUPLICATE_WEBHOOK].delivery_copies >= 2
    assert effects[FaultType.STALE_READ].stale_reads >= 1
    assert effects[FaultType.SERVICE_UNAVAILABLE].execute_operation is False
    assert effects[FaultType.SERVICE_UNAVAILABLE].unavailable_attempts >= 1


def test_inactive_fault_executes_normally() -> None:
    decision = build_fault_plan(
        "inactive",
        1,
        10,
        [
            FaultSpec(
                type=FaultType.ERROR_BEFORE_EXECUTION,
                operation="payment.capture",
                probability=0,
            )
        ],
    )[0]

    assert fault_effect(decision).model_dump() == {
        "execute_operation": True,
        "client_outcome": "success",
        "delay_ms": 0,
        "delivery_copies": 1,
        "stale_reads": 0,
        "unavailable_attempts": 0,
        "error_code": None,
        "malformed_variant": None,
    }
