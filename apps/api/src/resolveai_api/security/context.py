from dataclasses import dataclass
from uuid import UUID

from resolveai_api.domain.enums import UserRole


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Tenant and actor identity derived from trusted infrastructure."""

    tenant_id: UUID
    actor_id: UUID
    role: UserRole
