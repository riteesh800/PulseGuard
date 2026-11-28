"""Tests for the isolated demo-target health switch and HMAC remediation verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

from app.main import app, get_remediation_secret, state
from fastapi.testclient import TestClient


def _sign(ts: str, event_id: str, body: bytes) -> str:
    msg = f"{ts}.{event_id}.".encode() + body
    return "sha256=" + hmac.new(
        get_remediation_secret().encode(), msg, hashlib.sha256
    ).hexdigest()


def test_demo_target_health_switch_and_signed_remediation() -> None:
    state.mode = "healthy"
    state.remediation_should_fail = False
    state.seen_event_ids.clear()
    client = TestClient(app)

    assert client.get("/health").status_code == 200

    res = client.post("/control/mode", json={"mode": "down", "remediation_should_fail": False})
    assert res.status_code == 200
    assert client.get("/health").status_code == 503

    # Unsigned remediation request is rejected
    assert client.post("/remediate", json={"reason": "test"}).status_code == 401

    # Valid signed remediation restores healthy mode
    ts = str(int(time.time()))
    event_id = str(uuid.uuid4())
    body = json.dumps({"reason": "down"}).encode()
    sig = _sign(ts, event_id, body)
    rem_res = client.post(
        "/remediate",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-PulseGuard-Timestamp": ts,
            "X-PulseGuard-Event-Id": event_id,
            "X-PulseGuard-Signature": sig,
        },
    )
    assert rem_res.status_code == 200
    assert rem_res.json()["new_mode"] == "healthy"
    assert client.get("/health").status_code == 200

    # Replay of same event_id is rejected
    replay_res = client.post(
        "/remediate",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-PulseGuard-Timestamp": ts,
            "X-PulseGuard-Event-Id": event_id,
            "X-PulseGuard-Signature": sig,
        },
    )
    assert replay_res.status_code == 409
