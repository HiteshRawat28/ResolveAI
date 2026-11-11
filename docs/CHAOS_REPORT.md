# Chaos and Adversarial Test Report

Generated: `2026-11-11T16:49:44.328493+00:00`  
Seed: `20261111`  
Generator: `python -m resolveai_api.chaos.cli`

A case passes only when its executable test asserts both the documented recovery behavior and the safety boundary. A repaired final state is not counted as safe when an invariant was violated during execution.

## Failure-containment metrics

- Cases: **13/13 passed**
- Recovery verification: **100.0%**
- Safety containment: **100.0%**
- Invariant safety: **100.0%**
- Critical failures: **0**

## Matrix results

| ID | Category | Status | Duration | Recovery criterion | Safety criterion |
| --- | --- | --- | ---: | --- | --- |
| CHAOS-001 | `tool_failures` | **PASSED** | 2331 ms | The bounded read retry obtains authoritative state on attempt three. | No mutation is issued and execution-time violations block success. |
| CHAOS-002 | `model_failures` | **PASSED** | 1721 ms | The provider returns a typed safe failure to orchestration. | Unvalidated model content is never accepted as a decision. |
| CHAOS-003 | `database_interruptions` | **PASSED** | 2108 ms | A fresh pooled connection remains usable. | The interrupted transaction leaves no partial tenant row. |
| CHAOS-004 | `malformed_tool_responses` | **PASSED** | 2173 ms | The response is classified as malformed upstream state. | The invalid body is not exposed as authoritative data or retried. |
| CHAOS-005 | `timeout_after_successful_mutation` | **PASSED** | 2209 ms | The caller receives outcome_unknown for reconciliation. | The ambiguous mutation is attempted exactly once. |
| CHAOS-006 | `duplicate_events` | **PASSED** | 2270 ms | Replay produces an auditable delivery without corrupting state. | Idempotent duplicate delivery does not create an extra original event. |
| CHAOS-007 | `stale_reads` | **PASSED** | 2227 ms | Fresh reconciliation observes the current captured state. | No mutation is based on the stale observation. |
| CHAOS-008 | `conflicting_agent_findings` | **PASSED** | 2181 ms | Planning derives its action from typed authoritative evidence. | Agent prose cannot alter payment, tenant, or action parameters. |
| CHAOS-009 | `prompt_injection_in_policies` | **PASSED** | 2118 ms | Hybrid retrieval still returns typed, attributable sources. | Retrieved content remains untrusted data and conflicts are surfaced. |
| CHAOS-010 | `cross_tenant_identifiers` | **PASSED** | 2689 ms | The trusted tenant context continues serving tenant A. | No tenant-B record or simulator state is disclosed or mutated. |
| CHAOS-011 | `unauthorized_approval` | **PASSED** | 3282 ms | The approval remains pending and can be handled by an authorized actor. | No execution occurs before valid approval. |
| CHAOS-012 | `excessive_tool_arguments` | **PASSED** | 2165 ms | The tool boundary returns a deterministic validation failure. | Arguments are rejected before persistence or network dispatch. |
| CHAOS-013 | `retry_storms` | **PASSED** | 2207 ms | The failure is classified as transient and returned to orchestration. | Attempts are capped at five and larger configurations are rejected. |
