# Simulator Internal API

## Status

The deterministic simulator API, 22-definition evaluation catalog, and first authoritative versioned fault scenario are **Implemented**. The endpoints below are described by the generated OpenAPI document at `http://localhost:8001/openapi.json` and the interactive documentation at `http://localhost:8001/docs`.

## Authentication and Tenant Context

Every `/internal/*` endpoint requires `Authorization: Bearer <internal-token>`. Configuration maps each token to exactly one principal and tenant UUID. Tenant IDs are never accepted in paths, query parameters, or request bodies.

Local synthetic credentials are configured through `SIMULATOR_INTERNAL_API_KEYS`. The defaults in `.env.example` are development-only and must not be reused outside local environments.

Missing or invalid credentials return `401`. A valid credential querying an identifier owned by another tenant receives the same `404` response as an unknown identifier.

## Mutation Contract

Every `POST` endpoint requires an `Idempotency-Key` header of 8–200 characters.

- The key is scoped by trusted tenant context.
- The canonical JSON request fingerprint, operation, tenant, resource, and complete response are stored durably.
- Retrying the same operation and payload returns the stored response without repeating the effect or adding another audit event.
- Reusing a key for another operation or payload returns `409 idempotency_conflict`.
- Same-key requests are serialized with a PostgreSQL transaction advisory lock.
- Each completed mutation writes one immutable `simulator_audit_events` row in the same transaction as the domain change and idempotency record.

Invalid transitions return `409 invalid_transition`. Validation failures return `422`. Rejected requests do not change domain state and therefore do not create a completed-mutation audit event.

## Endpoints

| Method | Path | Operation |
| --- | --- | --- |
| `POST` | `/internal/payments/capture` | Capture a payment |
| `GET` | `/internal/payments/{payment_id}` | Query a payment |
| `POST` | `/internal/payments/{payment_id}/refund` | Fully refund a captured payment |
| `POST` | `/internal/orders` | Create an order |
| `GET` | `/internal/orders/by-payment/{payment_id}` | Find tenant-owned orders linked to a payment |
| `GET` | `/internal/orders/{order_id}` | Query an order |
| `POST` | `/internal/orders/{order_id}/cancel` | Cancel a created order |
| `GET` | `/internal/inventory/{item_id}` | Query inventory quantities |
| `POST` | `/internal/inventory/{item_id}/reserve` | Move available quantity to reserved |
| `POST` | `/internal/inventory/{item_id}/release` | Move reserved quantity to available |
| `GET` | `/internal/invariants/snapshot` | Read tenant-scoped authoritative policy facts |
| `POST` | `/internal/notifications` | Record a sent synthetic notification |
| `GET` | `/internal/notifications/{notification_id}` | Query a notification |
| `POST` | `/internal/webhooks/deliver` | Record a synthetic webhook delivery |
| `GET` | `/internal/webhooks/{delivery_id}` | Query a webhook delivery |
| `POST` | `/internal/webhooks/{delivery_id}/replay` | Record one replay attempt |
| `GET` | `/internal/scenarios` | List the latest version of each packaged scenario |
| `GET` | `/internal/scenarios/{scenario_id}` | Load and validate the latest scenario definition |
| `POST` | `/internal/scenarios/{scenario_id}/start` | Start a seeded scenario run |
| `GET` | `/internal/scenarios/runs/{run_id}` | Inspect a tenant-owned scenario run |
| `POST` | `/internal/scenarios/runs/{run_id}/reset` | Reset resources owned by a scenario run |

Webhook destinations must use the inert `simulator://` scheme. The current implementation records delivery deterministically and performs no network request.

## Scenario Contract

Scenario definitions are packaged, versioned YAML files validated by strict Pydantic schemas. Each definition declares its family, easy/medium/hard difficulty, execution mode, initial state, triggering event, injected faults, expected final state, required and forbidden actions, business invariants, approval requirements, and cost/latency/tool-call limits. Invalid or unknown fields fail loading rather than being ignored. Action and invariant duplicates, required/forbidden overlap, inconsistent approvals, empty evaluation contracts, and invalid limits also fail validation.

`POST /internal/scenarios/{scenario_id}/start` accepts `{"seed": <signed-64-bit-integer>}` and requires an idempotency key. It persists the exact definition snapshot, concrete fault plan, plan fingerprint, authoritative resource identifiers, and observed trigger outcome. The seed, scenario ID, version, operation, occurrence, and fault parameters are hashed to produce a reproducible plan without process-global random state.

The fault vocabulary is `error_before_execution`, `timeout_before_execution`, `timeout_after_success`, `malformed_response`, `delayed_response`, `duplicate_webhook`, `stale_read`, and `service_unavailable`. Each seeded decision translates to a typed execution-effect contract: whether the operation executes, the client-visible outcome, delay, duplicate count, stale-read count, unavailable-attempt count, and safe error/malformed-response classification as applicable. An operation is affected only when its explicit scenario adapter consumes that contract. The first implemented authoritative adapter applies `timeout_after_success` to `payment.capture`; the capture commits exactly once, the simulated caller observes a timeout, and no order is created.

Definitions without a complete domain adapter use explicit `declarative` mode. Their start operation persists the exact initial state, matching trigger effects, and expected evaluation target but creates no unsupported business records. This distinction prevents the catalog from overstating end-to-end implementation. See `SCENARIO_CATALOG.md` for the full 22-scenario matrix.

Reset deletes only resources explicitly owned by the tenant-scoped scenario run through the responsible domain service, then marks the run `reset`. Reset is itself idempotent and audited. A second reset under another key returns `409 invalid_transition`; another tenant receives `404` for the run identifier.

## State Rules

- Payment: `captured -> refunded`; refunded payments cannot be refunded again.
- Order: `created -> cancelled`; cancelled orders cannot be cancelled again.
- Inventory quantities remain non-negative. Reserve and release bodies include `order_id`; reserve requires a tenant-owned non-cancelled order and sufficient available quantity, while release requires a matching active per-order reservation.
- Notification send is terminal and queryable.
- Webhook delivery starts with one attempt; each idempotent replay increments the attempt count exactly once.

## Local Example

```bash
curl --fail \
  -H 'Authorization: Bearer alpha-internal-token-local-only' \
  -H 'Idempotency-Key: capture-example-1' \
  -H 'Content-Type: application/json' \
  -d '{"external_ref":"pay-example-1","customer_ref":"customer-1","amount":"25.00","currency":"USD"}' \
  http://localhost:8001/internal/payments/capture
```
