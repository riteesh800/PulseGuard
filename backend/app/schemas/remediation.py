"""Safe webhook remediation configuration and audit schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RemediationConfigCreateRequest(BaseModel):
    """Create a controlled remediation webhook config (disabled until explicitly confirmed)."""

    monitor_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=120)
    webhook_url: str = Field(..., min_length=8, max_length=2048)
    hmac_secret: str = Field(..., min_length=16, max_length=256)
    trigger_on: Literal["down"] = "down"
    cooldown_seconds: int = Field(default=300, ge=30, le=86400)
    max_actions_per_hour: int = Field(default=6, ge=1, le=60)
    timeout_seconds: int = Field(default=5, ge=1, le=15)


class RemediationConfigUpdateRequest(BaseModel):
    """Update remediation limits or rotate webhook URL / HMAC secret."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    webhook_url: str | None = Field(default=None, min_length=8, max_length=2048)
    hmac_secret: str | None = Field(default=None, min_length=16, max_length=256)
    cooldown_seconds: int | None = Field(default=None, ge=30, le=86400)
    max_actions_per_hour: int | None = Field(default=None, ge=1, le=60)
    timeout_seconds: int | None = Field(default=None, ge=1, le=15)


class RemediationEnableRequest(BaseModel):
    """Explicit confirmation payload required to activate remediation."""

    confirmed: bool = Field(
        ...,
        description="Must be true to confirm the endpoint is owner-controlled and safe.",
    )


class RemediationConfigResponse(BaseModel):
    """Safe remediation configuration view (never exposes raw webhook URL or HMAC secret)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    monitor_id: uuid.UUID
    monitor_name: str | None = None
    name: str
    masked_webhook_url: str
    is_enabled: bool
    confirmed_by_user: bool
    confirmed_at: datetime | None
    trigger_on: str
    cooldown_seconds: int
    max_actions_per_hour: int
    timeout_seconds: int
    last_triggered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RemediationEventResponse(BaseModel):
    """Audit trail entry for remediation triggers and outcomes."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    remediation_config_id: uuid.UUID
    monitor_id: uuid.UUID
    incident_id: uuid.UUID | None
    trigger_reason: str
    status: str
    http_status_code: int | None
    attempts: int
    response_summary: str | None
    created_at: datetime
    completed_at: datetime | None
