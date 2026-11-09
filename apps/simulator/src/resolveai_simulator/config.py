from uuid import UUID

from pydantic import BaseModel, Field, SecretStr
from resolveai_common.config import ServiceSettings


class InternalApiCredential(BaseModel):
    tenant_id: UUID
    token: SecretStr = Field(min_length=16)


class SimulatorSettings(ServiceSettings):
    service_name: str = "resolveai-simulator"
    internal_api_keys: dict[str, InternalApiCredential] = Field(default_factory=dict)
