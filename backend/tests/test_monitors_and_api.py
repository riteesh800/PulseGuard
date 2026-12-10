"""API tests for monitor CRUD, filtering, history, health probes, and metrics protection."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.models.monitor import MonitorCheck


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"ops-{uuid.uuid4().hex[:8]}@example.com",
            "full_name": "Ops Engineer",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_monitor_crud_filter_sort_pause_resume_and_summary(
    async_client: AsyncClient,
    sync_session: Session,
) -> None:
    headers = await _auth_headers(async_client)

    # Create two monitors
    m1 = await async_client.post(
        "/api/v1/monitors",
        headers=headers,
        json={
            "name": "Beta Service",
            "url": "https://example.com/beta",
            "interval_seconds": 30,
            "timeout_seconds": 5,
            "latency_threshold_ms": 400,
        },
    )
    m2 = await async_client.post(
        "/api/v1/monitors",
        headers=headers,
        json={
            "name": "Alpha Demo",
            "url": "http://demo-target:8090/health",
            "interval_seconds": 10,
            "timeout_seconds": 3,
        },
    )
    assert m1.status_code == 201
    assert m2.status_code == 201
    m1_id = m1.json()["id"]
    m2_id = m2.json()["id"]

    # Sort ascending by name
    listed = await async_client.get(
        "/api/v1/monitors?sort_by=name&sort_dir=asc", headers=headers
    )
    assert listed.status_code == 200
    names = [item["name"] for item in listed.json()["items"]]
    assert names == ["Alpha Demo", "Beta Service"]

    # Pause Alpha Demo and filter by status=paused
    pause_res = await async_client.post(f"/api/v1/monitors/{m2_id}/pause", headers=headers)
    assert pause_res.status_code == 200
    assert pause_res.json()["is_paused"] is True
    assert pause_res.json()["status"] == "paused"

    paused_list = await async_client.get("/api/v1/monitors?status=paused", headers=headers)
    assert paused_list.json()["total"] == 1
    assert paused_list.json()["items"][0]["id"] == m2_id

    # Resume Alpha Demo
    resume_res = await async_client.post(f"/api/v1/monitors/{m2_id}/resume", headers=headers)
    assert resume_res.status_code == 200
    assert resume_res.json()["is_paused"] is False
    assert resume_res.json()["status"] == "pending"

    # Insert persisted checks for m1 and verify summary + pagination + overview
    now = datetime.now(UTC)
    for idx, (ok, rt) in enumerate([(True, 100.0), (True, 200.0), (False, 500.0), (True, 150.0)]):
        sync_session.add(
            MonitorCheck(
                monitor_id=uuid.UUID(m1_id),
                checked_at=now - timedelta(minutes=idx),
                success=ok,
                is_degraded=False,
                status_code=200 if ok else 503,
                response_time_ms=rt,
                response_size_bytes=64,
            )
        )
    sync_session.commit()

    checks_page = await async_client.get(
        f"/api/v1/monitors/{m1_id}/checks?page=1&page_size=2", headers=headers
    )
    assert checks_page.status_code == 200
    assert checks_page.json()["total"] == 4
    assert checks_page.json()["total_pages"] == 2
    assert len(checks_page.json()["items"]) == 2

    summary = await async_client.get(f"/api/v1/monitors/{m1_id}/summary", headers=headers)
    assert summary.status_code == 200
    sdata = summary.json()
    assert sdata["total_checks"] == 4
    assert sdata["successful_checks"] == 3
    assert sdata["uptime_percentage"] == 75.0
    assert sdata["avg_response_time_ms"] == 237.5

    overview = await async_client.get("/api/v1/monitors/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["total_monitors"] == 2
    assert len(overview.json()["recent_checks"]) == 4

    # ML anomaly & outage risk endpoint
    risk_res = await async_client.get(f"/api/v1/monitors/{m1_id}/risk", headers=headers)
    assert risk_res.status_code == 200
    rdata = risk_res.json()
    assert rdata["monitor_id"] == m1_id
    assert 0.0 <= rdata["risk_score"] <= 1.0
    assert rdata["risk_level"] in {"low", "elevated", "high_risk"}
    assert rdata["evaluated_checks"] == 4

    # Delete monitor
    del_res = await async_client.delete(f"/api/v1/monitors/{m1_id}", headers=headers)
    assert del_res.status_code == 200
    assert (await async_client.get(f"/api/v1/monitors/{m1_id}", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_health_endpoints_and_protected_metrics(async_client: AsyncClient) -> None:
    live = await async_client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    ready = await async_client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "ok", "redis": "ok"}

    # Unauthenticated /metrics rejected when token configured
    no_auth_metrics = await async_client.get("/metrics")
    assert no_auth_metrics.status_code == 401

    wrong_auth_metrics = await async_client.get(
        "/metrics", headers={"Authorization": "Bearer wrong-token"}
    )
    assert wrong_auth_metrics.status_code == 401

    ok_metrics = await async_client.get(
        "/metrics", headers={"Authorization": "Bearer test-metrics-token-12345"}
    )
    assert ok_metrics.status_code == 200
    assert "pulseguard_http_requests_total" in ok_metrics.text


@pytest.mark.asyncio
async def test_oversized_request_rejected_and_security_headers_present(
    async_client: AsyncClient,
) -> None:
    res = await async_client.get("/health/live")
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in res.headers

    big_res = await async_client.post(
        "/api/v1/auth/login",
        content=b"x" * 1_100_000,
        headers={"Content-Type": "application/json"},
    )
    assert big_res.status_code == 413


@pytest.mark.asyncio
async def test_spa_static_serving_mode(
    test_db_urls: tuple[str, str],
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pathlib import Path

    from httpx import ASGITransport

    from app.core.config import get_settings
    from app.main import create_app

    dist_dir = Path(str(tmp_path)) / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<html><body>PulseGuard SPA</body></html>", encoding="utf-8"
    )

    monkeypatch.setenv("SERVE_FRONTEND_DIST", "true")
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    get_settings.cache_clear()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        root_res = await client.get("/")
        assert root_res.status_code == 200
        assert "PulseGuard SPA" in root_res.text

        route_res = await client.get("/monitors")
        assert route_res.status_code == 200
        assert "PulseGuard SPA" in route_res.text

        api_missing = await client.get("/api/v1/does-not-exist")
        assert api_missing.status_code == 404

    get_settings.cache_clear()
