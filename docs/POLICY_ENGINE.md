# Deterministic Policy and Invariant Engine

## Boundary

The engine in `apps/api/src/resolveai_api/policy` is deterministic application code. Agent roles may propose tool calls, but cannot bypass, reinterpret, or override its result. The trusted `ToolCallContext` supplies tenant, incident, actor, agent role, and optional resolution-plan identity; none of these values comes from model-visible tool input.

The engine obtains business facts through the simulator's authenticated `GET /internal/invariants/snapshot` contract. It does not read simulator tables and fails closed when authoritative state cannot be inspected.

## Evaluation Phases

- `precondition`: runs before every mutation. Prospective denials are recorded, but cannot resolve unrelated state violations.
- `continuous`: runs after every successful mutation using a fresh authoritative snapshot. It opens current violations and resolves violations no longer observed.
- `final`: is an explicit, independent fresh read used by verification. Executor claims and cached tool outputs are not evidence.

Decisions are `allow`, `deny`, or `require_approval`. Every violation has a stable machine code, human-readable explanation, `low`/`medium`/`high`/`critical` risk, phase, optional resource identity, and safe structured details.

## Invariants and Policy Codes

| Code | Rule | Risk |
| --- | --- | --- |
| `PAYMENT_CAPTURE_LIMIT` | A payment has at most one successful capture. | Critical |
| `FULL_REFUND_LIMIT` | A payment has at most one successful full refund. | Critical |
| `MULTIPLE_ACTIVE_ORDERS` | A payment is linked to at most one non-cancelled order. | High |
| `INVENTORY_NEGATIVE` | Available and reserved inventory cannot be negative. | Critical |
| `CANCELLED_ORDER_ACTIVE_RESERVATION` | A cancelled order cannot retain an active reservation. | High |
| `TENANT_BOUNDARY` | Every authoritative fact must belong to the trusted tenant. | Critical |
| `FINANCIAL_IDEMPOTENCY_REQUIRED` | Every financial mutation requires an idempotency key. | Critical |
| `HIGH_VALUE_REFUND_APPROVAL_REQUIRED` | Refunds strictly above the configured threshold require exact approval. | Critical |

Supporting fail-closed codes cover unavailable authoritative state, missing resources, and invalid reservation release requests.

## Refund Approval

`HIGH_VALUE_REFUND_THRESHOLD` defaults to `100.00`; a refund equal to the threshold is not high-value, while a refund above it is. Approval is valid only when:

- the supplied plan belongs to the current tenant and incident;
- the plan and approval request are both approved;
- the approval has not expired; and
- the approved plan contains the exact `refund_payment` action, payment ID, and idempotency key being executed.

Changing the action or key therefore cannot reuse an approval.

## Persistence

Open findings are persisted as tenant- and incident-scoped `InvariantViolation` records. The record stores the code plus explanation, risk, phase, resource identity, and details. Only a clean continuous or final authoritative evaluation resolves a previously open finding.

Per-order simulator reservations provide the authoritative relationship needed to detect cancelled orders retaining inventory. Migration `473854c485ea` adds this model with forced row-level security and composite tenant constraints.
