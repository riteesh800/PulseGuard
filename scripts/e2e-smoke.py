#!/usr/bin/env python3
"""Repeatable live-stack end-to-end smoke test against running Compose/local services.

Usage:
    python scripts/e2e-smoke.py
"""

from __future__ import annotations

import os
import sys
import time
import uuid

import httpx

API_URL = os.getenv("PULSEGUARD_API_URL", "http://localhost:8000")
DEMO_URL = os.getenv("PULSEGUARD_DEMO_URL", "http://localhost:8090")
DEMO_MONITOR_TARGET = os.getenv("PULSEGUARD_DEMO_TARGET_IN_DOCKER", "http://demo-target:8090")
DEMO_SECRET = os.getenv("DEMO_REMEDIATION_SECRET", "dev-only-demo-remediation-hmac-secret")


def wait_for_ready() -> None:
    for _ in range(30):
        try:
            r = httpx.get(f"{API_URL}/health/ready", timeout=3.0)
            d = httpx.get(f"{DEMO_URL}/status", timeout=3.0)
            if r.status_code == 200 and d.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(2)
    print("ERROR: PulseGuard API or demo-target did not become ready in time.", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    wait_for_ready()
    email = f"smoke-{uuid.uuid4().hex[:8]}@pulseguard.local"
    password = f"SmokePass!{uuid.uuid4().hex[:8]}"

    with httpx.Client(base_url=API_URL, timeout=10.0) as api:
        reg = api.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "Smoke Tester", "password": password},
        )
        reg.raise_for_status()
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        chan = api.post(
            "/api/v1/notifications/channels",
            headers=headers,
            json={"name": "Smoke Console", "provider": "console"},
        )
        chan.raise_for_status()

        mon = api.post(
            "/api/v1/monitors",
            headers=headers,
            json={
                "name": "Demo Target Live Smoke",
                "url": f"{DEMO_MONITOR_TARGET}/health",
                "interval_seconds": 10,
                "failure_threshold": 2,
                "recovery_threshold": 1,
            },
        )
        mon.raise_for_status()
        monitor_id = mon.json()["id"]

        rem = api.post(
            "/api/v1/remediations",
            headers=headers,
            json={
                "monitor_id": monitor_id,
                "name": "Demo Auto-Heal",
                "webhook_url": f"{DEMO_MONITOR_TARGET}/remediate",
                "hmac_secret": DEMO_SECRET,
                "cooldown_seconds": 30,
                "max_actions_per_hour": 5,
            },
        )
        rem.raise_for_status()
        api.post(
            f"/api/v1/remediations/{rem.json()['id']}/enable",
            headers=headers,
            json={"confirmed": True},
        ).raise_for_status()

        # Ensure healthy check passes
        httpx.post(f"{DEMO_URL}/control/mode", json={"mode": "healthy"}).raise_for_status()
        api.post(f"/api/v1/monitors/{monitor_id}/trigger-check", headers=headers).raise_for_status()
        time.sleep(3)
        assert api.get(f"/api/v1/monitors/{monitor_id}", headers=headers).json()["status"] == "up"

        # Simulate controlled outage -> 2 checks -> incident + remediation restores demo-target
        httpx.post(f"{DEMO_URL}/control/mode", json={"mode": "down"}).raise_for_status()
        for _ in range(2):
            api.post(
                f"/api/v1/monitors/{monitor_id}/trigger-check", headers=headers
            ).raise_for_status()
            time.sleep(2)

        time.sleep(3)
        # Trigger final check after remediation restores demo-target
        api.post(f"/api/v1/monitors/{monitor_id}/trigger-check", headers=headers).raise_for_status()
        time.sleep(3)

        final_state = api.get(f"/api/v1/monitors/{monitor_id}", headers=headers).json()["status"]
        rem_events = api.get("/api/v1/remediations/events", headers=headers).json()
        print("Final monitor state:", final_state)
        print("Remediation events recorded:", rem_events["total"])
        assert final_state == "up"
        assert rem_events["total"] >= 1


if __name__ == "__main__":
    main()
