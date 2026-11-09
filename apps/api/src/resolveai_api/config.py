from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from resolveai_common.config import ServiceSettings


class DemoPrincipal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: UUID
    actor_id: UUID


class ApiSettings(ServiceSettings):
    service_name: str = "resolveai-api"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    simulator_base_url: str = "http://simulator:8001"
    simulator_tenant_tokens: dict[UUID, SecretStr] = Field(default_factory=dict)
    simulator_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    simulator_read_max_attempts: int = Field(default=3, ge=1, le=5)
    high_value_refund_threshold: Decimal = Field(default=Decimal("100.00"), ge=0)
    demo_api_tokens: dict[str, DemoPrincipal] = Field(default_factory=dict)
