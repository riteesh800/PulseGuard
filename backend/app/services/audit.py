"""Audit logging helpers with automatic credential redaction."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.audit import AuditLog

_SENSITIVE_DETAIL_KEYS = ("password", "secret", "token", "webhook_url", "authorization")


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any] | None:
    if details is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in details.items():
        if any(fragment in key.lower() for fragment in _SENSITIVE_DETAIL_KEYS):
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = value
    return sanitized


async def record_audit_log(
    session: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: str = "success",
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit log entry inside an async database session."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        ip_address=ip_address,
        details=_sanitize_details(details),
    )
    session.add(entry)
    return entry


def record_audit_log_sync(
    session: Session,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: str = "success",
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit log entry inside a synchronous worker session."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        ip_address=ip_address,
        details=_sanitize_details(details),
    )
    session.add(entry)
    return entry
