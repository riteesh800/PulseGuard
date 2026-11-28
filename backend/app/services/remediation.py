"""Controlled HMAC-signed webhook remediation execution with budgets and audit logging."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.async_helpers import run_sync
from app.core.config import Settings, get_settings
from app.core.metrics import REMEDIATIONS_TOTAL
from app.core.security import decrypt_secret, sign_webhook_payload
from app.models.monitor import Monitor
from app.models.remediation import RemediationConfig, RemediationEvent
from app.monitoring.ssrf import SSRFError, build_ssrf_safe_client, validate_target_url
from app.services.audit import record_audit_log_sync


async def _post_signed_remediation(
    *,
    webhook_url: str,
    body_bytes: bytes,
    headers: dict[str, str],
    timeout_seconds: int,
    max_retries: int,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bool, int | None, int, str]:
    """Post signed remediation webhook with bounded retries on transient 5xx/network errors."""
    attempts = 0
    last_status: int | None = None
    last_summary = ""

    for attempt in range(max_retries + 1):
        attempts = attempt + 1
        client = (
            httpx.AsyncClient(transport=transport, timeout=float(timeout_seconds))
            if transport is not None
            else build_ssrf_safe_client(timeout_seconds=float(timeout_seconds), settings=settings)
        )
        try:
            async with client:
                response = await client.post(webhook_url, content=body_bytes, headers=headers)
            last_status = response.status_code
            snippet = response.text[:250].strip() if response.text else ""
            if 200 <= response.status_code < 300:
                return True, last_status, attempts, snippet or f"HTTP {last_status} OK"
            last_summary = f"HTTP {last_status}: {snippet}"[:500]
            if response.status_code < 500:
                return False, last_status, attempts, last_summary
        except Exception as exc:
            last_summary = f"{type(exc).__name__}: {exc}"[:500]

        if attempt < max_retries:
            await asyncio.sleep(min(0.5 * (2**attempt), 2.0))

    return False, last_status, attempts, last_summary or "Remediation webhook failed"


def execute_remediation_event_sync(
    session: Session,
    remediation_event_id: uuid.UUID,
    *,
    is_manual_test: bool = False,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RemediationEvent | None:
    """Validate guardrails, sign payload with HMAC-SHA256, and send remediation webhook."""
    cfg = settings or get_settings()
    event = session.scalar(
        select(RemediationEvent).where(RemediationEvent.id == remediation_event_id)
    )
    if event is None:
        return None

    config = session.scalar(
        select(RemediationConfig).where(RemediationConfig.id == event.remediation_config_id)
    )
    monitor = session.scalar(select(Monitor).where(Monitor.id == event.monitor_id))
    if config is None or monitor is None:
        event.status = "failed"
        event.response_summary = "Remediation config or monitor no longer exists"
        event.completed_at = datetime.now(UTC)
        REMEDIATIONS_TOTAL.labels(status="failed").inc()
        session.commit()
        return event

    now = datetime.now(UTC)

    if not is_manual_test:
        if not config.is_enabled or not config.confirmed_by_user:
            event.status = "failed"
            event.response_summary = "Remediation disabled or unconfirmed"
            event.completed_at = now
            REMEDIATIONS_TOTAL.labels(status="failed").inc()
            session.commit()
            return event

        # Enforce cooldown period
        if config.last_triggered_at is not None:
            last_dt = (
                config.last_triggered_at.replace(tzinfo=UTC)
                if config.last_triggered_at.tzinfo is None
                else config.last_triggered_at
            )
            elapsed = (now - last_dt).total_seconds()
            if elapsed < config.cooldown_seconds:
                event.status = "cooldown_skipped"
                event.response_summary = (
                    f"Skipped due to {config.cooldown_seconds}s cooldown "
                    f"({int(config.cooldown_seconds - elapsed)}s remaining)"
                )
                event.completed_at = now
                REMEDIATIONS_TOTAL.labels(status="cooldown_skipped").inc()
                session.commit()
                return event

        # Enforce hourly action budget
        one_hour_ago = now - timedelta(hours=1)
        recent_count = session.scalar(
            select(func.count(RemediationEvent.id)).where(
                RemediationEvent.remediation_config_id == config.id,
                RemediationEvent.id != event.id,
                RemediationEvent.created_at >= one_hour_ago,
                RemediationEvent.status.in_(["succeeded", "failed", "queued"]),
            )
        ) or 0
        if recent_count >= config.max_actions_per_hour:
            event.status = "rate_limited"
            event.response_summary = (
                f"Hourly remediation budget reached ({config.max_actions_per_hour}/hour)"
            )
            event.completed_at = now
            REMEDIATIONS_TOTAL.labels(status="rate_limited").inc()
            record_audit_log_sync(
                session,
                user_id=event.user_id,
                action="remediation.rate_limited",
                resource_type="remediation_config",
                resource_id=str(config.id),
                outcome="denied",
                details={"monitor_id": str(monitor.id), "recent_count": recent_count},
            )
            session.commit()
            return event

    webhook_url = decrypt_secret(config.encrypted_webhook_url, settings=cfg)
    hmac_secret = decrypt_secret(config.encrypted_hmac_secret, settings=cfg)

    try:
        validate_target_url(webhook_url, settings=cfg, resolve_dns=(transport is None))
    except SSRFError as exc:
        event.status = "ssrf_blocked"
        event.response_summary = f"SSRF policy blocked remediation URL: {exc.message}"
        event.completed_at = now
        REMEDIATIONS_TOTAL.labels(status="ssrf_blocked").inc()
        record_audit_log_sync(
            session,
            user_id=event.user_id,
            action="remediation.ssrf_blocked",
            resource_type="remediation_config",
            resource_id=str(config.id),
            outcome="denied",
            details={"monitor_id": str(monitor.id), "reason": exc.message},
        )
        session.commit()
        return event

    timestamp_str = str(int(now.timestamp()))
    payload_dict = {
        "event_id": str(event.event_id),
        "event_type": "remediation.test" if is_manual_test else "remediation.trigger",
        "timestamp": timestamp_str,
        "monitor_id": str(monitor.id),
        "monitor_name": monitor.name,
        "monitor_url": monitor.url,
        "incident_id": str(event.incident_id) if event.incident_id else None,
        "reason": event.trigger_reason,
    }
    body_bytes = json.dumps(payload_dict, separators=(",", ":"), sort_keys=True).encode()
    signature = sign_webhook_payload(hmac_secret, timestamp_str, str(event.event_id), body_bytes)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "PulseGuard-Remediation/1.0",
        "X-PulseGuard-Timestamp": timestamp_str,
        "X-PulseGuard-Event-Id": str(event.event_id),
        "X-PulseGuard-Signature": signature,
    }

    ok, status_code, attempts, summary = run_sync(
        _post_signed_remediation(
            webhook_url=webhook_url,
            body_bytes=body_bytes,
            headers=headers,
            timeout_seconds=config.timeout_seconds,
            max_retries=cfg.remediation_max_retries,
            settings=cfg,
            transport=transport,
        )
    )

    completed_at = datetime.now(UTC)
    event.status = "succeeded" if ok else "failed"
    event.http_status_code = status_code
    event.attempts = attempts
    event.response_summary = summary[:500]
    event.completed_at = completed_at

    if not is_manual_test:
        config.last_triggered_at = completed_at

    REMEDIATIONS_TOTAL.labels(status=event.status).inc()
    record_audit_log_sync(
        session,
        user_id=event.user_id,
        action="remediation.executed",
        resource_type="remediation_config",
        resource_id=str(config.id),
        outcome="success" if ok else "failure",
        details={
            "event_id": str(event.event_id),
            "monitor_id": str(monitor.id),
            "http_status_code": status_code,
            "is_manual_test": is_manual_test,
        },
    )
    session.commit()
    return event
