"""User-scoped security audit log endpoint."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.audit import AuditLogResponse
from app.schemas.common import PaginatedResponse

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
async def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AuditLogResponse]:
    """List security audit logs belonging to the current user."""
    total = int(
        await db.scalar(
            select(func.count(AuditLog.id)).where(AuditLog.user_id == current_user.id)
        )
        or 0
    )
    rows = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.user_id == current_user.id)
            .order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[AuditLogResponse](
        items=[AuditLogResponse.model_validate(item) for item in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
