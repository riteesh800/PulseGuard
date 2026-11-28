"""Shared FastAPI dependencies: authentication, CSRF origin guard, rate limiting."""

from __future__ import annotations

import uuid
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, HTTPException, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import decode_token
from app.models.user import RevokedToken, User

limiter = Limiter(key_func=get_remote_address)

ACCESS_COOKIE_NAME = "pg_access_token"
REFRESH_COOKIE_NAME = "pg_refresh_token"
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _extract_origin(header_val: str) -> str:
    parts = urlsplit(header_val)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _verify_cookie_origin(request: Request, settings: Settings) -> None:
    """Protect cookie-authenticated unsafe requests against cross-site request forgery."""
    if request.method.upper() not in _UNSAFE_METHODS:
        return
    origin_hdr = request.headers.get("origin") or request.headers.get("referer")
    if not origin_hdr:
        return
    origin = _extract_origin(origin_hdr)
    allowed = {o.rstrip("/").lower() for o in settings.cors_origins}
    allowed.add(_extract_origin(settings.frontend_url))
    if origin and origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin request blocked",
        )


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Authenticate the current user from Bearer header or HttpOnly access cookie."""
    auth_header = request.headers.get("authorization")
    using_cookie = False
    token: str | None = None

    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    else:
        token = request.cookies.get(ACCESS_COOKIE_NAME)
        using_cookie = token is not None

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    if using_cookie:
        _verify_cookie_origin(request, settings)

    try:
        payload = decode_token(token, expected_type="access", settings=settings)
        user_id = uuid.UUID(str(payload["sub"]))
        jti = str(payload["jti"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired credentials",
        ) from exc

    revoked = await db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been invalidated",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account unavailable",
        )

    request.state.user_id = str(user.id)
    request.state.access_jti = jti
    request.state.access_exp = payload.get("exp")
    return user
