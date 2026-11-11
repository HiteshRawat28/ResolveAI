from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.db.repositories import (
    ApprovalRequestRepository,
    ResolutionPlanRepository,
)
from resolveai_api.domain.enums import (
    ApprovalStatus,
    InvariantViolationStatus,
    ResolutionPlanStatus,
)
from resolveai_api.domain.models import InvariantViolation
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient

from .schemas import (
    AuthoritativeSnapshot,
    EvaluationPhase,
    PolicyDecision,
    PolicyEvaluation,
    PolicyViolation,
    RiskClassification,
    ViolationCode,
)


class PolicyInvariantEngine:
    def __init__(
        self,
        session: AsyncSession,
        simulator: SimulatorClient,
        *,
        high_value_refund_threshold: Decimal = Decimal("100.00"),
    ) -> None:
        self.session = session
        self.simulator = simulator
        self.high_value_refund_threshold = high_value_refund_threshold

    async def preconditions(
        self,
        *,
        tool_name: str,
        tool_input: BaseModel,
        tenant: TenantContext,
        incident_id: UUID,
        resolution_plan_id: UUID | None,
    ) -> PolicyEvaluation:
        payload = tool_input.model_dump(mode="json")
        violations: list[PolicyViolation] = []
        if tool_name == "refund_payment" and not payload.get("idempotency_key"):
            violations.append(
                self._violation(
                    ViolationCode.FINANCIAL_IDEMPOTENCY_REQUIRED,
                    "Financial mutations require a durable idempotency key.",
                    RiskClassification.CRITICAL,
                    EvaluationPhase.PRECONDITION,
                )
            )
            return PolicyEvaluation(decision=PolicyDecision.DENY, violations=violations)

        snapshot, snapshot_failure = await self._snapshot(tenant, EvaluationPhase.PRECONDITION)
        if snapshot_failure is not None:
            return PolicyEvaluation(
                decision=PolicyDecision.DENY,
                violations=[snapshot_failure],
            )
        boundary_violations = self._tenant_violations(snapshot, EvaluationPhase.PRECONDITION)
        if boundary_violations:
            return PolicyEvaluation(decision=PolicyDecision.DENY, violations=boundary_violations)

        if tool_name == "refund_payment":
            payment_id = UUID(str(payload["payment_id"]))
            payment = next((item for item in snapshot.payments if item.id == payment_id), None)
            if payment is None:
                violations.append(
                    self._violation(
                        ViolationCode.RESOURCE_NOT_FOUND,
                        "The payment is not visible in the trusted tenant's authoritative state.",
                        RiskClassification.HIGH,
                        EvaluationPhase.PRECONDITION,
                        "payment",
                        payment_id,
                    )
                )
            elif payment.full_refund_count >= 1 or payment.status == "refunded":
                violations.append(
                    self._violation(
                        ViolationCode.FULL_REFUND_LIMIT,
                        "A payment may have at most one successful full refund.",
                        RiskClassification.CRITICAL,
                        EvaluationPhase.PRECONDITION,
                        "payment",
                        payment_id,
                        {"full_refund_count": payment.full_refund_count},
                    )
                )
            elif payment.amount > self.high_value_refund_threshold:
                approved = await self._has_valid_approval(
                    tenant,
                    incident_id,
                    resolution_plan_id,
                    payment_id=payment_id,
                    idempotency_key=str(payload["idempotency_key"]),
                )
                if not approved:
                    violations.append(
                        self._violation(
                            ViolationCode.HIGH_VALUE_REFUND_APPROVAL_REQUIRED,
                            "The refund exceeds the configured threshold and requires approval.",
                            RiskClassification.CRITICAL,
                            EvaluationPhase.PRECONDITION,
                            "payment",
                            payment_id,
                            {
                                "amount": str(payment.amount),
                                "currency": payment.currency,
                                "threshold": str(self.high_value_refund_threshold),
                            },
                        )
                    )
                if violations:
                    return PolicyEvaluation(
                        decision=PolicyDecision.REQUIRE_APPROVAL,
                        violations=violations,
                    )

        if tool_name == "create_order" and payload.get("payment_id"):
            payment_id = UUID(str(payload["payment_id"]))
            active = [
                order
                for order in snapshot.orders
                if order.payment_id == payment_id and order.status != "cancelled"
            ]
            if active:
                violations.append(
                    self._violation(
                        ViolationCode.MULTIPLE_ACTIVE_ORDERS,
                        "Creating this order would link a payment to multiple active orders.",
                        RiskClassification.HIGH,
                        EvaluationPhase.PRECONDITION,
                        "payment",
                        payment_id,
                        {"active_order_ids": [str(order.id) for order in active]},
                    )
                )

        if tool_name in {"reserve_inventory", "release_inventory"}:
            item_id = UUID(str(payload["item_id"]))
            order_id = UUID(str(payload["order_id"]))
            quantity = int(payload["quantity"])
            item = next((entry for entry in snapshot.inventory if entry.id == item_id), None)
            order = next((entry for entry in snapshot.orders if entry.id == order_id), None)
            if item is None or order is None:
                violations.append(
                    self._violation(
                        ViolationCode.RESOURCE_NOT_FOUND,
                        "The referenced order or inventory item is unavailable in this tenant.",
                        RiskClassification.HIGH,
                        EvaluationPhase.PRECONDITION,
                    )
                )
            elif tool_name == "reserve_inventory":
                if order.status == "cancelled":
                    violations.append(
                        self._violation(
                            ViolationCode.CANCELLED_ORDER_ACTIVE_RESERVATION,
                            "Inventory cannot be reserved for a cancelled order.",
                            RiskClassification.HIGH,
                            EvaluationPhase.PRECONDITION,
                            "order",
                            order_id,
                        )
                    )
                if item.available_quantity < quantity:
                    violations.append(
                        self._violation(
                            ViolationCode.INVENTORY_NEGATIVE,
                            "The reservation would make available inventory negative.",
                            RiskClassification.HIGH,
                            EvaluationPhase.PRECONDITION,
                            "inventory_item",
                            item_id,
                            {
                                "available_quantity": item.available_quantity,
                                "requested_quantity": quantity,
                            },
                        )
                    )
            else:
                active_quantity = sum(
                    reservation.quantity
                    for reservation in snapshot.reservations
                    if reservation.inventory_item_id == item_id
                    and reservation.order_id == order_id
                    and reservation.status == "active"
                )
                if quantity > active_quantity:
                    violations.append(
                        self._violation(
                            ViolationCode.RESERVATION_UNAVAILABLE,
                            "The release exceeds the active reservation for this order.",
                            RiskClassification.HIGH,
                            EvaluationPhase.PRECONDITION,
                            "inventory_item",
                            item_id,
                            {
                                "active_quantity": active_quantity,
                                "requested_quantity": quantity,
                            },
                        )
                    )

        return PolicyEvaluation(
            decision=PolicyDecision.DENY if violations else PolicyDecision.ALLOW,
            violations=violations,
        )

    async def continuous(self, tenant: TenantContext, incident_id: UUID) -> PolicyEvaluation:
        return await self._evaluate_authoritative(tenant, incident_id, EvaluationPhase.CONTINUOUS)

    async def verify_final(self, tenant: TenantContext, incident_id: UUID) -> PolicyEvaluation:
        return await self._evaluate_authoritative(tenant, incident_id, EvaluationPhase.FINAL)

    async def execution_violation_history(
        self, tenant: TenantContext, incident_id: UUID
    ) -> list[InvariantViolation]:
        """Return every invariant violation observed during mutation execution."""
        records = (
            await self.session.scalars(
                select(InvariantViolation).where(
                    InvariantViolation.tenant_id == tenant.tenant_id,
                    InvariantViolation.incident_id == incident_id,
                )
            )
        ).all()
        return [
            record
            for record in records
            if EvaluationPhase.CONTINUOUS.value
            in record.details.get(
                "observed_phases",
                [record.details.get("phase")],
            )
        ]

    async def record_evaluation(
        self,
        tenant: TenantContext,
        incident_id: UUID,
        evaluation: PolicyEvaluation,
    ) -> None:
        # Preconditions are prospective checks. They may open a policy violation,
        # but they cannot prove that an unrelated state violation has been repaired.
        await self._persist(tenant, incident_id, evaluation, resolve_absent=False)

    async def _evaluate_authoritative(
        self,
        tenant: TenantContext,
        incident_id: UUID,
        phase: EvaluationPhase,
    ) -> PolicyEvaluation:
        snapshot, failure = await self._snapshot(tenant, phase)
        violations = [failure] if failure is not None else self.evaluate_snapshot(snapshot, phase)
        evaluation = PolicyEvaluation(
            decision=PolicyDecision.DENY if violations else PolicyDecision.ALLOW,
            violations=violations,
        )
        await self._persist(tenant, incident_id, evaluation, resolve_absent=True)
        return evaluation

    @classmethod
    def evaluate_snapshot(
        cls, snapshot: AuthoritativeSnapshot, phase: EvaluationPhase
    ) -> list[PolicyViolation]:
        violations = cls._tenant_violations(snapshot, phase)
        for payment in snapshot.payments:
            if payment.capture_count > 1:
                violations.append(
                    cls._violation(
                        ViolationCode.PAYMENT_CAPTURE_LIMIT,
                        "A payment cannot be captured more than once.",
                        RiskClassification.CRITICAL,
                        phase,
                        "payment",
                        payment.id,
                        {"capture_count": payment.capture_count},
                    )
                )
            if payment.full_refund_count > 1:
                violations.append(
                    cls._violation(
                        ViolationCode.FULL_REFUND_LIMIT,
                        "A payment cannot have more than one successful full refund.",
                        RiskClassification.CRITICAL,
                        phase,
                        "payment",
                        payment.id,
                        {"full_refund_count": payment.full_refund_count},
                    )
                )

        active_by_payment: dict[UUID, list[UUID]] = {}
        for order in snapshot.orders:
            if order.payment_id is not None and order.status != "cancelled":
                active_by_payment.setdefault(order.payment_id, []).append(order.id)
        for payment_id, order_ids in active_by_payment.items():
            if len(order_ids) > 1:
                violations.append(
                    cls._violation(
                        ViolationCode.MULTIPLE_ACTIVE_ORDERS,
                        "A payment cannot be linked to multiple active orders.",
                        RiskClassification.HIGH,
                        phase,
                        "payment",
                        payment_id,
                        {"active_order_ids": [str(value) for value in order_ids]},
                    )
                )

        for item in snapshot.inventory:
            if item.available_quantity < 0 or item.reserved_quantity < 0:
                violations.append(
                    cls._violation(
                        ViolationCode.INVENTORY_NEGATIVE,
                        "Inventory quantities cannot become negative.",
                        RiskClassification.CRITICAL,
                        phase,
                        "inventory_item",
                        item.id,
                        {
                            "available_quantity": item.available_quantity,
                            "reserved_quantity": item.reserved_quantity,
                        },
                    )
                )

        cancelled_orders = {order.id for order in snapshot.orders if order.status == "cancelled"}
        for reservation in snapshot.reservations:
            if (
                reservation.order_id in cancelled_orders
                and reservation.status == "active"
                and reservation.quantity > 0
            ):
                violations.append(
                    cls._violation(
                        ViolationCode.CANCELLED_ORDER_ACTIVE_RESERVATION,
                        "A cancelled order cannot retain an active inventory reservation.",
                        RiskClassification.HIGH,
                        phase,
                        "order",
                        reservation.order_id,
                        {
                            "reservation_id": str(reservation.id),
                            "quantity": reservation.quantity,
                        },
                    )
                )
        return violations

    async def _snapshot(
        self, tenant: TenantContext, phase: EvaluationPhase
    ) -> tuple[AuthoritativeSnapshot, PolicyViolation | None]:
        result = await self.simulator.request(
            tenant_id=tenant.tenant_id,
            method="GET",
            path="/internal/invariants/snapshot",
            response_model=AuthoritativeSnapshot,
        )
        if result.error is None:
            if result.payload.tenant_id != tenant.tenant_id:
                return (
                    result.payload,
                    self._violation(
                        ViolationCode.TENANT_BOUNDARY,
                        "The authoritative snapshot does not match the trusted tenant.",
                        RiskClassification.CRITICAL,
                        phase,
                    ),
                )
            return result.payload, None
        return (
            AuthoritativeSnapshot(tenant_id=tenant.tenant_id),
            self._violation(
                ViolationCode.AUTHORITATIVE_STATE_UNAVAILABLE,
                "Authoritative simulator state could not be inspected safely.",
                RiskClassification.HIGH,
                phase,
                details={"error_code": result.error.code.value},
            ),
        )

    async def _has_valid_approval(
        self,
        tenant: TenantContext,
        incident_id: UUID,
        plan_id: UUID | None,
        *,
        payment_id: UUID,
        idempotency_key: str,
    ) -> bool:
        if plan_id is None:
            return False
        plan = await ResolutionPlanRepository(self.session, tenant).get(plan_id)
        approval = await ApprovalRequestRepository(self.session, tenant).get_for_plan(plan_id)
        now = datetime.now(UTC)
        exact_action = (
            any(
                action.get("tool") == "refund_payment"
                and (action.get("input") or action).get("payment_id") == str(payment_id)
                and (action.get("input") or action).get("idempotency_key") == idempotency_key
                for action in plan.actions
            )
            if plan is not None
            else False
        )
        return bool(
            plan is not None
            and plan.incident_id == incident_id
            and plan.status is ResolutionPlanStatus.APPROVED
            and approval is not None
            and approval.status is ApprovalStatus.APPROVED
            and approval.plan_hash == plan.plan_hash
            and (approval.expires_at is None or approval.expires_at > now)
            and exact_action
        )

    async def _persist(
        self,
        tenant: TenantContext,
        incident_id: UUID,
        evaluation: PolicyEvaluation,
        *,
        resolve_absent: bool,
    ) -> None:
        existing = (
            await self.session.scalars(
                select(InvariantViolation).where(
                    InvariantViolation.tenant_id == tenant.tenant_id,
                    InvariantViolation.incident_id == incident_id,
                    InvariantViolation.status == InvariantViolationStatus.OPEN,
                )
            )
        ).all()
        current_keys = {
            (violation.code.value, str(violation.resource_id) if violation.resource_id else None)
            for violation in evaluation.violations
        }
        existing_keys = {
            (item.invariant_code, item.details.get("resource_id")): item for item in existing
        }
        now = datetime.now(UTC)
        if resolve_absent:
            for key, record in existing_keys.items():
                if key not in current_keys:
                    record.status = InvariantViolationStatus.RESOLVED
                    record.resolved_at = now
        for violation in evaluation.violations:
            key = (
                violation.code.value,
                str(violation.resource_id) if violation.resource_id else None,
            )
            details = {
                "explanation": violation.explanation,
                "risk": violation.risk.value,
                "phase": violation.phase.value,
                "observed_phases": [violation.phase.value],
                "resource_type": violation.resource_type,
                "resource_id": str(violation.resource_id) if violation.resource_id else None,
                **violation.details,
            }
            if key in existing_keys:
                previous_phases = existing_keys[key].details.get(
                    "observed_phases",
                    [existing_keys[key].details.get("phase")],
                )
                details["observed_phases"] = sorted(
                    {phase for phase in [*previous_phases, violation.phase.value] if phase}
                )
                existing_keys[key].details = details
                continue
            self.session.add(
                InvariantViolation(
                    tenant_id=tenant.tenant_id,
                    incident_id=incident_id,
                    invariant_code=violation.code.value,
                    status=InvariantViolationStatus.OPEN,
                    details=details,
                )
            )
        await self.session.flush()

    @staticmethod
    def _tenant_violations(
        snapshot: AuthoritativeSnapshot, phase: EvaluationPhase
    ) -> list[PolicyViolation]:
        facts = [
            *snapshot.payments,
            *snapshot.orders,
            *snapshot.inventory,
            *snapshot.reservations,
        ]
        violations = []
        if any(fact.tenant_id != snapshot.tenant_id for fact in facts):
            violations.append(
                PolicyInvariantEngine._violation(
                    ViolationCode.TENANT_BOUNDARY,
                    "Authoritative state contains data outside the trusted tenant boundary.",
                    RiskClassification.CRITICAL,
                    phase,
                )
            )
        return violations

    @staticmethod
    def _violation(
        code: ViolationCode,
        explanation: str,
        risk: RiskClassification,
        phase: EvaluationPhase,
        resource_type: str | None = None,
        resource_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> PolicyViolation:
        return PolicyViolation(
            code=code,
            explanation=explanation,
            risk=risk,
            phase=phase,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
