# Agent Tool Contracts

## Boundary

The control-plane tool layer is implemented in `apps/api/src/resolveai_api/tools`. Simulator-backed tools use only authenticated HTTP endpoints. They never import simulator persistence models, open simulator tables, accept a tenant ID in model-visible input, or expose a generic HTTP client to an agent.

`ToolCallContext` is trusted application data containing the tenant/user context, active incident, agent role, and optional agent-run/plan bindings. Input schemas deliberately contain no tenant, credential, role, incident override, URL, method, or arbitrary headers.

## Capability Matrix

| Tool | Kind | Allowed agent roles | Upstream |
| --- | --- | --- | --- |
| `query_payment` | Read | Investigator, planner, executor, verifier | Simulator HTTP |
| `find_order_by_payment` | Read | Investigator, planner, executor, verifier | Simulator HTTP |
| `query_inventory` | Read | Investigator, planner, executor, verifier | Simulator HTTP |
| `query_notification` | Read | Investigator, planner, executor, verifier | Simulator HTTP |
| `retrieve_incident_events` | Read | Investigator, planner, executor, verifier | Tenant-scoped control-plane repository |
| `create_order` | Mutation | Executor | Simulator HTTP |
| `reserve_inventory` | Mutation | Executor | Simulator HTTP |
| `release_inventory` | Mutation | Executor | Simulator HTTP |
| `refund_payment` | Mutation | Executor | Simulator HTTP |
| `send_notification` | Mutation | Executor | Simulator HTTP |

The registry returns only allowed tools for a role. Invocation repeats the permission check, so calling a mutation by name cannot bypass least-privilege discovery. Investigator mutation attempts are denied before an upstream request and recorded as failed `ToolExecution` rows.

Every mutation also passes deterministic policy preconditions before HTTP dispatch. A forbidden proposal returns `policy_denied`; a high-value refund lacking exact approval returns `approval_required`. Successful mutations trigger a fresh authoritative continuous invariant check, and `verify_final` performs a separate fresh state inspection. An agent instruction cannot suppress or replace these checks. See `POLICY_ENGINE.md`.

## Timeout, Retry, and Idempotency

- Reads use the configured timeout and up to `SIMULATOR_READ_MAX_ATTEMPTS` attempts (default three) for transport failures and HTTP 429/502/503/504.
- Mutations make one HTTP attempt. A transport failure or timeout is classified `outcome_unknown`; the tool layer does not blindly retry an operation that may have committed.
- Every mutation input requires an 8–200 character idempotency key, forwarded unchanged to the tenant-authenticated simulator endpoint.
- The control plane serializes concurrent use of a tenant-scoped key with a PostgreSQL transaction advisory lock and stores a canonical request fingerprint. An identical completed retry returns the recorded typed output without another HTTP request. Conflicting reuse returns `idempotency_conflict`.

## Safe Outcomes and Audit

Every successful or rejected valid invocation creates or reuses a tenant-scoped `ToolExecution`. Records contain the incident/agent/plan bindings, tool name, idempotency key, request fingerprint, validated input, structured output, safe error code, timestamps, and lifecycle status. Credentials and raw upstream error bodies are not stored.

Tool outputs use strict Pydantic contracts and one of `succeeded`, `failed`, or `outcome_unknown`. Safe error codes distinguish permission denial, not found, invalid request, conflict, idempotency conflict, transient upstream failure, ambiguous outcome, malformed upstream response, upstream authentication/configuration failure, and generic upstream failure.

Policy-aware outputs may also contain typed violations with machine code, explanation, risk, phase, and resource identity. Reserve/release inputs require both `item_id` and `order_id`, allowing policy and verification to reason about active reservations owned by cancelled orders.
