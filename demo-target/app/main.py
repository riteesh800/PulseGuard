"""Controlled, isolated HTTP demo target with outage switch and signed remediation receiver."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

ModeType = Literal["healthy", "degraded", "down"]

MAX_TIMESTAMP_SKEW_SECONDS = 300


def get_remediation_secret() -> str:
    return os.getenv("DEMO_REMEDIATION_SECRET", "dev-only-demo-remediation-hmac-secret")


def get_control_token() -> str:
    return os.getenv("DEMO_CONTROL_TOKEN", "")


@dataclass
class TargetState:
    mode: ModeType = "healthy"
    latency_ms: int = 800
    remediation_should_fail: bool = False
    remediation_count: int = 0
    seen_event_ids: deque[str] = field(default_factory=lambda: deque(maxlen=500))
    recent_events: deque[dict[str, object]] = field(default_factory=lambda: deque(maxlen=50))


state = TargetState()
app = FastAPI(title="PulseGuard Demo Target", version="0.1.0")


class ControlModeRequest(BaseModel):
    mode: ModeType = "healthy"
    latency_ms: int = Field(default=800, ge=0, le=15000)
    remediation_should_fail: bool = False


def _verify_signature(
    secret: str, timestamp: str, event_id: str, body: bytes, signature_header: str
) -> bool:
    message = f"{timestamp}.{event_id}.".encode() + body
    expected = "sha256=" + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    """Minimal HTML control panel for live classroom/review demonstrations."""
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>PulseGuard Demo Target Control</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 700px; margin: 2rem auto; padding: 0 1rem; background: #0f172a; color: #e2e8f0; }
    button { margin: 0.25rem; padding: 0.6rem 1rem; border: 0; border-radius: 6px; cursor: pointer; font-weight: 600; }
    .ok { background: #10b981; color: #022c22; }
    .warn { background: #f59e0b; color: #451a03; }
    .err { background: #ef4444; color: #fff; }
    pre { background: #1e293b; padding: 1rem; border-radius: 8px; overflow-x: auto; }
  </style>
</head>
<body>
  <h1>PulseGuard Controlled Demo Target</h1>
  <p>Isolated target service with no host or container control access.</p>
  <div>
    <button class="ok" onclick="setMode('healthy', false)">Set Healthy (200)</button>
    <button class="warn" onclick="setMode('degraded', false)">Set Degraded (+800ms)</button>
    <button class="err" onclick="setMode('down', false)">Simulate Outage (503)</button>
    <button class="err" onclick="setMode('down', true)">Outage + Fail Remediation</button>
  </div>
  <h3>Current Status</h3>
  <pre id="out">Loading...</pre>
  <script>
    async function refresh() {
      const r = await fetch('/status');
      document.getElementById('out').textContent = JSON.stringify(await r.json(), null, 2);
    }
    async function setMode(mode, failRem) {
      await fetch('/control/mode', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({mode, latency_ms: 800, remediation_should_fail: failRem})
      });
      await refresh();
    }
    refresh();
    setInterval(refresh, 3000);
  </script>
</body>
</html>"""


@app.get("/health")
async def health() -> JSONResponse:
    """Simulated health endpoint monitored by PulseGuard."""
    if state.mode == "down":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unhealthy", "mode": state.mode},
        )
    if state.mode == "degraded":
        await asyncio.sleep(state.latency_ms / 1000.0)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "degraded", "mode": state.mode, "latency_ms": state.latency_ms},
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "healthy", "mode": state.mode},
    )


@app.get("/status")
async def get_status() -> dict[str, object]:
    """Return current target simulation state and recent remediation receipts."""
    return {
        "mode": state.mode,
        "latency_ms": state.latency_ms,
        "remediation_should_fail": state.remediation_should_fail,
        "remediation_count": state.remediation_count,
        "recent_events": list(state.recent_events),
    }


@app.post("/control/mode")
async def set_mode(
    payload: ControlModeRequest,
    x_demo_control_token: str | None = Header(default=None),
) -> dict[str, object]:
    """Switch the isolated in-memory target mode for demonstrations."""
    required_token = get_control_token()
    if required_token and (
        not x_demo_control_token
        or not hmac.compare_digest(x_demo_control_token, required_token)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid control token")

    state.mode = payload.mode
    state.latency_ms = payload.latency_ms
    state.remediation_should_fail = payload.remediation_should_fail
    return {
        "mode": state.mode,
        "latency_ms": state.latency_ms,
        "remediation_should_fail": state.remediation_should_fail,
    }


@app.post("/remediate")
async def remediate(
    request: Request,
    x_pulseguard_timestamp: str | None = Header(default=None),
    x_pulseguard_event_id: str | None = Header(default=None),
    x_pulseguard_signature: str | None = Header(default=None),
) -> JSONResponse:
    """Verify PulseGuard HMAC-SHA256 webhook signature and safely restore in-memory health."""
    if not x_pulseguard_timestamp or not x_pulseguard_event_id or not x_pulseguard_signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing PulseGuard signature headers",
        )

    try:
        ts_val = int(x_pulseguard_timestamp)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid timestamp header"
        ) from exc

    if abs(int(time.time()) - ts_val) > MAX_TIMESTAMP_SKEW_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Timestamp outside replay window"
        )

    body = await request.body()
    if not _verify_signature(
        get_remediation_secret(),
        x_pulseguard_timestamp,
        x_pulseguard_event_id,
        body,
        x_pulseguard_signature,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature"
        )

    if x_pulseguard_event_id in state.seen_event_ids:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Duplicate event_id rejected"
        )
    state.seen_event_ids.append(x_pulseguard_event_id)

    if state.remediation_should_fail:
        event_record = {
            "event_id": x_pulseguard_event_id,
            "timestamp": ts_val,
            "outcome": "failed",
        }
        state.recent_events.appendleft(event_record)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "remediation_failed", "event_id": x_pulseguard_event_id},
        )

    previous_mode = state.mode
    state.mode = "healthy"
    state.remediation_count += 1
    state.recent_events.appendleft(
        {
            "event_id": x_pulseguard_event_id,
            "timestamp": ts_val,
            "previous_mode": previous_mode,
            "outcome": "remediated",
        }
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "remediated",
            "previous_mode": previous_mode,
            "new_mode": state.mode,
            "event_id": x_pulseguard_event_id,
        },
    )
