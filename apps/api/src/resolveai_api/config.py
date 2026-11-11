from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from resolveai_common.config import ServiceSettings

from resolveai_api.domain.enums import UserRole


class DemoPrincipal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: UUID
    actor_id: UUID
    role: UserRole = UserRole.OPERATOR


class ApiSettings(ServiceSettings):
    service_name: str = "resolveai-api"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    simulator_base_url: str = "http://simulator:8001"
    simulator_tenant_tokens: dict[UUID, SecretStr] = Field(default_factory=dict)
    simulator_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    simulator_read_max_attempts: int = Field(default=3, ge=1, le=5)
    high_value_refund_threshold: Decimal = Field(default=Decimal("100.00"), ge=0)
    plan_approval_confidence_threshold: float = Field(default=0.85, ge=0, le=1)
    approval_expiry_seconds: int = Field(default=900, ge=30, le=86400)
    demo_api_tokens: dict[str, DemoPrincipal] = Field(default_factory=dict)
    llm_provider: Literal["scripted", "openai"] = "scripted"
    llm_model: str = Field(default="gpt-4.1-mini", min_length=1, max_length=200)
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    llm_timeout_seconds: float = Field(default=30, gt=0, le=120)
    llm_max_attempts: int = Field(default=3, ge=1, le=5)
    llm_retry_base_seconds: float = Field(default=0.5, ge=0, le=10)
    llm_max_retry_delay_seconds: float = Field(default=10, gt=0, le=60)
    llm_input_cost_per_million: Decimal = Field(default=Decimal("0"), ge=0)
    llm_output_cost_per_million: Decimal = Field(default=Decimal("0"), ge=0)
    workflow_timeout_seconds: float = Field(default=120, gt=0, le=3600)
    workflow_max_attempts: int = Field(default=3, ge=1, le=10)
    workflow_lease_seconds: float = Field(default=15, gt=1, le=300)

    @field_validator("openai_base_url")
    @classmethod
    def validate_openai_base_url(cls, value: str) -> str:
        normalized = value.rstrip("/")
        if not normalized.startswith(("https://", "http://")):
            raise ValueError("OPENAI_BASE_URL must use http or https")
        return normalized

    @model_validator(mode="after")
    def validate_model_provider(self) -> "ApiSettings":
        if self.llm_provider == "openai" and (
            self.openai_api_key is None or not self.openai_api_key.get_secret_value()
        ):
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return self
