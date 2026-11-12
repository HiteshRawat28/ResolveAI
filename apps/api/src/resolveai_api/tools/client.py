from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from opentelemetry.propagate import inject
from pydantic import BaseModel, SecretStr, ValidationError

from .schemas import ToolError, ToolErrorCode


@dataclass(frozen=True, slots=True)
class SimulatorResult:
    payload: Any | None
    error: ToolError | None
    attempts: int


class SimulatorClient:
    def __init__(
        self,
        *,
        base_url: str,
        tenant_tokens: dict[UUID, SecretStr],
        timeout_seconds: float,
        read_max_attempts: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        if not 1 <= read_max_attempts <= 5:
            raise ValueError("read_max_attempts must be between 1 and 5")
        self.base_url = base_url
        self.tenant_tokens = tenant_tokens
        self.timeout = httpx.Timeout(timeout_seconds)
        self.read_max_attempts = read_max_attempts
        self.transport = transport

    async def request(
        self,
        *,
        tenant_id: UUID,
        method: str,
        path: str,
        response_model: type[BaseModel],
        body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
        response_is_list: bool = False,
    ) -> SimulatorResult:
        token = self.tenant_tokens.get(tenant_id)
        if token is None:
            return SimulatorResult(
                payload=None,
                error=ToolError(
                    code=ToolErrorCode.CONFIGURATION_ERROR,
                    message="simulator credential is not configured for tenant",
                ),
                attempts=0,
            )
        is_read = method == "GET"
        max_attempts = self.read_max_attempts if is_read else 1
        headers = {"Authorization": f"Bearer {token.get_secret_value()}"}
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        if correlation_id is not None:
            headers["X-Correlation-ID"] = correlation_id
        inject(headers)

        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            for attempt in range(1, max_attempts + 1):
                try:
                    response = await client.request(method, path, json=body, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError):
                    if is_read and attempt < max_attempts:
                        continue
                    code = (
                        ToolErrorCode.TRANSIENT_UPSTREAM
                        if is_read
                        else ToolErrorCode.OUTCOME_UNKNOWN
                    )
                    return SimulatorResult(
                        payload=None,
                        error=ToolError(
                            code=code,
                            message="simulator request did not produce a trustworthy response",
                            retryable=is_read,
                        ),
                        attempts=attempt,
                    )

                if is_read and response.status_code in {429, 502, 503, 504}:
                    if attempt < max_attempts:
                        continue
                    return SimulatorResult(
                        payload=None,
                        error=ToolError(
                            code=ToolErrorCode.TRANSIENT_UPSTREAM,
                            message="simulator remained temporarily unavailable",
                            retryable=True,
                        ),
                        attempts=attempt,
                    )
                if response.status_code >= 400:
                    return SimulatorResult(
                        payload=None,
                        error=self._http_error(response.status_code),
                        attempts=attempt,
                    )
                try:
                    raw = response.json()
                    if response_is_list:
                        if not isinstance(raw, list):
                            raise ValueError("expected list response")
                        payload = [response_model.model_validate(item) for item in raw]
                    else:
                        payload = response_model.model_validate(raw)
                except (ValueError, ValidationError):
                    return SimulatorResult(
                        payload=None,
                        error=ToolError(
                            code=ToolErrorCode.MALFORMED_UPSTREAM,
                            message="simulator returned an invalid response contract",
                        ),
                        attempts=attempt,
                    )
                return SimulatorResult(payload=payload, error=None, attempts=attempt)

        raise RuntimeError("unreachable simulator request state")

    @staticmethod
    def _http_error(status_code: int) -> ToolError:
        if status_code == 404:
            return ToolError(code=ToolErrorCode.NOT_FOUND, message="resource was not found")
        if status_code in {401, 403}:
            return ToolError(
                code=ToolErrorCode.UPSTREAM_AUTHENTICATION,
                message="simulator rejected the tenant-bound credential",
            )
        if status_code == 409:
            return ToolError(code=ToolErrorCode.CONFLICT, message="operation was rejected")
        if status_code == 422:
            return ToolError(
                code=ToolErrorCode.INVALID_REQUEST,
                message="simulator rejected the request contract",
            )
        if status_code in {429, 502, 503, 504}:
            return ToolError(
                code=ToolErrorCode.TRANSIENT_UPSTREAM,
                message="simulator is temporarily unavailable",
                retryable=True,
            )
        return ToolError(code=ToolErrorCode.UPSTREAM_ERROR, message="simulator request failed")
