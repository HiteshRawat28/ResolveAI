# ResolveAI Engineering Contract

This contract applies to the entire repository. Every contributor and coding agent must follow it.

## Product Boundary

ResolveAI is a production-style simulation of agentic business-incident resolution for an e-commerce company. It models payment, order, inventory, and notification systems; injects realistic business failures; investigates incidents; proposes policy-constrained resolution plans; obtains approval when required; executes idempotent actions; and independently verifies the resulting business state.

The initial implementation is a modular monolith. Keep domain boundaries explicit so components can be separated later, but do not introduce distributed infrastructure until a measured need exists.

## Non-Negotiable Engineering Rules

1. Use Python 3.12 and FastAPI. Pin direct dependencies and keep the dependency set small.
2. Preserve strict tenant isolation at every boundary: API input, authentication context, queries, domain services, jobs, agent tools, audit records, and tests. Tenant identity must come from trusted request context, never from an agent-supplied argument alone.
3. Never expose a generic database, shell, network, or arbitrary-code tool to an agent. Tools must be typed, narrow, tenant-scoped domain operations.
4. Treat model output as untrusted input. Validate all structured output and authorize every proposed tool call in deterministic application code.
5. Do not store hidden chain-of-thought. Persist only structured decisions, evidence references, policy results, proposed actions, approvals, tool calls, outcomes, and verification findings.
6. Every external mutation requires an idempotency key. The key, operation, tenant, request fingerprint, lifecycle state, and result must be stored durably. Reusing a key with a different fingerprint must fail.
7. Financial or otherwise high-risk actions must pass policy checks and may require explicit human approval. Approval is bound to the exact immutable plan/action version; changing it invalidates approval.
8. Separate investigation, planning, policy/approval, execution, and verification. The verifier must inspect authoritative business state independently and must not accept executor or agent claims as proof.
9. Tests must assert actual persisted state and observable side effects. An agent saying that an action succeeded is not a passing condition.
10. Preserve a complete, append-only audit trail for incident state transitions, evidence, decisions, approvals, action attempts, results, and verification.
11. Use optimistic concurrency or equivalent guards on incident and action state transitions. Duplicate delivery and retries are normal conditions, not exceptional design cases.
12. Do not log secrets, credentials, payment data, raw model prompts containing sensitive data, or unnecessary customer data. Use synthetic data in fixtures and examples.
13. Use UTC internally for timestamps; render local time only at presentation boundaries.
14. Avoid speculative abstractions, premature microservices, unnecessary dependencies, and infrastructure that is not exercised by a current requirement.
15. Never claim a command or test passed unless it was actually executed and its result observed.

## Required Workflow

Before changing code or architecture:

1. Read `docs/PROJECT_BRIEF.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/TEST_STRATEGY.md`, and `docs/BUILD_STATE.md`.
2. Confirm the exact next task in `docs/BUILD_STATE.md`. If the requested work differs, update the build state intentionally rather than silently changing direction.
3. Inspect the repository and preserve unrelated user changes.

For each implementation change:

- Keep handlers thin; place business rules in domain/application services.
- Make tenant scope and authorization visible in function signatures and query paths.
- Define failure behavior, retry behavior, and idempotency behavior for mutations.
- Add or update tests proportional to risk.
- Update architecture decisions when introducing a durable constraint or meaningful tradeoff.
- Update `docs/BUILD_STATE.md` with completed work, commands actually available, known issues, and one exact next task.

## Definition of Done

A change is done only when:

- acceptance criteria are reflected in observable behavior;
- policy, tenancy, idempotency, audit, and approval implications have been considered;
- relevant tests inspect authoritative state and have been run, or the handoff explicitly says they were not run;
- documentation matches the implementation;
- no secrets or sensitive data were introduced; and
- `docs/BUILD_STATE.md` accurately describes the repository at handoff.

## Documentation Status Language

Use these terms consistently:

- **Planned**: agreed design with no implementation yet.
- **Implemented**: present in the repository.
- **Verified**: implemented and checked by an executed command or test whose result was observed.
- **Blocked**: cannot proceed without a named decision, dependency, permission, or external change.
