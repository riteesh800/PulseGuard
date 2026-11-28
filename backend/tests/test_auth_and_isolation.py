"""Authentication, session revocation, cookie security, and cross-user isolation tests."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


async def _register_user(client: AsyncClient, email: str, password: str = "StrongPass123!") -> str:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Test User", "password": password},
    )
    assert res.status_code == 201
    data = res.json()
    assert "password_hash" not in data["user"]
    return str(data["access_token"])


@pytest.mark.asyncio
async def test_register_login_refresh_and_logout_revocation(async_client: AsyncClient) -> None:
    reg_res = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice@Example.com",
            "full_name": "Alice Engineer",
            "password": "StrongPassword!123",
        },
    )
    assert reg_res.status_code == 201
    assert "pg_access_token" in reg_res.cookies
    assert "pg_refresh_token" in reg_res.cookies
    token = reg_res.json()["access_token"]

    # Duplicate email fails cleanly
    dup_res = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice Duplicate",
            "password": "StrongPassword!123",
        },
    )
    assert dup_res.status_code == 409

    # Wrong password returns generic error identical to missing email
    bad_pw = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword!"},
    )
    bad_email = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!"},
    )
    assert bad_pw.status_code == 401
    assert bad_email.status_code == 401
    assert bad_pw.json()["detail"] == bad_email.json()["detail"]

    # /me succeeds via cookie or bearer
    me_res = await async_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"

    # Refresh rotates tokens
    refresh_res = await async_client.post("/api/v1/auth/refresh")
    assert refresh_res.status_code == 200
    new_token = refresh_res.json()["access_token"]

    # Logout invalidates active token immediately
    logout_res = await async_client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert logout_res.status_code == 200

    # Reusing revoked token must fail with 401
    after_logout = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_cross_user_isolation_across_all_resource_categories(
    async_client: AsyncClient,
) -> None:
    token_a = await _register_user(async_client, "user_a@example.com")
    async_client.cookies.clear()
    token_b = await _register_user(async_client, "user_b@example.com")
    async_client.cookies.clear()

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a monitor, notification channel, and remediation config
    mon_res = await async_client.post(
        "/api/v1/monitors",
        headers=headers_a,
        json={"name": "Alice API", "url": "https://api.example.com/health"},
    )
    assert mon_res.status_code == 201
    monitor_id = mon_res.json()["id"]

    chan_res = await async_client.post(
        "/api/v1/notifications/channels",
        headers=headers_a,
        json={"name": "Alice Console", "provider": "console"},
    )
    assert chan_res.status_code == 201
    channel_id = chan_res.json()["id"]

    rem_res = await async_client.post(
        "/api/v1/remediations",
        headers=headers_a,
        json={
            "monitor_id": monitor_id,
            "name": "Alice Recovery",
            "webhook_url": "https://api.example.com/remediate",
            "hmac_secret": "very-secret-hmac-key-123456",
        },
    )
    assert rem_res.status_code == 201
    remediation_id = rem_res.json()["id"]

    # User B must not access or mutate ANY of User A's resources
    forbidden_gets = [
        f"/api/v1/monitors/{monitor_id}",
        f"/api/v1/monitors/{monitor_id}/checks",
        f"/api/v1/monitors/{monitor_id}/summary",
        f"/api/v1/monitors/{monitor_id}/incidents",
    ]
    for path in forbidden_gets:
        assert (await async_client.get(path, headers=headers_b)).status_code == 404

    assert (
        await async_client.patch(
            f"/api/v1/monitors/{monitor_id}", headers=headers_b, json={"name": "Hacked"}
        )
    ).status_code == 404
    for action_path in ("pause", "resume", "trigger-check"):
        res = await async_client.post(
            f"/api/v1/monitors/{monitor_id}/{action_path}", headers=headers_b
        )
        assert res.status_code == 404
    assert (
        await async_client.delete(f"/api/v1/monitors/{monitor_id}", headers=headers_b)
    ).status_code == 404

    # User B lists show 0 items
    assert (await async_client.get("/api/v1/monitors", headers=headers_b)).json()["total"] == 0
    assert (await async_client.get("/api/v1/incidents", headers=headers_b)).json()["total"] == 0
    chan_list_b = await async_client.get("/api/v1/notifications/channels", headers=headers_b)
    assert chan_list_b.json() == []
    assert (await async_client.get("/api/v1/remediations", headers=headers_b)).json() == []

    # User B cannot access User A's notification channel or remediation
    assert (
        await async_client.patch(
            f"/api/v1/notifications/channels/{channel_id}",
            headers=headers_b,
            json={"name": "Hijack"},
        )
    ).status_code == 404
    assert (
        await async_client.post(
            f"/api/v1/notifications/channels/{channel_id}/test", headers=headers_b
        )
    ).status_code == 404
    assert (
        await async_client.delete(
            f"/api/v1/notifications/channels/{channel_id}", headers=headers_b
        )
    ).status_code == 404

    assert (
        await async_client.post(
            f"/api/v1/remediations/{remediation_id}/enable",
            headers=headers_b,
            json={"confirmed": True},
        )
    ).status_code == 404
    assert (
        await async_client.post(
            f"/api/v1/remediations/{remediation_id}/test", headers=headers_b
        )
    ).status_code == 404
    assert (
        await async_client.delete(
            f"/api/v1/remediations/{remediation_id}", headers=headers_b
        )
    ).status_code == 404
