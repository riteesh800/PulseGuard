"""Monitor and check history schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MonitorCreateRequest(BaseModel):
    """Payload to create a new HTTP/HTTPS endpoint monitor."""

    name: str = Field(..., min_length=1, max_length=120)
    url: str = Field(..., min_length=8, max_length=2048)
    method: Literal["GET", "HEAD"] = "GET"
    interval_seconds: int = Field(default=60, ge=10, le=86400)
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    expected_status_codes: list[int] = Field(
        default_factory=lambda: [200], min_length=1, max_length=10
    )
    latency_threshold_ms: int | None = Field(default=None, ge=50, le=30000)
    failure_threshold: int = Field(default=2, ge=1, le=20)
    recovery_threshold: int = Field(default=1, ge=1, le=10)

    @field_validator("expected_status_codes")
    @classmethod
    def _validate_status_codes(cls, codes: list[int]) -> list[int]:
        for code in codes:
            if not 100 <= code <= 599:
                raise ValueError(f"Expected status code must be between 100 and 599, got {code}")
        return sorted(set(codes))


class MonitorUpdateRequest(BaseModel):
    """Payload to update an existing monitor configuration."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=8, max_length=2048)
    method: Literal["GET", "HEAD"] | None = None
    interval_seconds: int | None = Field(default=None, ge=10, le=86400)
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)
    expected_status_codes: list[int] | None = Field(default=None, min_length=1, max_length=10)
    latency_threshold_ms: int | None = Field(default=None, ge=50, le=30000)
    failure_threshold: int | None = Field(default=None, ge=1, le=20)
    recovery_threshold: int | None = Field(default=None, ge=1, le=10)

    @field_validator("expected_status_codes")
    @classmethod
    def _validate_status_codes(cls, codes: list[int] | None) -> list[int] | None:
        if codes is None:
            return None
        for code in codes:
            if not 100 <= code <= 599:
                raise ValueError(f"Expected status code must be between 100 and 599, got {code}")
        return sorted(set(codes))


class MonitorResponse(BaseModel):
    """Serialized monitor state and configuration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    url: str
    method: str
    interval_seconds: int
    timeout_seconds: int
    expected_status_codes: list[int]
    latency_threshold_ms: int | None
    failure_threshold: int
    recovery_threshold: int
    status: str
    is_paused: bool
    consecutive_failures: int
    consecutive_successes: int
    last_checked_at: datetime | None
    next_check_at: datetime
    last_status_code: int | None
    last_response_time_ms: float | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class MonitorCheckResponse(BaseModel):
    """Serialized individual check execution record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    monitor_id: uuid.UUID
    checked_at: datetime
    success: bool
    is_degraded: bool
    status_code: int | None
    response_time_ms: float | None
    response_size_bytes: int | None
    error_category: str | None
    error_detail: str | None


class MonitorUptimeSummary(BaseModel):
    """Computed uptime and latency stats derived from persisted checks."""

    total_checks: int
    successful_checks: int
    uptime_percentage: float | None
    avg_response_time_ms: float | None
    p95_response_time_ms: float | None


class DashboardOverviewResponse(BaseModel):
    """Dashboard overview aggregated strictly from persisted DB data."""

    total_monitors: int
    up_monitors: int
    down_monitors: int
    degraded_monitors: int
    paused_monitors: int
    pending_monitors: int
    open_incidents: int
    recent_checks: list[MonitorCheckResponse]


class MonitorRiskResponse(BaseModel):
    """ML anomaly detection & outage-risk prediction for a monitor."""

    monitor_id: uuid.UUID
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_level: Literal["low", "elevated", "high_risk"]
    is_anomalous: bool
    contributing_factors: list[str]
    model_version: str
    evaluated_checks: int = Field(..., ge=0)
    recommended_action: str
