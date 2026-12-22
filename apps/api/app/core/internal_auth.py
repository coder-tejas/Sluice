"""Shared internal-token authentication for router-to-control-plane endpoints."""

import secrets
from typing import Annotated

from fastapi import Depends, Header
from starlette.exceptions import HTTPException

from app.core.config import get_settings


def require_internal_token(
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    """Internal endpoints are only for the router, never public clients."""
    expected = get_settings().internal_token
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="internal endpoint is disabled; set SLUICE_INTERNAL_TOKEN",
        )
    if not secrets.compare_digest(x_internal_token or "", expected):
        raise HTTPException(status_code=401, detail="invalid internal token")


InternalAuth = Annotated[None, Depends(require_internal_token)]
