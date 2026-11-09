from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st
from resolveai_api.domain.enums import UserRole
from resolveai_api.policy.engine import PolicyInvariantEngine
from resolveai_api.policy.schemas import (
    AuthoritativeSnapshot,
    EvaluationPhase,
    InventoryFact,
    OrderFact,
    PaymentFact,
    ReservationFact,
    ViolationCode,
)
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorResult

TENANT = UUID("00000000-0000-4000-8000-000000000001")
OTHER_TENANT = UUID("00000000-0000-4000-8000-000000000002")


def codes(snapshot: AuthoritativeSnapshot) -> set[ViolationCode]:
    return {
        violation.code
        for violation in PolicyInvariantEngine.evaluate_snapshot(snapshot, EvaluationPhase.FINAL)
    }


def test_all_authoritative_invariants_have_typed_explanations_and_risk() -> None:
    payment_id = uuid4()
    cancelled_order_id = uuid4()
    snapshot = AuthoritativeSnapshot(
        tenant_id=TENANT,
        payments=[
            PaymentFact(
                tenant_id=TENANT,
                id=payment_id,
                status="refunded",
                amount="20.00",
                currency="USD",
                capture_count=2,
                full_refund_count=2,
            )
        ],
        orders=[
            OrderFact(
                tenant_id=TENANT,
                id=uuid4(),
                payment_id=payment_id,
                status="created",
            ),
            OrderFact(
                tenant_id=TENANT,
                id=uuid4(),
                payment_id=payment_id,
                status="created",
            ),
            OrderFact(
                tenant_id=TENANT,
                id=cancelled_order_id,
                payment_id=None,
                status="cancelled",
            ),
        ],
        inventory=[
            InventoryFact(
                tenant_id=TENANT,
                id=uuid4(),
                available_quantity=-1,
                reserved_quantity=0,
            )
        ],
        reservations=[
            ReservationFact(
                tenant_id=TENANT,
                id=uuid4(),
                inventory_item_id=uuid4(),
                order_id=cancelled_order_id,
                quantity=1,
                status="active",
            ),
            ReservationFact(
                tenant_id=OTHER_TENANT,
                id=uuid4(),
                inventory_item_id=uuid4(),
                order_id=uuid4(),
                quantity=1,
                status="active",
            ),
        ],
    )

    violations = PolicyInvariantEngine.evaluate_snapshot(snapshot, EvaluationPhase.FINAL)

    assert {violation.code for violation in violations} == {
        ViolationCode.PAYMENT_CAPTURE_LIMIT,
        ViolationCode.FULL_REFUND_LIMIT,
        ViolationCode.MULTIPLE_ACTIVE_ORDERS,
        ViolationCode.INVENTORY_NEGATIVE,
        ViolationCode.CANCELLED_ORDER_ACTIVE_RESERVATION,
        ViolationCode.TENANT_BOUNDARY,
    }
    assert all(violation.explanation for violation in violations)
    assert all(violation.risk.value in {"high", "critical"} for violation in violations)
    assert all(violation.phase is EvaluationPhase.FINAL for violation in violations)


@pytest.mark.asyncio
async def test_snapshot_tenant_mismatch_fails_closed() -> None:
    simulator = AsyncMock()
    simulator.request.return_value = SimulatorResult(
        payload=AuthoritativeSnapshot(tenant_id=OTHER_TENANT),
        error=None,
        attempts=1,
    )
    engine = PolicyInvariantEngine(None, simulator)  # type: ignore[arg-type]
    trusted = TenantContext(tenant_id=TENANT, actor_id=uuid4(), role=UserRole.OPERATOR)

    _snapshot, violation = await engine._snapshot(trusted, EvaluationPhase.FINAL)

    assert violation is not None
    assert violation.code is ViolationCode.TENANT_BOUNDARY
    assert violation.phase is EvaluationPhase.FINAL


@given(
    available=st.integers(min_value=-1_000, max_value=1_000),
    reserved=st.integers(min_value=-1_000, max_value=1_000),
)
def test_inventory_negative_property(available: int, reserved: int) -> None:
    snapshot = AuthoritativeSnapshot(
        tenant_id=TENANT,
        inventory=[
            InventoryFact(
                tenant_id=TENANT,
                id=uuid4(),
                available_quantity=available,
                reserved_quantity=reserved,
            )
        ],
    )
    assert (ViolationCode.INVENTORY_NEGATIVE in codes(snapshot)) is (available < 0 or reserved < 0)


@given(active_orders=st.integers(min_value=0, max_value=20))
def test_single_active_order_property(active_orders: int) -> None:
    payment_id = uuid4()
    snapshot = AuthoritativeSnapshot(
        tenant_id=TENANT,
        orders=[
            OrderFact(
                tenant_id=TENANT,
                id=uuid4(),
                payment_id=payment_id,
                status="created",
            )
            for _ in range(active_orders)
        ],
    )
    assert (ViolationCode.MULTIPLE_ACTIVE_ORDERS in codes(snapshot)) is (active_orders > 1)


@given(captures=st.integers(min_value=0, max_value=20), refunds=st.integers(0, 20))
def test_payment_count_properties(captures: int, refunds: int) -> None:
    snapshot = AuthoritativeSnapshot(
        tenant_id=TENANT,
        payments=[
            PaymentFact(
                tenant_id=TENANT,
                id=uuid4(),
                status="captured",
                amount="1.00",
                currency="USD",
                capture_count=captures,
                full_refund_count=refunds,
            )
        ],
    )
    found = codes(snapshot)
    assert (ViolationCode.PAYMENT_CAPTURE_LIMIT in found) is (captures > 1)
    assert (ViolationCode.FULL_REFUND_LIMIT in found) is (refunds > 1)
