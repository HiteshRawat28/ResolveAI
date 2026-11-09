import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .context import SimulatorContext

bearer = HTTPBearer(auto_error=False, scheme_name="SimulatorInternalBearer")


async def authenticate_internal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> SimulatorContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="valid internal bearer credential required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    for principal, configured in request.app.state.settings.internal_api_keys.items():
        if secrets.compare_digest(credentials.credentials, configured.token.get_secret_value()):
            return SimulatorContext(tenant_id=configured.tenant_id, principal=principal)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="valid internal bearer credential required",
        headers={"WWW-Authenticate": "Bearer"},
    )
