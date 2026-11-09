import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_simulator.context import SimulatorContext

from .errors import IdempotencyConflict
from .models import SimulatorAuditEvent, SimulatorMutation


def request_fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def advisory_lock_key(tenant_id: str, idempotency_key: str) -> int:
    digest = hashlib.sha256(f"{tenant_id}:{idempotency_key}".encode()).digest()
    return int.from_bytes(digest[:8], signed=True)


class MutationCoordinator:
    def __init__(self, session: AsyncSession, context: SimulatorContext) -> None:
        self.session = session
        self.context = context

    async def execute[ResponseT: BaseModel](
        self,
        *,
        operation: str,
        idempotency_key: str,
        payload: dict[str, Any],
        response_type: type[ResponseT],
        mutate: Callable[[], Awaitable[tuple[str, ResponseT]]],
    ) -> ResponseT:
        fingerprint = request_fingerprint(payload)
        await self.session.execute(
            select(
                func.pg_advisory_xact_lock(
                    advisory_lock_key(str(self.context.tenant_id), idempotency_key)
                )
            )
        )
        existing = await self.session.scalar(
            select(SimulatorMutation).where(
                SimulatorMutation.tenant_id == self.context.tenant_id,
                SimulatorMutation.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if existing.operation != operation or existing.request_fingerprint != fingerprint:
                raise IdempotencyConflict(
                    "idempotency key was already used for a different request"
                )
            return response_type.model_validate(existing.response_payload)

        resource_type, response = await mutate()
        response_payload = response.model_dump(mode="json")
        resource_id = UUID(response_payload["id"])
        self.session.add_all(
            [
                SimulatorMutation(
                    tenant_id=self.context.tenant_id,
                    idempotency_key=idempotency_key,
                    operation=operation,
                    request_fingerprint=fingerprint,
                    response_payload=response_payload,
                    resource_type=resource_type,
                    resource_id=resource_id,
                ),
                SimulatorAuditEvent(
                    tenant_id=self.context.tenant_id,
                    principal=self.context.principal,
                    operation=operation,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    idempotency_key=idempotency_key,
                    request_fingerprint=fingerprint,
                    outcome="succeeded",
                    details={},
                ),
            ]
        )
        await self.session.flush()
        return response
