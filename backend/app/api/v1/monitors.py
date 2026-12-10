"""Monitor CRUD, filtering/sorting, check history, uptime stats, and incidents."""

import math
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.ml.features import TelemetrySample
from app.ml.predictor import predict_monitor_risk
from app.models.incident import Incident
from app.models.monitor import Monitor, MonitorCheck
from app.models.user import User
from app.monitoring.ssrf import SSRFError, validate_target_url
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.incident import IncidentResponse
from app.schemas.monitor import (
    DashboardOverviewResponse,
    MonitorCheckResponse,
    MonitorCreateRequest,
    MonitorResponse,
    MonitorRiskResponse,
    MonitorUpdateRequest,
    MonitorUptimeSummary,
)
from app.services.audit import record_audit_log
from app.workers.tasks import execute_monitor_check

router = APIRouter(prefix="/monitors", tags=["monitors"])


async def _get_owned_monitor(
    db: AsyncSession, monitor_id: uuid.UUID, user_id: uuid.UUID
) -> Monitor:
    monitor = await db.scalar(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.user_id == user_id)
    )
    if monitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor not found")
    return monitor


def _validate_monitor_url_and_interval(
    url: str | None,
    interval_seconds: int | None,
    settings: Settings,
) -> None:
    if interval_seconds is not None and not (
        settings.min_monitor_interval_seconds
        <= interval_seconds
        <= settings.max_monitor_interval_seconds
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"interval_seconds must be between {settings.min_monitor_interval_seconds} "
                f"and {settings.max_monitor_interval_seconds}"
            ),
        )
    if url is not None:
        try:
            validate_target_url(url, settings=settings, resolve_dns=True)
        except SSRFError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=exc.message,
            ) from exc


@router.get("/overview", response_model=DashboardOverviewResponse)
async def get_dashboard_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DashboardOverviewResponse:
    """Return real database-derived monitor state totals, open incidents, and recent checks."""
    rows = (
        await db.execute(
            select(Monitor.status, func.count(Monitor.id))
            .where(Monitor.user_id == current_user.id)
            .group_by(Monitor.status)
        )
    ).all()
    counts = {str(state): int(cnt) for state, cnt in rows}
    total_monitors = sum(counts.values())

    open_incidents = (
        await db.scalar(
            select(func.count(Incident.id)).where(
                Incident.user_id == current_user.id,
                Incident.status == "open",
            )
        )
        or 0
    )

    recent_checks_rows = (
        await db.scalars(
            select(MonitorCheck)
            .join(Monitor, Monitor.id == MonitorCheck.monitor_id)
            .where(Monitor.user_id == current_user.id)
            .order_by(MonitorCheck.checked_at.desc())
            .limit(10)
        )
    ).all()

    return DashboardOverviewResponse(
        total_monitors=total_monitors,
        up_monitors=counts.get("up", 0),
        down_monitors=counts.get("down", 0),
        degraded_monitors=counts.get("degraded", 0),
        paused_monitors=counts.get("paused", 0),
        pending_monitors=counts.get("pending", 0),
        open_incidents=int(open_incidents),
        recent_checks=[MonitorCheckResponse.model_validate(c) for c in recent_checks_rows],
    )


@router.get("", response_model=PaginatedResponse[MonitorResponse])
async def list_monitors(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    sort_by: Literal["name", "status", "last_checked_at", "created_at"] = "created_at",
    sort_dir: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[MonitorResponse]:
    """List current user's monitors with filtering, sorting, and pagination."""
    filters = [Monitor.user_id == current_user.id]
    if status_filter:
        filters.append(Monitor.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        filters.append(Monitor.name.ilike(term) | Monitor.url.ilike(term))

    total = int(
        await db.scalar(select(func.count(Monitor.id)).where(*filters)) or 0
    )

    sort_column_map = {
        "name": Monitor.name,
        "status": Monitor.status,
        "last_checked_at": Monitor.last_checked_at,
        "created_at": Monitor.created_at,
    }
    order_col = sort_column_map[sort_by]
    order_expr = asc(order_col) if sort_dir == "asc" else desc(order_col)

    items = (
        await db.scalars(
            select(Monitor)
            .where(*filters)
            .order_by(order_expr)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[MonitorResponse](
        items=[MonitorResponse.model_validate(m) for m in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("", response_model=MonitorResponse, status_code=status.HTTP_201_CREATED)
async def create_monitor(
    request: Request,
    payload: MonitorCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MonitorResponse:
    """Create an HTTP/HTTPS endpoint monitor after SSRF & threshold validation."""
    _validate_monitor_url_and_interval(payload.url, payload.interval_seconds, settings)

    now = datetime.now(UTC)
    monitor = Monitor(
        user_id=current_user.id,
        name=payload.name.strip(),
        url=payload.url.strip(),
        method=payload.method,
        interval_seconds=payload.interval_seconds,
        timeout_seconds=payload.timeout_seconds,
        expected_status_codes=payload.expected_status_codes,
        latency_threshold_ms=payload.latency_threshold_ms,
        failure_threshold=payload.failure_threshold,
        recovery_threshold=payload.recovery_threshold,
        status="pending",
        is_paused=False,
        next_check_at=now,
    )
    db.add(monitor)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="monitor.create",
        resource_type="monitor",
        resource_id=str(monitor.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"name": monitor.name, "interval_seconds": monitor.interval_seconds},
    )
    await db.commit()
    await db.refresh(monitor)
    return MonitorResponse.model_validate(monitor)


@router.get("/{monitor_id}", response_model=MonitorResponse)
async def get_monitor(
    monitor_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorResponse:
    """Fetch details for a single owned monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    return MonitorResponse.model_validate(monitor)


@router.patch("/{monitor_id}", response_model=MonitorResponse)
async def update_monitor(
    monitor_id: uuid.UUID,
    request: Request,
    payload: MonitorUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MonitorResponse:
    """Update configuration of an owned monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    _validate_monitor_url_and_interval(payload.url, payload.interval_seconds, settings)

    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(monitor, field_name, value)

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="monitor.update",
        resource_type="monitor",
        resource_id=str(monitor.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"updated_fields": sorted(updates.keys())},
    )
    await db.commit()
    await db.refresh(monitor)
    return MonitorResponse.model_validate(monitor)


@router.post("/{monitor_id}/pause", response_model=MonitorResponse)
async def pause_monitor(
    monitor_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorResponse:
    """Pause scheduled checks for an owned monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    monitor.is_paused = True
    monitor.status = "paused"

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="monitor.pause",
        resource_type="monitor",
        resource_id=str(monitor.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(monitor)
    return MonitorResponse.model_validate(monitor)


@router.post("/{monitor_id}/resume", response_model=MonitorResponse)
async def resume_monitor(
    monitor_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorResponse:
    """Resume scheduled checks for a paused monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    monitor.is_paused = False
    monitor.status = "pending"
    monitor.next_check_at = datetime.now(UTC)

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="monitor.resume",
        resource_type="monitor",
        resource_id=str(monitor.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(monitor)
    return MonitorResponse.model_validate(monitor)


@router.post("/{monitor_id}/trigger-check", response_model=MessageResponse)
@limiter.limit("12/minute")
async def trigger_monitor_check(
    monitor_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Manually enqueue an immediate check job for an owned active monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    if monitor.is_paused:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot trigger check while monitor is paused",
        )
    try:
        execute_monitor_check.delay(str(monitor.id), str(uuid.uuid4()))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Background queue unavailable",
        ) from exc
    return MessageResponse(message="Check queued for execution")


@router.delete("/{monitor_id}", response_model=MessageResponse)
async def delete_monitor(
    monitor_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an owned monitor and cascade its history and incidents."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    await record_audit_log(
        db,
        user_id=current_user.id,
        action="monitor.delete",
        resource_type="monitor",
        resource_id=str(monitor.id),
        outcome="success",
        ip_address=request.client.host if request.client else None,
        details={"name": monitor.name},
    )
    await db.delete(monitor)
    await db.commit()
    return MessageResponse(message="Monitor deleted")


@router.get("/{monitor_id}/checks", response_model=PaginatedResponse[MonitorCheckResponse])
async def list_monitor_checks(
    monitor_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[MonitorCheckResponse]:
    """Return paginated check history for an owned monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    total = int(
        await db.scalar(
            select(func.count(MonitorCheck.id)).where(MonitorCheck.monitor_id == monitor.id)
        )
        or 0
    )
    items = (
        await db.scalars(
            select(MonitorCheck)
            .where(MonitorCheck.monitor_id == monitor.id)
            .order_by(MonitorCheck.checked_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[MonitorCheckResponse](
        items=[MonitorCheckResponse.model_validate(c) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{monitor_id}/summary", response_model=MonitorUptimeSummary)
async def get_monitor_summary(
    monitor_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorUptimeSummary:
    """Compute real uptime percentage and latency stats from persisted check history."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    checks = (
        await db.execute(
            select(MonitorCheck.success, MonitorCheck.response_time_ms)
            .where(MonitorCheck.monitor_id == monitor.id)
            .order_by(MonitorCheck.checked_at.desc())
            .limit(1000)
        )
    ).all()

    total_checks = len(checks)
    if total_checks == 0:
        return MonitorUptimeSummary(
            total_checks=0,
            successful_checks=0,
            uptime_percentage=None,
            avg_response_time_ms=None,
            p95_response_time_ms=None,
        )

    successful_checks = sum(1 for success, _ in checks if success)
    latencies = sorted(float(rt) for _, rt in checks if rt is not None)
    avg_rt = round(sum(latencies) / len(latencies), 2) if latencies else None
    p95_rt = None
    if latencies:
        idx = min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1)
        p95_rt = round(latencies[idx], 2)

    return MonitorUptimeSummary(
        total_checks=total_checks,
        successful_checks=successful_checks,
        uptime_percentage=round((successful_checks / total_checks) * 100.0, 2),
        avg_response_time_ms=avg_rt,
        p95_response_time_ms=p95_rt,
    )


@router.get("/{monitor_id}/incidents", response_model=PaginatedResponse[IncidentResponse])
async def list_monitor_incidents(
    monitor_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[IncidentResponse]:
    """Return paginated incidents belonging to a specific owned monitor."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    total = int(
        await db.scalar(
            select(func.count(Incident.id)).where(
                Incident.monitor_id == monitor.id,
                Incident.user_id == current_user.id,
            )
        )
        or 0
    )
    items = (
        await db.scalars(
            select(Incident)
            .where(Incident.monitor_id == monitor.id, Incident.user_id == current_user.id)
            .order_by(Incident.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    serialized = []
    for inc in items:
        dto = IncidentResponse.model_validate(inc)
        dto.monitor_name = monitor.name
        serialized.append(dto)

    return PaginatedResponse[IncidentResponse](
        items=serialized,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{monitor_id}/risk", response_model=MonitorRiskResponse)
async def get_monitor_risk(
    monitor_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorRiskResponse:
    """Compute ML anomaly & outage risk score from recent check telemetry."""
    monitor = await _get_owned_monitor(db, monitor_id, current_user.id)
    recent_desc = (
        await db.scalars(
            select(MonitorCheck)
            .where(MonitorCheck.monitor_id == monitor.id)
            .order_by(MonitorCheck.checked_at.desc())
            .limit(20)
        )
    ).all()
    checks_chronological = [
        TelemetrySample(
            success=chk.success,
            is_degraded=chk.is_degraded,
            response_time_ms=chk.response_time_ms,
            response_size_bytes=chk.response_size_bytes,
            status_code=chk.status_code,
        )
        for chk in reversed(recent_desc)
    ]
    prediction = predict_monitor_risk(
        checks_chronological, latency_threshold_ms=monitor.latency_threshold_ms
    )
    return MonitorRiskResponse(
        monitor_id=monitor.id,
        risk_score=prediction.risk_score,
        risk_level=prediction.risk_level,
        is_anomalous=prediction.is_anomalous,
        contributing_factors=prediction.contributing_factors,
        model_version=prediction.model_version,
        evaluated_checks=prediction.evaluated_checks,
        recommended_action=prediction.recommended_action,
    )
