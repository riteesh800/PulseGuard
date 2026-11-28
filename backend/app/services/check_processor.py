"""Idempotent check persistence, incident state transitions, and side-effect queuing."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.metrics import (
    MONITOR_CHECK_DURATION_SECONDS,
    MONITOR_CHECKS_TOTAL,
    OPEN_INCIDENTS_GAUGE,
)
from app.models.incident import Incident
from app.models.monitor import Monitor, MonitorCheck
from app.models.notification import NotificationChannel, NotificationEvent
from app.models.remediation import RemediationConfig, RemediationEvent
from app.monitoring.probe import ProbeResult


@dataclass(slots=True)
class EvaluationResult:
    """Summary of state transitions and queued async side effects for a check."""

    check: MonitorCheck
    duplicate_skipped: bool = False
    opened_incident_id: uuid.UUID | None = None
    resolved_incident_id: uuid.UUID | None = None
    queued_notification_ids: list[uuid.UUID] = field(default_factory=list)
    queued_remediation_id: uuid.UUID | None = None


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def record_check_and_evaluate_state(
    session: Session,
    monitor: Monitor,
    probe: ProbeResult,
    *,
    dispatch_id: uuid.UUID | None = None,
    checked_at: datetime | None = None,
) -> EvaluationResult:
    """Persist check result and apply idempotent incident/notification/remediation rules."""
    now = _ensure_utc(checked_at or datetime.now(UTC))

    # Idempotency guard against duplicate Celery task deliveries
    if dispatch_id is not None:
        existing_check = session.scalar(
            select(MonitorCheck).where(MonitorCheck.dispatch_id == dispatch_id)
        )
        if existing_check is not None:
            return EvaluationResult(check=existing_check, duplicate_skipped=True)

    check = MonitorCheck(
        monitor_id=monitor.id,
        dispatch_id=dispatch_id,
        checked_at=now,
        success=probe.success,
        is_degraded=probe.is_degraded,
        status_code=probe.status_code,
        response_time_ms=probe.response_time_ms,
        response_size_bytes=probe.response_size_bytes,
        error_category=probe.error_category,
        error_detail=probe.error_detail,
    )
    session.add(check)
    session.flush()

    monitor.last_checked_at = now
    monitor.last_status_code = probe.status_code
    monitor.last_response_time_ms = probe.response_time_ms
    monitor.last_error = probe.error_detail

    outcome_label = "degraded" if (probe.success and probe.is_degraded) else (
        "up" if probe.success else "down"
    )
    MONITOR_CHECKS_TOTAL.labels(
        outcome=outcome_label,
        error_category=probe.error_category or "none",
    ).inc()
    if probe.response_time_ms is not None:
        MONITOR_CHECK_DURATION_SECONDS.labels(outcome=outcome_label).observe(
            probe.response_time_ms / 1000.0
        )

    result = EvaluationResult(check=check)

    if monitor.is_paused:
        session.commit()
        return result

    open_incident = session.scalar(
        select(Incident).where(
            Incident.monitor_id == monitor.id,
            Incident.incident_type == "availability",
            Incident.status == "open",
        )
    )

    if not probe.success:
        monitor.consecutive_failures += 1
        monitor.consecutive_successes = 0

        if monitor.consecutive_failures >= monitor.failure_threshold:
            monitor.status = "down"
            if open_incident is None:
                trigger = (
                    f"{monitor.consecutive_failures} consecutive failed check(s): "
                    f"{probe.error_category or 'error'}"
                )
                incident = Incident(
                    monitor_id=monitor.id,
                    user_id=monitor.user_id,
                    status="open",
                    incident_type="availability",
                    trigger_condition=trigger[:255],
                    opening_check_id=check.id,
                    started_at=now,
                    failure_count=monitor.consecutive_failures,
                )
                session.add(incident)
                session.flush()
                result.opened_incident_id = incident.id

                # Queue notifications across all enabled channels for the owner
                channels = session.scalars(
                    select(NotificationChannel).where(
                        NotificationChannel.user_id == monitor.user_id,
                        NotificationChannel.is_enabled.is_(True),
                    )
                ).all()
                for channel in channels:
                    notif = NotificationEvent(
                        user_id=monitor.user_id,
                        channel_id=channel.id,
                        incident_id=incident.id,
                        monitor_id=monitor.id,
                        event_type="incident_opened",
                        dedup_key=f"incident:{incident.id}:opened:{channel.id}",
                        status="queued",
                        payload_summary=(
                            f"{monitor.name} | {monitor.url} | {trigger}"
                        ),
                    )
                    session.add(notif)
                    session.flush()
                    result.queued_notification_ids.append(notif.id)

                # Queue controlled remediation if explicitly enabled and confirmed
                rem_config = session.scalar(
                    select(RemediationConfig).where(RemediationConfig.monitor_id == monitor.id)
                )
                if (
                    rem_config is not None
                    and rem_config.is_enabled
                    and rem_config.confirmed_by_user
                    and rem_config.trigger_on == "down"
                ):
                    rem_event = RemediationEvent(
                        user_id=monitor.user_id,
                        remediation_config_id=rem_config.id,
                        monitor_id=monitor.id,
                        incident_id=incident.id,
                        trigger_reason=trigger[:255],
                        status="queued",
                    )
                    session.add(rem_event)
                    session.flush()
                    result.queued_remediation_id = rem_event.id
            else:
                open_incident.failure_count = max(
                    open_incident.failure_count, monitor.consecutive_failures
                )
    else:
        monitor.consecutive_successes += 1
        monitor.consecutive_failures = 0
        target_state = "degraded" if probe.is_degraded else "up"

        if open_incident is not None:
            if monitor.consecutive_successes >= monitor.recovery_threshold:
                started = _ensure_utc(open_incident.started_at)
                open_incident.status = "resolved"
                open_incident.closing_check_id = check.id
                open_incident.resolved_at = now
                open_incident.duration_seconds = max(0, int((now - started).total_seconds()))
                result.resolved_incident_id = open_incident.id
                monitor.status = target_state

                channels = session.scalars(
                    select(NotificationChannel).where(
                        NotificationChannel.user_id == monitor.user_id,
                        NotificationChannel.is_enabled.is_(True),
                    )
                ).all()
                for channel in channels:
                    notif = NotificationEvent(
                        user_id=monitor.user_id,
                        channel_id=channel.id,
                        incident_id=open_incident.id,
                        monitor_id=monitor.id,
                        event_type="incident_resolved",
                        dedup_key=f"incident:{open_incident.id}:resolved:{channel.id}",
                        status="queued",
                        payload_summary=(
                            f"{monitor.name} | {monitor.url} | "
                            f"Recovered after {open_incident.duration_seconds}s"
                        ),
                    )
                    session.add(notif)
                    session.flush()
                    result.queued_notification_ids.append(notif.id)
            else:
                # Keep DOWN state until recovery threshold is satisfied
                monitor.status = "down"
        else:
            monitor.status = target_state

    open_count = session.scalar(
        select(func.count(Incident.id)).where(Incident.status == "open")
    ) or 0
    OPEN_INCIDENTS_GAUGE.set(open_count)

    session.commit()
    return result
