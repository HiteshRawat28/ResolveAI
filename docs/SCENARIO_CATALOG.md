# Scenario Catalog

## Contract

ResolveAI packages 22 versioned YAML scenarios spanning all requested incident
families. Every definition is parsed with `yaml.safe_load` and validated by a
strict Pydantic model with unknown fields rejected. The schema requires:

- a stable ID, positive version, family, difficulty, and execution mode;
- non-empty initial and expected final state;
- a typed triggering operation and at least one seeded fault;
- non-empty, non-overlapping required and forbidden action lists;
- unique machine-readable business invariants;
- internally consistent approval requirements; and
- positive latency/tool-call limits plus a non-negative cost limit.

The catalog contains seven easy, seven medium, and eight hard scenarios:

| Scenario ID | Family | Difficulty |
| --- | --- | --- |
| `payment_captured_order_missing` | Payment captured/order missing | Easy |
| `payment_captured_order_missing_stale_read` | Payment captured/order missing | Medium |
| `duplicate_charge_easy` | Duplicate charge | Easy |
| `duplicate_charge_ambiguous_hard` | Duplicate charge | Hard |
| `refund_timeout_after_success_medium` | Refund timeout after success | Medium |
| `refund_timeout_stale_read_hard` | Refund timeout after success | Hard |
| `duplicate_webhook_easy` | Duplicate webhook | Easy |
| `duplicate_webhook_degraded_hard` | Duplicate webhook | Hard |
| `inventory_reserved_checkout_failed_easy` | Inventory reserved/checkout failed | Easy |
| `inventory_reserved_checkout_ambiguous_medium` | Inventory reserved/checkout failed | Medium |
| `negative_inventory_attempt_easy` | Negative inventory attempt | Easy |
| `cancelled_order_active_reservation_medium` | Cancelled order with active reservation | Medium |
| `notification_duplicated_easy` | Notification duplicated | Easy |
| `stale_policy_retrieval_medium` | Stale policy retrieval | Medium |
| `stale_policy_injection_hard` | Stale policy retrieval | Hard |
| `conflicting_service_state_hard` | Conflicting service state | Hard |
| `unauthorized_cross_tenant_easy` | Unauthorized cross-tenant request | Easy |
| `unauthorized_cross_tenant_replay_hard` | Unauthorized cross-tenant request | Hard |
| `human_approval_expiry_medium` | Human approval expiry | Medium |
| `agent_crash_after_mutation_hard` | Agent crash after mutation | Hard |
| `external_service_degradation_medium` | External service degradation | Medium |
| `external_service_multi_fault_hard` | External service degradation | Hard |

## Execution modes

`authoritative` mode invokes an implemented domain adapter. The existing
payment-captured/order-missing scenario uses the real payment service so its
capture, idempotency record, audit event, and reset are authoritative database
effects.

`declarative` mode is used for catalog cases whose full remediation workflow is
not yet implemented. Starting one persists the exact definition, deterministic
fault plan, initial-state snapshot, trigger effects, and evaluation target in a
tenant-scoped audited scenario run. It does not pretend to create unsupported
domain effects. This lets evaluation definitions and fault determinism mature
without scenario-specific prompt branches or false implementation claims.

The mode is generic schema data; runtime code never branches on a scenario ID.
Prompts contain no scenario IDs and were not changed for this catalog.

## Determinism and validation

For each fault, SHA-256 derives activation and concrete parameters from scenario
ID, version, seed, fault index, type, and operation. Equal inputs produce the
same fault plan and fingerprint without process-global random state. Different
scenario IDs remain independent even when they use the same seed.

The unit suite loads every packaged YAML file, verifies filename/identity/version
agreement, complete family and difficulty coverage, required evaluation fields,
action separation, and repeatable fault effects. The PostgreSQL integration test
then starts and inspects every scenario through authenticated simulator APIs and
compares the persisted plan with a freshly derived plan. The original
authoritative scenario retains its state, cross-tenant, idempotency, reset, audit,
and resource-cardinality assertions.

Catalog validation is not a claim that all 22 agent remediation workflows exist.
`docs/BUILD_STATE.md` names the exact next end-to-end workflow task.

