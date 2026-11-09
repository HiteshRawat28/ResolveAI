import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from resolveai_api.domain.enums import UserRole
from resolveai_api.security.context import TenantContext

bearer = HTTPBearer(auto_error=False)


async def demo_tenant_context(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> TenantContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="authentication required",
        )
    match = next(
        (
            principal
            for token, principal in request.app.state.settings.demo_api_tokens.items()
            if hmac.compare_digest(token, credentials.credentials)
        ),
        None,
    )
    if match is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    return TenantContext(
        tenant_id=match.tenant_id,
        actor_id=match.actor_id,
        role=UserRole.OPERATOR,
    )


DemoContext = Annotated[TenantContext, Depends(demo_tenant_context)]
