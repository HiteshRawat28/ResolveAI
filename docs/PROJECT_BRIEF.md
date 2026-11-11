# ResolveAI Project Brief

## Purpose

ResolveAI is a production-style demonstration of how an agentic system can resolve e-commerce business incidents safely. It simulates payment, order, inventory, and notification systems, including ambiguous and contradictory outcomes that cannot be handled reliably by a single retry or a model-generated assertion.

The product goal is to show an auditable path from detection to verified resolution while keeping deterministic software—not an LLM—in control of authorization, policy, approvals, state transitions, and mutations.

## Target Users

- Operations analysts who investigate and resolve business incidents.
- Approvers who authorize financial or high-risk remediation.
- Platform engineers who inspect evidence, action history, and system behavior.
- Demonstrators and evaluators who need reproducible incident scenarios.

## Core Scenarios

The first product slice will support these simulated failures:

1. **Payment captured, order missing**: payment is authoritative but no matching order exists.
2. **Duplicate webhook delivery**: the same external event arrives more than once and must not duplicate business effects.
3. **Inventory inconsistency**: reserved, available, and order quantities disagree across system records.
4. **Ambiguous API outcome**: a caller times out after a mutation may have succeeded, requiring reconciliation before retry.

## Resolution Lifecycle

An incident follows an explicit lifecycle:

`detected -> investigating -> planned -> awaiting_approval | approved -> executing -> verifying -> resolved | failed | needs_review`

Not every incident requires approval. Policy evaluation determines whether a plan may proceed automatically, requires approval, or is forbidden. Terminal status is based on independent verification of authoritative state.

## Functional Scope

### In scope for the initial release

- Synthetic multi-tenant e-commerce data and deterministic failure injection.
- Incident creation, triage, and evidence collection.
- Specialized investigation, planning, policy, execution, and verification roles.
- Typed, tenant-scoped tools for domain reads and mutations.
- Versioned resolution plans and deterministic policy evaluation.
- Human approval for configured financial or high-risk actions.
- Idempotent execution with durable action and audit records.
- Independent verification against authoritative domain state.
- API endpoints and a minimal operator-facing workflow.
- Reproducible tests for normal, retry, duplicate, denial, and failure paths.

### Explicitly out of scope for the initial release

- Real payment processors, commerce platforms, or customer notifications.
- Autonomous changes to policy or approval thresholds.
- Arbitrary SQL, shell, HTTP, or code-execution tools for agents.
- Production identity provider integration, real money movement, or real customer data.
- Microservice deployment, multi-region operation, or large-scale performance claims.
- Training or fine-tuning foundation models.

## Product Principles

- **Evidence before action**: plans cite durable evidence gathered from authoritative sources.
- **Deterministic control**: code validates model output and owns state machines, permissions, policy, and mutation dispatch.
- **Safe retries**: repeated events and action attempts converge without duplicated effects.
- **Least privilege**: each role and tool receives only the capabilities required for its step.
- **Independent proof**: resolution requires observed business invariants, not an execution report.
- **Tenant isolation by construction**: no cross-tenant read, action, cache entry, or audit event is acceptable.
- **Explainable operations**: operators can reconstruct why each action was proposed, permitted, executed, and accepted.

## Initial Success Criteria

The initial release is successful when all four core scenarios can be created and processed through the lifecycle, and automated tests demonstrate that:

- correct remediations restore defined business invariants;
- duplicate events and retries do not duplicate effects;
- ambiguous outcomes are reconciled before any repeat mutation;
- unapproved or forbidden financial actions cannot execute;
- a modified plan cannot reuse an earlier approval;
- verifier conclusions match authoritative persisted state;
- cross-tenant access and mutation attempts fail; and
- the audit history is sufficient to reconstruct the resolution.

## Current Status

The service scaffold, core multi-tenant persistence, deterministic simulator APIs, 22-case schema-validated evaluation catalog, reproducible four-system benchmark runner, 13-case executable chaos matrix, first authoritative fault scenario, typed agent-tool boundary, deterministic policy/invariant engine, provider-neutral LangGraph workflow, PostgreSQL workflow checkpointing, risk-based human approval, grounded hybrid retrieval, authenticated local operations API, live SSE projections, and React operations console are implemented and verified. The supervisor, investigators, and planner support scripted or OpenAI structured-model providers; deterministic code retains policy, approval, execution, and verification authority. Investigators and the planner use effective-dated, tenant-filtered policy, runbook, service, historical, and operating-rule sources through PostgreSQL full-text search plus pgvector; cited excerpts remain explicitly untrusted data. The payment-captured/order-missing workflow investigates in parallel, produces a schema-validated plan, pauses at a durable checkpoint for low confidence, records an authorized immutable decision, resumes idempotent execution only after approval, survives process loss through tenant-isolated checkpoints, and resolves only after fresh authoritative verification plus a clean execution-time invariant history. The additional catalog definitions are deterministic declarative evaluation contracts, not claims of implemented remediation workflows; benchmark reports label this distinction. The other three core end-to-end scenarios, production authentication, and dedicated production worker topology remain planned. See `BUILD_STATE.md`, `SCENARIO_CATALOG.md`, `EVALUATION.md`, `CHAOS_TESTING.md`, and `PHASE_1_REPORT.md` for verified commands, limitations, and the exact next task.
