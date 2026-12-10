"""Liveness, readiness, and protected Prometheus metrics endpoints."""

from __future__ import annotations

import hmac
from collections.abc import Awaitable
from typing import cast

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db

router = APIRouter(tags=["operations"])


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Process liveness probe (does not fail on temporary downstream outages)."""
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Readiness probe verifying PostgreSQL and Redis connectivity."""
    db_ok = False
    redis_ok = False

    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    try:
        client = aioredis.from_url(settings.redis_url, socket_timeout=2.0)
        try:
            await cast(Awaitable[bool], client.ping())
            redis_ok = True
        finally:
            await client.aclose()
    except Exception:
        redis_ok = False

    payload = {
        "status": "ready" if (db_ok and redis_ok) else "degraded",
        "database": "ok" if db_ok else "unavailable",
        "redis": "ok" if redis_ok else "unavailable",
    }
    code = status.HTTP_200_OK if (db_ok and redis_ok) else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content=payload)


@router.get("/metrics")
async def metrics(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Expose Prometheus metrics, guarded by bearer token when METRICS_AUTH_TOKEN is set."""
    expected_token = settings.metrics_auth_token
    if expected_token:
        auth_header = request.headers.get("authorization", "")
        provided = (
            auth_header.split(" ", 1)[1].strip()
            if auth_header.lower().startswith("bearer ")
            else ""
        )
        if not provided or not hmac.compare_digest(provided, expected_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Valid metrics bearer token required",
            )

    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
