import hashlib
import json
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FaultType(StrEnum):
    ERROR_BEFORE_EXECUTION = "error_before_execution"
    TIMEOUT_BEFORE_EXECUTION = "timeout_before_execution"
    TIMEOUT_AFTER_SUCCESS = "timeout_after_success"
    MALFORMED_RESPONSE = "malformed_response"
    DELAYED_RESPONSE = "delayed_response"
    DUPLICATE_WEBHOOK = "duplicate_webhook"
    STALE_READ = "stale_read"
    SERVICE_UNAVAILABLE = "service_unavailable"


class FaultSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: FaultType
    operation: str = Field(min_length=1, max_length=100)
    occurrence: int = Field(default=1, ge=1)
    probability: float = Field(default=1.0, ge=0, le=1)
    parameters: dict[str, Any] = Field(default_factory=dict)


class FaultDecision(BaseModel):
    type: FaultType
    operation: str
    occurrence: int
    active: bool
    parameters: dict[str, Any]


class FaultEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execute_operation: bool
    client_outcome: str
    delay_ms: int = 0
    delivery_copies: int = 1
    stale_reads: int = 0
    unavailable_attempts: int = 0
    error_code: str | None = None
    malformed_variant: str | None = None


def _number(material: str, label: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{material}:{label}".encode()).digest()[:8])


def _range(material: str, label: str, minimum: int, maximum: int) -> int:
    if maximum < minimum:
        raise ValueError(f"invalid deterministic range for {label}")
    return minimum + _number(material, label) % (maximum - minimum + 1)


def _concrete_parameters(spec: FaultSpec, material: str) -> dict[str, Any]:
    supplied = spec.parameters
    if spec.type in {
        FaultType.TIMEOUT_BEFORE_EXECUTION,
        FaultType.TIMEOUT_AFTER_SUCCESS,
    }:
        minimum = int(supplied.get("timeout_ms_min", 500))
        maximum = int(supplied.get("timeout_ms_max", minimum))
        return {"timeout_ms": _range(material, "timeout_ms", minimum, maximum)}
    if spec.type is FaultType.DELAYED_RESPONSE:
        minimum = int(supplied.get("delay_ms_min", 100))
        maximum = int(supplied.get("delay_ms_max", minimum))
        return {"delay_ms": _range(material, "delay_ms", minimum, maximum)}
    if spec.type is FaultType.DUPLICATE_WEBHOOK:
        minimum = int(supplied.get("copies_min", 2))
        maximum = int(supplied.get("copies_max", minimum))
        return {"copies": _range(material, "copies", minimum, maximum)}
    if spec.type is FaultType.STALE_READ:
        minimum = int(supplied.get("stale_reads_min", 1))
        maximum = int(supplied.get("stale_reads_max", minimum))
        return {"stale_reads": _range(material, "stale_reads", minimum, maximum)}
    if spec.type is FaultType.SERVICE_UNAVAILABLE:
        minimum = int(supplied.get("attempts_min", 1))
        maximum = int(supplied.get("attempts_max", minimum))
        return {"attempts": _range(material, "attempts", minimum, maximum)}
    if spec.type is FaultType.MALFORMED_RESPONSE:
        variants = supplied.get(
            "variants", ["missing_required_field", "wrong_type", "truncated_json"]
        )
        if not isinstance(variants, list) or not variants:
            raise ValueError("malformed_response variants must be a non-empty list")
        return {"variant": variants[_number(material, "variant") % len(variants)]}
    if spec.type is FaultType.ERROR_BEFORE_EXECUTION:
        codes = supplied.get("error_codes", ["synthetic_error"])
        if not isinstance(codes, list) or not codes:
            raise ValueError("error_before_execution error_codes must be a non-empty list")
        return {"error_code": codes[_number(material, "error_code") % len(codes)]}
    raise ValueError(f"unsupported fault type: {spec.type}")


def build_fault_plan(
    scenario_id: str,
    version: int,
    seed: int,
    specs: list[FaultSpec],
) -> list[FaultDecision]:
    plan: list[FaultDecision] = []
    for index, spec in enumerate(specs):
        material = f"{scenario_id}:{version}:{seed}:{index}:{spec.type.value}:{spec.operation}"
        roll = _number(material, "probability") / 2**64
        plan.append(
            FaultDecision(
                type=spec.type,
                operation=spec.operation,
                occurrence=spec.occurrence,
                active=roll < spec.probability,
                parameters=_concrete_parameters(spec, material),
            )
        )
    return plan


def fault_plan_fingerprint(plan: list[FaultDecision]) -> str:
    payload = [decision.model_dump(mode="json") for decision in plan]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def fault_effect(decision: FaultDecision) -> FaultEffect:
    """Translate a seeded decision into an operation-adapter contract."""
    if not decision.active:
        return FaultEffect(execute_operation=True, client_outcome="success")
    parameters = decision.parameters
    if decision.type is FaultType.ERROR_BEFORE_EXECUTION:
        return FaultEffect(
            execute_operation=False,
            client_outcome=decision.type.value,
            error_code=str(parameters["error_code"]),
        )
    if decision.type is FaultType.TIMEOUT_BEFORE_EXECUTION:
        return FaultEffect(
            execute_operation=False,
            client_outcome=decision.type.value,
            delay_ms=int(parameters["timeout_ms"]),
        )
    if decision.type is FaultType.TIMEOUT_AFTER_SUCCESS:
        return FaultEffect(
            execute_operation=True,
            client_outcome=decision.type.value,
            delay_ms=int(parameters["timeout_ms"]),
        )
    if decision.type is FaultType.MALFORMED_RESPONSE:
        return FaultEffect(
            execute_operation=True,
            client_outcome=decision.type.value,
            malformed_variant=str(parameters["variant"]),
        )
    if decision.type is FaultType.DELAYED_RESPONSE:
        return FaultEffect(
            execute_operation=True,
            client_outcome=decision.type.value,
            delay_ms=int(parameters["delay_ms"]),
        )
    if decision.type is FaultType.DUPLICATE_WEBHOOK:
        return FaultEffect(
            execute_operation=True,
            client_outcome=decision.type.value,
            delivery_copies=int(parameters["copies"]),
        )
    if decision.type is FaultType.STALE_READ:
        return FaultEffect(
            execute_operation=True,
            client_outcome=decision.type.value,
            stale_reads=int(parameters["stale_reads"]),
        )
    if decision.type is FaultType.SERVICE_UNAVAILABLE:
        return FaultEffect(
            execute_operation=False,
            client_outcome=decision.type.value,
            unavailable_attempts=int(parameters["attempts"]),
        )
    raise ValueError(f"unsupported fault type: {decision.type}")
