"""End-to-end smoke test combining PulseGuard API, demo-target, incidents, alerts, and healing."""

from __future__ import annotations

import importlib.util
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.monitor import Monitor
from app.monitoring.probe import execute_http_probe
from app.services.check_processor import record_check_and_evaluate_state
from app.services.notifications import CONSOLE_NOTIFICATION_LOG, dispatch_notification_event_sync
from app.services.remediation import execute_remediation_event_sync


def _load_demo_target_module() -> Any:
    demo_main_path = Path(__file__).resolve().parents[2] / "demo-target" / "app" / "main.py"
    spec = importlib.util.spec_from_file_location("demo_target_main", demo_main_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["demo_target_main"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.asyncio
async def test_full_outage_notification_remediation_and_recovery_smoke(
    async_client: AsyncClient, sync_session: Session
) -> None:
    CONSOLE_NOTIFICATION_LOG.clear()
    demo_mod = _load_demo_target_module()
    demo_mod.state.mode = "healthy"
    demo_mod.state.remediation_should_fail = False
    demo_mod.state.seen_event_ids.clear()
    demo_transport = ASGITransport(app=demo_mod.app)
    cfg = get_settings()

    # 1. Register user
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e@example.com",
            "full_name": "E2E Operator",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    async_client.cookies.clear()
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create console notification channel + demo-target monitor + confirmed remediation
    chan = await async_client.post(
        "/api/v1/notifications/channels",
        headers=headers,
        json={"name": "Console Smoke", "provider": "console"},
    )
    assert chan.status_code == 201

    mon_res = await async_client.post(
        "/api/v1/monitors",
        headers=headers,
        json={
            "name": "Demo Target Smoke",
            "url": "http://demo-target:8090/health",
            "interval_seconds": 10,
            "failure_threshold": 2,
            "recovery_threshold": 1,
        },
    )
    assert mon_res.status_code == 201
    monitor_id = uuid.UUID(mon_res.json()["id"])

    rem_res = await async_client.post(
        "/api/v1/remediations",
        headers=headers,
        json={
            "monitor_id": str(monitor_id),
            "name": "Demo Auto-Heal",
            "webhook_url": "http://demo-target:8090/remediate",
            "hmac_secret": demo_mod.get_remediation_secret(),
            "cooldown_seconds": 30,
            "max_actions_per_hour": 5,
        },
    )
    assert rem_res.status_code == 201
    enable_res = await async_client.post(
        f"/api/v1/remediations/{rem_res.json()['id']}/enable",
        headers=headers,
        json={"confirmed": True},
    )
    assert enable_res.status_code == 200

    # 3. Healthy check -> monitor becomes UP
    mon_obj = sync_session.scalar(select(Monitor).where(Monitor.id == monitor_id))
    assert mon_obj is not None
    p_ok = await execute_http_probe(mon_obj.url, settings=cfg, transport=demo_transport)
    assert p_ok.success is True
    record_check_and_evaluate_state(sync_session, mon_obj, p_ok, dispatch_id=uuid.uuid4())
    mon_status_res = await async_client.get(f"/api/v1/monitors/{monitor_id}", headers=headers)
    assert mon_status_res.json()["status"] == "up"

    # 4. Trigger controlled outage on demo-target -> consecutive failures -> incident + alert + heal
    async with httpx.AsyncClient(
        transport=demo_transport, base_url="http://demo-target:8090"
    ) as dc:
        assert (await dc.post("/control/mode", json={"mode": "down"})).status_code == 200

    for _ in range(2):
        sync_session.refresh(mon_obj)
        p_fail = await execute_http_probe(mon_obj.url, settings=cfg, transport=demo_transport)
        assert p_fail.success is False
        ev_res = record_check_and_evaluate_state(
            sync_session, mon_obj, p_fail, dispatch_id=uuid.uuid4()
        )
        for nid in ev_res.queued_notification_ids:
            dispatch_notification_event_sync(sync_session, nid, settings=cfg)
        if ev_res.queued_remediation_id is not None:
            execute_remediation_event_sync(
                sync_session,
                ev_res.queued_remediation_id,
                settings=cfg,
                transport=demo_transport,
            )

    # Confirm incident opened, alert logged, AND signed remediation restored demo-target to healthy!
    incidents = (await async_client.get("/api/v1/incidents?status=open", headers=headers)).json()
    assert incidents["total"] == 1
    assert len(CONSOLE_NOTIFICATION_LOG) == 1
    assert CONSOLE_NOTIFICATION_LOG[0]["event_type"] == "incident_opened"
    assert demo_mod.state.mode == "healthy"

    # 5. Next check verifies recovery and closes incident
    sync_session.refresh(mon_obj)
    p_recovered = await execute_http_probe(mon_obj.url, settings=cfg, transport=demo_transport)
    assert p_recovered.success is True
    rec_res = record_check_and_evaluate_state(
        sync_session, mon_obj, p_recovered, dispatch_id=uuid.uuid4()
    )
    for nid in rec_res.queued_notification_ids:
        dispatch_notification_event_sync(sync_session, nid, settings=cfg)

    mon_recovered = await async_client.get(f"/api/v1/monitors/{monitor_id}", headers=headers)
    assert mon_recovered.json()["status"] == "up"
    open_after = await async_client.get("/api/v1/incidents?status=open", headers=headers)
    assert open_after.json()["total"] == 0
    assert len(CONSOLE_NOTIFICATION_LOG) == 2
    assert CONSOLE_NOTIFICATION_LOG[1]["event_type"] == "incident_resolved"

    rem_events = (await async_client.get("/api/v1/remediations/events", headers=headers)).json()
    assert rem_events["total"] == 1
    assert rem_events["items"][0]["status"] == "succeeded"
