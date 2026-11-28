"""Notification channels management, encrypted secrets, and test dispatch."""

import math
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import decrypt_json_secret
from app.models.notification import NotificationChannel, NotificationEvent
from app.models.user import User
from app.monitoring.ssrf import SSRFError
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.notification import (
    NotificationChannelCreateRequest,
    NotificationChannelResponse,
    NotificationChannelUpdateRequest,
    NotificationEventResponse,
)
from app.services.audit import record_audit_log
from app.services.notifications import build_channel_secrets_and_mask
from app.workers.tasks import deliver_notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


async def _get_owned_channel(
    db: AsyncSession, channel_id: uuid.UUID, user_id: uuid.UUID
) -> NotificationChannel:
    channel = await db.scalar(
        select(NotificationChannel).where(
            NotificationChannel.id == channel_id,
            NotificationChannel.user_id == user_id,
        )
    )
    if channel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification channel not found"
        )
    return channel


@router.get("/channels", response_model=list[NotificationChannelResponse])
async def list_channels(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationChannelResponse]:
    """List current user's notification channels (secrets are always masked)."""
    rows = (
        await db.scalars(
            select(NotificationChannel)
            .where(NotificationChannel.user_id == current_user.id)
            .order_by(NotificationChannel.created_at.desc())
        )
    ).all()
    return [NotificationChannelResponse.model_validate(ch) for ch in rows]


@router.post(
    "/channels",
    response_model=NotificationChannelResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_channel(
    request: Request,
    payload: NotificationChannelCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NotificationChannelResponse:
    """Create a notification channel, encrypting webhook URLs or SMTP passwords at rest."""
    try:
        encrypted_config, masked_destination = build_channel_secrets_and_mask(
            provider=payload.provider,
            webhook_url=payload.webhook_url,
            recipient_email=str(payload.recipient_email) if payload.recipient_email else None,
            smtp_host=payload.smtp_host,
            smtp_port=payload.smtp_port,
            smtp_username=payload.smtp_username,
            smtp_password=payload.smtp_password,
            smtp_use_tls=payload.smtp_use_tls,
            settings=settings,
        )
    except (SSRFError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    channel = NotificationChannel(
        user_id=current_user.id,
        name=payload.name.strip(),
        provider=payload.provider,
        is_enabled=payload.is_enabled,
        encrypted_config=encrypted_config,
        masked_destination=masked_destination,
    )
    db.add(channel)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="notification_channel.create",
        resource_type="notification_channel",
        resource_id=str(channel.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"provider": channel.provider},
    )
    await db.commit()
    await db.refresh(channel)
    return NotificationChannelResponse.model_validate(channel)


@router.patch("/channels/{channel_id}", response_model=NotificationChannelResponse)
async def update_channel(
    channel_id: uuid.UUID,
    request: Request,
    payload: NotificationChannelUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NotificationChannelResponse:
    """Update notification channel metadata or rotate stored credentials."""
    channel = await _get_owned_channel(db, channel_id, current_user.id)
    if payload.name is not None:
        channel.name = payload.name.strip()
    if payload.is_enabled is not None:
        channel.is_enabled = payload.is_enabled

    existing = decrypt_json_secret(channel.encrypted_config, settings=settings)
    secret_changed = any(
        val is not None
        for val in (
            payload.webhook_url,
            payload.recipient_email,
            payload.smtp_host,
            payload.smtp_port,
            payload.smtp_username,
            payload.smtp_password,
            payload.smtp_use_tls,
        )
    )
    if secret_changed:
        try:
            encrypted_config, masked_destination = build_channel_secrets_and_mask(
                provider=channel.provider,
                webhook_url=payload.webhook_url or existing.get("webhook_url"),
                recipient_email=(
                    str(payload.recipient_email)
                    if payload.recipient_email
                    else existing.get("recipient_email")
                ),
                smtp_host=(
                    payload.smtp_host
                    if payload.smtp_host is not None
                    else existing.get("smtp_host")
                ),
                smtp_port=(
                    payload.smtp_port
                    if payload.smtp_port is not None
                    else existing.get("smtp_port", 587)
                ),
                smtp_username=(
                    payload.smtp_username
                    if payload.smtp_username is not None
                    else existing.get("smtp_username")
                ),
                smtp_password=(
                    payload.smtp_password
                    if payload.smtp_password is not None
                    else existing.get("smtp_password")
                ),
                smtp_use_tls=(
                    payload.smtp_use_tls
                    if payload.smtp_use_tls is not None
                    else bool(existing.get("smtp_use_tls", True))
                ),
                settings=settings,
            )
        except (SSRFError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
        channel.encrypted_config = encrypted_config
        channel.masked_destination = masked_destination

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="notification_channel.update",
        resource_type="notification_channel",
        resource_id=str(channel.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(channel)
    return NotificationChannelResponse.model_validate(channel)


@router.delete("/channels/{channel_id}", response_model=MessageResponse)
async def delete_channel(
    channel_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an owned notification channel."""
    channel = await _get_owned_channel(db, channel_id, current_user.id)
    await record_audit_log(
        db,
        user_id=current_user.id,
        action="notification_channel.delete",
        resource_type="notification_channel",
        resource_id=str(channel.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.delete(channel)
    await db.commit()
    return MessageResponse(message="Notification channel deleted")


@router.post("/channels/{channel_id}/test", response_model=NotificationEventResponse)
@limiter.limit("5/minute")
async def test_channel(
    channel_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationEventResponse:
    """Queue a test notification for an owned enabled channel."""
    channel = await _get_owned_channel(db, channel_id, current_user.id)
    if not channel.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Enable channel before sending a test notification",
        )

    event = NotificationEvent(
        user_id=current_user.id,
        channel_id=channel.id,
        event_type="test",
        status="queued",
        payload_summary=(
            f"Test Notification ({channel.name}) | {channel.provider} | Manual test check"
        ),
    )
    db.add(event)
    await db.flush()
    await record_audit_log(
        db,
        user_id=current_user.id,
        action="notification_channel.test",
        resource_type="notification_channel",
        resource_id=str(channel.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(event)

    try:
        deliver_notification.delay(str(event.id))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Background notification queue unavailable",
        ) from exc

    await db.refresh(event)
    return NotificationEventResponse.model_validate(event)


@router.get("/events", response_model=PaginatedResponse[NotificationEventResponse])
async def list_notification_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[NotificationEventResponse]:
    """List notification delivery events belonging to the authenticated user."""
    total = int(
        await db.scalar(
            select(func.count(NotificationEvent.id)).where(
                NotificationEvent.user_id == current_user.id
            )
        )
        or 0
    )
    items = (
        await db.scalars(
            select(NotificationEvent)
            .where(NotificationEvent.user_id == current_user.id)
            .order_by(NotificationEvent.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[NotificationEventResponse](
        items=[NotificationEventResponse.model_validate(ev) for ev in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
