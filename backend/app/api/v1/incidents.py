"""Global incident listing endpoint scoped to the authenticated user."""

from __future__ import annotations

import math
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.incident import IncidentResponse

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", response_model=PaginatedResponse[IncidentResponse])
async def list_incidents(
    status_filter: Literal["open", "resolved"] | None = Query(default=None, alias="status"),
    monitor_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[IncidentResponse]:
    """List incidents belonging strictly to the authenticated user."""
    filters = [Incident.user_id == current_user.id]
    if status_filter:
        filters.append(Incident.status == status_filter)
    if monitor_id:
        filters.append(Incident.monitor_id == monitor_id)

    total = int(await db.scalar(select(func.count(Incident.id)).where(*filters)) or 0)
    rows = (
        await db.execute(
            select(Incident, Monitor.name)
            .join(Monitor, Monitor.id == Incident.monitor_id)
            .where(*filters)
            .order_by(Incident.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    items: list[IncidentResponse] = []
    for inc, mon_name in rows:
        dto = IncidentResponse.model_validate(inc)
        dto.monitor_name = mon_name
        items.append(dto)

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[IncidentResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
