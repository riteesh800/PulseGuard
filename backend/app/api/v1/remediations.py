"""Controlled HMAC-signed webhook remediation endpoints and audit trail."""

import math
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import encrypt_secret, mask_url
from app.models.monitor import Monitor
from app.models.remediation import RemediationConfig, RemediationEvent
from app.models.user import User
from app.monitoring.ssrf import SSRFError, validate_target_url
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.remediation import (
    RemediationConfigCreateRequest,
    RemediationConfigResponse,
    RemediationConfigUpdateRequest,
    RemediationEnableRequest,
    RemediationEventResponse,
)
from app.services.audit import record_audit_log
from app.workers.tasks import run_remediation

router = APIRouter(prefix="/remediations", tags=["remediations"])


async def _get_owned_remediation(
    db: AsyncSession, remediation_id: uuid.UUID, user_id: uuid.UUID
) -> RemediationConfig:
    cfg = await db.scalar(
        select(RemediationConfig).where(
            RemediationConfig.id == remediation_id,
            RemediationConfig.user_id == user_id,
        )
    )
    if cfg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Remediation config not found"
        )
    return cfg


@router.get("", response_model=list[RemediationConfigResponse])
async def list_remediations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RemediationConfigResponse]:
    """List current user's remediation configs with masked webhook URLs."""
    rows = (
        await db.execute(
            select(RemediationConfig, Monitor.name)
            .join(Monitor, Monitor.id == RemediationConfig.monitor_id)
            .where(RemediationConfig.user_id == current_user.id)
            .order_by(RemediationConfig.created_at.desc())
        )
    ).all()
    items: list[RemediationConfigResponse] = []
    for rem, mon_name in rows:
        dto = RemediationConfigResponse.model_validate(rem)
        dto.monitor_name = mon_name
        items.append(dto)
    return items


@router.get("/events", response_model=PaginatedResponse[RemediationEventResponse])
async def list_remediation_events(
    monitor_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[RemediationEventResponse]:
    """List remediation execution audit history for the authenticated user."""
    filters = [RemediationEvent.user_id == current_user.id]
    if monitor_id:
        filters.append(RemediationEvent.monitor_id == monitor_id)

    total = int(
        await db.scalar(select(func.count(RemediationEvent.id)).where(*filters)) or 0
    )
    rows = (
        await db.scalars(
            select(RemediationEvent)
            .where(*filters)
            .order_by(RemediationEvent.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[RemediationEventResponse](
        items=[RemediationEventResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post(
    "",
    response_model=RemediationConfigResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_remediation(
    request: Request,
    payload: RemediationConfigCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RemediationConfigResponse:
    """Create a disabled-by-default remediation webhook config for an owned monitor."""
    monitor = await db.scalar(
        select(Monitor).where(Monitor.id == payload.monitor_id, Monitor.user_id == current_user.id)
    )
    if monitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor not found")

    existing = await db.scalar(
        select(RemediationConfig.id).where(RemediationConfig.monitor_id == monitor.id)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A remediation configuration already exists for this monitor",
        )

    try:
        validate_target_url(payload.webhook_url, settings=settings, resolve_dns=True)
    except SSRFError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.message,
        ) from exc

    rem = RemediationConfig(
        user_id=current_user.id,
        monitor_id=monitor.id,
        name=payload.name.strip(),
        encrypted_webhook_url=encrypt_secret(payload.webhook_url.strip(), settings=settings),
        masked_webhook_url=mask_url(payload.webhook_url.strip()),
        encrypted_hmac_secret=encrypt_secret(payload.hmac_secret, settings=settings),
        is_enabled=False,
        confirmed_by_user=False,
        trigger_on=payload.trigger_on,
        cooldown_seconds=payload.cooldown_seconds,
        max_actions_per_hour=payload.max_actions_per_hour,
        timeout_seconds=payload.timeout_seconds,
    )
    db.add(rem)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.create",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"monitor_id": str(monitor.id)},
    )
    await db.commit()
    await db.refresh(rem)

    dto = RemediationConfigResponse.model_validate(rem)
    dto.monitor_name = monitor.name
    return dto


@router.patch("/{remediation_id}", response_model=RemediationConfigResponse)
async def update_remediation(
    remediation_id: uuid.UUID,
    request: Request,
    payload: RemediationConfigUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RemediationConfigResponse:
    """Update remediation webhook configuration (changing URL requires re-confirmation)."""
    rem = await _get_owned_remediation(db, remediation_id, current_user.id)

    if payload.name is not None:
        rem.name = payload.name.strip()
    if payload.webhook_url is not None:
        try:
            validate_target_url(payload.webhook_url, settings=settings, resolve_dns=True)
        except SSRFError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=exc.message,
            ) from exc
        clean_url = payload.webhook_url.strip()
        rem.encrypted_webhook_url = encrypt_secret(clean_url, settings=settings)
        rem.masked_webhook_url = mask_url(clean_url)
        # Force explicit re-confirmation whenever the webhook target changes
        rem.is_enabled = False
        rem.confirmed_by_user = False
        rem.confirmed_at = None
    if payload.hmac_secret is not None:
        rem.encrypted_hmac_secret = encrypt_secret(payload.hmac_secret, settings=settings)
    if payload.cooldown_seconds is not None:
        rem.cooldown_seconds = payload.cooldown_seconds
    if payload.max_actions_per_hour is not None:
        rem.max_actions_per_hour = payload.max_actions_per_hour
    if payload.timeout_seconds is not None:
        rem.timeout_seconds = payload.timeout_seconds

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.update",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(rem)
    return RemediationConfigResponse.model_validate(rem)


@router.post("/{remediation_id}/enable", response_model=RemediationConfigResponse)
async def enable_remediation(
    remediation_id: uuid.UUID,
    request: Request,
    payload: RemediationEnableRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RemediationConfigResponse:
    """Enable automated webhook remediation only after explicit user confirmation."""
    rem = await _get_owned_remediation(db, remediation_id, current_user.id)
    if not payload.confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Explicit confirmation is required before enabling remediation",
        )

    rem.confirmed_by_user = True
    rem.confirmed_at = datetime.now(UTC)
    rem.is_enabled = True

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.enable",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"monitor_id": str(rem.monitor_id)},
    )
    await db.commit()
    await db.refresh(rem)
    return RemediationConfigResponse.model_validate(rem)


@router.post("/{remediation_id}/disable", response_model=RemediationConfigResponse)
async def disable_remediation(
    remediation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RemediationConfigResponse:
    """Disable automated webhook remediation."""
    rem = await _get_owned_remediation(db, remediation_id, current_user.id)
    rem.is_enabled = False

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.disable",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(rem)
    return RemediationConfigResponse.model_validate(rem)


@router.post("/{remediation_id}/test", response_model=RemediationEventResponse)
@limiter.limit("5/minute")
async def test_remediation(
    remediation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RemediationEventResponse:
    """Queue a signed manual test remediation webhook delivery."""
    rem = await _get_owned_remediation(db, remediation_id, current_user.id)
    event = RemediationEvent(
        user_id=current_user.id,
        remediation_config_id=rem.id,
        monitor_id=rem.monitor_id,
        trigger_reason="Manual remediation webhook test",
        status="queued",
    )
    db.add(event)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.test",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(event)

    try:
        run_remediation.delay(str(event.id), True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Background remediation queue unavailable",
        ) from exc

    await db.refresh(event)
    return RemediationEventResponse.model_validate(event)


@router.delete("/{remediation_id}", response_model=MessageResponse)
async def delete_remediation(
    remediation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an owned remediation configuration."""
    rem = await _get_owned_remediation(db, remediation_id, current_user.id)
    await record_audit_log(
        db,
        user_id=current_user.id,
        action="remediation.delete",
        resource_type="remediation_config",
        resource_id=str(rem.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.delete(rem)
    await db.commit()
    return MessageResponse(message="Remediation configuration deleted")
