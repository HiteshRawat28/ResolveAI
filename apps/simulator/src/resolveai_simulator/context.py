from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class SimulatorContext:
    tenant_id: UUID
    principal: str
