"""Authentication routes: register, login, refresh, logout, and profile settings."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    get_current_user,
    limiter,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import (
    TokenKind,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import RevokedToken, User
from app.schemas.auth import (
    AuthTokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserSettingsUpdateRequest,
)
from app.schemas.common import MessageResponse
from app.services.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["authentication"])


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/v1/auth",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/", samesite=settings.cookie_samesite)
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME, path="/api/v1/auth", samesite=settings.cookie_samesite
    )


def _issue_token_pair(
    user: User, response: Response, settings: Settings
) -> AuthTokenResponse:
    access_ttl = timedelta(minutes=settings.access_token_expire_minutes)
    refresh_ttl = timedelta(days=settings.refresh_token_expire_days)
    access_token, _, _ = create_token(str(user.id), "access", access_ttl, settings=settings)
    refresh_token, _, _ = create_token(str(user.id), "refresh", refresh_ttl, settings=settings)
    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=refresh_token,
        settings=settings,
    )
    return AuthTokenResponse(
        user=UserResponse.model_validate(user),
        access_token=access_token,
        expires_in_seconds=int(access_ttl.total_seconds()),
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def register(
    request: Request,
    response: Response,
    payload: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    """Register a new PulseGuard account and establish an authenticated session."""
    normalized_email = payload.email.strip().lower()
    existing = await db.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        default_check_interval_seconds=settings.default_check_interval_seconds,
        default_timeout_seconds=settings.default_check_timeout_seconds,
    )
    db.add(user)
    await db.flush()

    client_ip = request.client.host if request.client else None
    await record_audit_log(
        db,
        user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
        ip_address=client_ip,
    )
    await db.commit()
    await db.refresh(user)
    return _issue_token_pair(user, response, settings)


@router.post("/login", response_model=AuthTokenResponse)
@limiter.limit("10/minute")
async def login(
    request: Request,
    response: Response,
    payload: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    """Authenticate user credentials and issue short-lived HttpOnly JWT cookies."""
    normalized_email = payload.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    client_ip = request.client.host if request.client else None

    if user is None or not verify_password(payload.password, user.password_hash):
        await record_audit_log(
            db,
            user_id=user.id if user else None,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id) if user else None,
            outcome="denied",
            ip_address=client_ip,
            details={"reason": "invalid_credentials"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    await record_audit_log(
        db,
        user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
        ip_address=client_ip,
    )
    await db.commit()
    return _issue_token_pair(user, response, settings)


@router.post("/refresh", response_model=AuthTokenResponse)
@limiter.limit("20/minute")
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    """Rotate refresh token and issue a new access/refresh token pair."""
    refresh_jwt = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_jwt:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    try:
        payload = decode_token(refresh_jwt, expected_type="refresh", settings=settings)
        user_id = uuid.UUID(str(payload["sub"]))
        jti = str(payload["jti"])
        exp_ts = int(payload["exp"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        ) from exc

    revoked = await db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token already invalidated",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account unavailable",
        )

    # Rotate: revoke consumed refresh token before issuing a new pair
    db.add(
        RevokedToken(
            jti=jti,
            user_id=user.id,
            token_type=TokenKind.REFRESH,
            expires_at=datetime.fromtimestamp(exp_ts, tz=UTC),
        )
    )
    await db.commit()
    return _issue_token_pair(user, response, settings)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    """Invalidate active access & refresh tokens and clear session cookies."""
    access_jti = getattr(request.state, "access_jti", None)
    access_exp = getattr(request.state, "access_exp", None)
    if access_jti and access_exp:
        existing = await db.scalar(select(RevokedToken.id).where(RevokedToken.jti == access_jti))
        if existing is None:
            db.add(
                RevokedToken(
                    jti=str(access_jti),
                    user_id=current_user.id,
                    token_type=TokenKind.ACCESS,
                    expires_at=datetime.fromtimestamp(int(access_exp), tz=UTC),
                )
            )

    refresh_jwt = request.cookies.get(REFRESH_COOKIE_NAME)
    if refresh_jwt:
        try:
            ref_payload = decode_token(refresh_jwt, expected_type="refresh", settings=settings)
            ref_jti = str(ref_payload["jti"])
            ref_exp = int(ref_payload["exp"])
            existing_ref = await db.scalar(
                select(RevokedToken.id).where(RevokedToken.jti == ref_jti)
            )
            if existing_ref is None:
                db.add(
                    RevokedToken(
                        jti=ref_jti,
                        user_id=current_user.id,
                        token_type=TokenKind.REFRESH,
                        expires_at=datetime.fromtimestamp(ref_exp, tz=UTC),
                    )
                )
        except jwt.PyJWTError:
            pass

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="auth.logout",
        resource_type="user",
        resource_id=str(current_user.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    _clear_auth_cookies(response, settings)
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    payload: UserSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserResponse:
    """Update profile name and default monitoring preferences."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.default_check_interval_seconds is not None:
        if payload.default_check_interval_seconds < settings.min_monitor_interval_seconds:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Minimum interval is {settings.min_monitor_interval_seconds} seconds"
                ),
            )
        current_user.default_check_interval_seconds = payload.default_check_interval_seconds
    if payload.default_timeout_seconds is not None:
        current_user.default_timeout_seconds = payload.default_timeout_seconds

    await db.commit()
    await db.refresh(current_user)
    return UserResponse.model_validate(current_user)
