"""Tests for incident thresholds, idempotency, notification providers, and HMAC remediation."""

from __future__ import annotations

import smtplib
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_webhook_signature
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.notification import NotificationChannel, NotificationEvent
from app.models.remediation import RemediationConfig, RemediationEvent
from app.models.user import User
from app.monitoring.probe import ProbeResult
from app.services.check_processor import record_check_and_evaluate_state
from app.services.notifications import (
    CONSOLE_NOTIFICATION_LOG,
    build_channel_secrets_and_mask,
    dispatch_notification_event_sync,
)
from app.services.remediation import execute_remediation_event_sync


def _seed_user_and_monitor(
    session: Session, *, failure_threshold: int = 2, recovery_threshold: int = 1
) -> tuple[User, Monitor]:
    user = User(
        email=f"inc-{uuid.uuid4().hex[:8]}@example.com",
        full_name="Incident Tester",
        password_hash=hash_password("StrongPass123!"),
    )
    session.add(user)
    session.flush()

    monitor = Monitor(
        user_id=user.id,
        name="Checkout API",
        url="https://api.example.com/checkout",
        interval_seconds=60,
        timeout_seconds=5,
        expected_status_codes=[200],
        latency_threshold_ms=300,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
        status="pending",
    )
    session.add(monitor)
    session.commit()
    return user, monitor


def test_incident_thresholds_idempotency_and_recovery(
    test_db_urls: tuple[str, str], sync_session: Session
) -> None:
    CONSOLE_NOTIFICATION_LOG.clear()
    cfg = get_settings()
    user, monitor = _seed_user_and_monitor(sync_session, failure_threshold=2, recovery_threshold=1)

    enc, masked = build_channel_secrets_and_mask(provider="console", settings=cfg)
    channel = NotificationChannel(
        user_id=user.id,
        name="Console Alerts",
        provider="console",
        is_enabled=True,
        encrypted_config=enc,
        masked_destination=masked,
    )
    sync_session.add(channel)
    sync_session.commit()

    fail_probe = ProbeResult(
        success=False,
        is_degraded=False,
        status_code=503,
        response_time_ms=120.0,
        response_size_bytes=32,
        error_category="status_mismatch",
        error_detail="Received HTTP 503",
    )

    # 1st failure does NOT open incident when threshold=2
    r1 = record_check_and_evaluate_state(
        sync_session, monitor, fail_probe, dispatch_id=uuid.uuid4()
    )
    assert r1.opened_incident_id is None
    assert monitor.status == "pending"
    assert monitor.consecutive_failures == 1

    # Duplicate delivery of same dispatch_id is ignored idempotently
    dup_id = uuid.uuid4()
    r2 = record_check_and_evaluate_state(sync_session, monitor, fail_probe, dispatch_id=dup_id)
    assert r2.opened_incident_id is not None
    assert monitor.status == "down"

    r2_dup = record_check_and_evaluate_state(sync_session, monitor, fail_probe, dispatch_id=dup_id)
    assert r2_dup.duplicate_skipped is True
    assert monitor.consecutive_failures == 2

    # 3rd failure does NOT open a second open incident
    r3 = record_check_and_evaluate_state(
        sync_session, monitor, fail_probe, dispatch_id=uuid.uuid4()
    )
    assert r3.opened_incident_id is None
    open_incidents = sync_session.scalars(
        select(Incident).where(Incident.monitor_id == monitor.id, Incident.status == "open")
    ).all()
    assert len(open_incidents) == 1
    assert open_incidents[0].failure_count == 3

    # Deliver queued open notification
    for nid in r2.queued_notification_ids:
        dispatch_notification_event_sync(sync_session, nid, settings=cfg)
    assert len(CONSOLE_NOTIFICATION_LOG) == 1
    assert CONSOLE_NOTIFICATION_LOG[0]["event_type"] == "incident_opened"

    # Slow success -> resolves incident and transitions to degraded
    slow_ok = ProbeResult(
        success=True,
        is_degraded=True,
        status_code=200,
        response_time_ms=650.0,
        response_size_bytes=64,
        error_category=None,
        error_detail=None,
    )
    r4 = record_check_and_evaluate_state(sync_session, monitor, slow_ok, dispatch_id=uuid.uuid4())
    assert r4.resolved_incident_id == open_incidents[0].id
    assert monitor.status == "degraded"

    for nid in r4.queued_notification_ids:
        dispatch_notification_event_sync(sync_session, nid, settings=cfg)
    assert len(CONSOLE_NOTIFICATION_LOG) == 2
    assert CONSOLE_NOTIFICATION_LOG[1]["event_type"] == "incident_resolved"


def test_slack_discord_smtp_providers_and_deduplication(
    test_db_urls: tuple[str, str],
    sync_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = get_settings()
    user, monitor = _seed_user_and_monitor(sync_session)
    captured_requests: list[tuple[str, bytes]] = []

    def _webhook_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append((str(request.url), request.content))
        return httpx.Response(status_code=200, json={"ok": True})

    mock_transport = httpx.MockTransport(_webhook_handler)

    for provider, webhook in [
        ("slack", "https://hooks.slack.com/services/T00/B00/SECRETTOKEN"),
        ("discord", "https://discord.com/api/webhooks/123456/SECRETTOKEN"),
    ]:
        enc, masked = build_channel_secrets_and_mask(
            provider=provider, webhook_url=webhook, settings=cfg
        )
        assert "SECRETTOKEN" not in masked
        assert "SECRETTOKEN" not in enc

        chan = NotificationChannel(
            user_id=user.id,
            name=f"{provider} chan",
            provider=provider,
            is_enabled=True,
            encrypted_config=enc,
            masked_destination=masked,
        )
        sync_session.add(chan)
        sync_session.flush()

        dedup_key = f"dedup-{provider}"
        ev1 = NotificationEvent(
            user_id=user.id,
            channel_id=chan.id,
            monitor_id=monitor.id,
            event_type="incident_opened",
            dedup_key=dedup_key,
            status="queued",
            payload_summary=f"{monitor.name} | {monitor.url} | Outage",
        )
        ev2 = NotificationEvent(
            user_id=user.id,
            channel_id=chan.id,
            monitor_id=monitor.id,
            event_type="incident_opened",
            dedup_key=dedup_key,
            status="queued",
            payload_summary=f"{monitor.name} | {monitor.url} | Outage",
        )
        sync_session.add_all([ev1, ev2])
        sync_session.commit()

        res1 = dispatch_notification_event_sync(
            sync_session, ev1.id, settings=cfg, transport=mock_transport
        )
        res2 = dispatch_notification_event_sync(
            sync_session, ev2.id, settings=cfg, transport=mock_transport
        )
        assert res1 is not None and res1.status == "sent"
        assert res2 is not None and res2.status == "suppressed"

    assert len(captured_requests) == 2

    # SMTP test with mocked smtplib.SMTP
    smtp_sent: list[str] = []

    class _FakeSMTP:
        def __init__(self, *_a: object, **_kw: object) -> None:
            pass

        def __enter__(self) -> _FakeSMTP:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def starttls(self) -> None:
            pass

        def login(self, *_a: object) -> None:
            pass

        def send_message(self, msg: object) -> None:
            smtp_sent.append(str(msg))

    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    smtp_enc, smtp_masked = build_channel_secrets_and_mask(
        provider="smtp",
        recipient_email="alerts@example.com",
        smtp_host="smtp.example.com",
        smtp_username="mailer",
        smtp_password="smtp-secret-value",
        settings=cfg,
    )
    assert "smtp-secret-value" not in smtp_masked
    smtp_chan = NotificationChannel(
        user_id=user.id,
        name="Email Alerts",
        provider="smtp",
        is_enabled=True,
        encrypted_config=smtp_enc,
        masked_destination=smtp_masked,
    )
    sync_session.add(smtp_chan)
    sync_session.flush()
    smtp_ev = NotificationEvent(
        user_id=user.id,
        channel_id=smtp_chan.id,
        monitor_id=monitor.id,
        event_type="test",
        status="queued",
        payload_summary="Test | smtp | Manual test",
    )
    sync_session.add(smtp_ev)
    sync_session.commit()

    smtp_res = dispatch_notification_event_sync(sync_session, smtp_ev.id, settings=cfg)
    assert smtp_res is not None and smtp_res.status == "sent"
    assert len(smtp_sent) == 1


@pytest.mark.asyncio
async def test_remediation_confirmation_hmac_cooldown_and_hourly_budget(
    async_client: AsyncClient, sync_session: Session
) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "rem@example.com",
            "full_name": "Rem Tester",
            "password": "StrongPassword123!",
        },
    )
    token = reg.json()["access_token"]
    async_client.cookies.clear()
    headers = {"Authorization": f"Bearer {token}"}

    mon = await async_client.post(
        "/api/v1/monitors",
        headers=headers,
        json={
            "name": "Demo Service",
            "url": "http://demo-target:8090/health",
            "interval_seconds": 10,
        },
    )
    monitor_id = mon.json()["id"]

    hmac_secret = "super-secret-hmac-signing-key-1234"
    rem = await async_client.post(
        "/api/v1/remediations",
        headers=headers,
        json={
            "monitor_id": monitor_id,
            "name": "Restart Demo",
            "webhook_url": "http://demo-target:8090/remediate",
            "hmac_secret": hmac_secret,
            "cooldown_seconds": 300,
            "max_actions_per_hour": 1,
        },
    )
    assert rem.status_code == 201
    rem_data = rem.json()
    assert rem_data["is_enabled"] is False
    assert rem_data["confirmed_by_user"] is False
    assert hmac_secret not in str(rem_data)
    rem_id = rem_data["id"]

    # Enabling without confirmed=true fails
    no_confirm = await async_client.post(
        f"/api/v1/remediations/{rem_id}/enable",
        headers=headers,
        json={"confirmed": False},
    )
    assert no_confirm.status_code == 422

    # Enabling with confirmed=true succeeds
    yes_confirm = await async_client.post(
        f"/api/v1/remediations/{rem_id}/enable",
        headers=headers,
        json={"confirmed": True},
    )
    assert yes_confirm.status_code == 200
    assert yes_confirm.json()["is_enabled"] is True

    # Verify HMAC signature and cooldown/budget enforcement in worker service
    cfg = get_settings()
    rem_obj = sync_session.scalar(
        select(RemediationConfig).where(RemediationConfig.id == uuid.UUID(rem_id))
    )
    assert rem_obj is not None

    verified_receipts: list[str] = []

    def _rem_receiver(request: httpx.Request) -> httpx.Response:
        ts = request.headers["X-PulseGuard-Timestamp"]
        ev_id = request.headers["X-PulseGuard-Event-Id"]
        sig = request.headers["X-PulseGuard-Signature"]
        assert verify_webhook_signature(hmac_secret, ts, ev_id, request.content, sig)
        verified_receipts.append(ev_id)
        return httpx.Response(status_code=200, json={"status": "remediated"})

    transport = httpx.MockTransport(_rem_receiver)

    ev1 = RemediationEvent(
        user_id=rem_obj.user_id,
        remediation_config_id=rem_obj.id,
        monitor_id=rem_obj.monitor_id,
        trigger_reason="Outage",
        status="queued",
    )
    sync_session.add(ev1)
    sync_session.commit()
    res1 = execute_remediation_event_sync(sync_session, ev1.id, settings=cfg, transport=transport)
    assert res1 is not None and res1.status == "succeeded"
    assert len(verified_receipts) == 1

    # Immediate 2nd trigger is skipped by cooldown
    ev2 = RemediationEvent(
        user_id=rem_obj.user_id,
        remediation_config_id=rem_obj.id,
        monitor_id=rem_obj.monitor_id,
        trigger_reason="Outage",
        status="queued",
    )
    sync_session.add(ev2)
    sync_session.commit()
    res2 = execute_remediation_event_sync(sync_session, ev2.id, settings=cfg, transport=transport)
    assert res2 is not None and res2.status == "cooldown_skipped"

    # Simulate cooldown expired -> hourly action budget (1/hr) blocks 3rd trigger
    rem_obj.last_triggered_at = datetime.now(UTC) - timedelta(minutes=10)
    ev3 = RemediationEvent(
        user_id=rem_obj.user_id,
        remediation_config_id=rem_obj.id,
        monitor_id=rem_obj.monitor_id,
        trigger_reason="Outage",
        status="queued",
    )
    sync_session.add(ev3)
    sync_session.commit()
    res3 = execute_remediation_event_sync(sync_session, ev3.id, settings=cfg, transport=transport)
    assert res3 is not None and res3.status == "rate_limited"
