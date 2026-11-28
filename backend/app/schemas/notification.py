"""Notification channel and delivery event schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

NotificationProviderType = Literal["console", "slack", "discord", "smtp"]


class NotificationChannelCreateRequest(BaseModel):
    """Create a notification provider channel with secret-safe validation."""

    name: str = Field(..., min_length=1, max_length=120)
    provider: NotificationProviderType
    is_enabled: bool = True
    webhook_url: str | None = Field(default=None, max_length=2048)
    recipient_email: EmailStr | None = None
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=255)
    smtp_use_tls: bool = True

    @model_validator(mode="after")
    def _validate_provider_fields(self) -> NotificationChannelCreateRequest:
        if self.provider in ("slack", "discord") and not self.webhook_url:
            raise ValueError(f"webhook_url is required for provider '{self.provider}'")
        if self.provider == "smtp" and not self.recipient_email:
            raise ValueError("recipient_email is required for provider 'smtp'")
        return self


class NotificationChannelUpdateRequest(BaseModel):
    """Update notification channel metadata or rotate secrets."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_enabled: bool | None = None
    webhook_url: str | None = Field(default=None, max_length=2048)
    recipient_email: EmailStr | None = None
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=255)
    smtp_use_tls: bool | None = None


class NotificationChannelResponse(BaseModel):
    """Safe notification channel response (never returns raw webhooks or SMTP passwords)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    provider: str
    is_enabled: bool
    masked_destination: str
    created_at: datetime
    updated_at: datetime


class NotificationEventResponse(BaseModel):
    """Notification delivery history record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel_id: uuid.UUID
    incident_id: uuid.UUID | None
    monitor_id: uuid.UUID | None
    event_type: str
    status: str
    attempts: int
    error_message: str | None
    payload_summary: str
    created_at: datetime
    sent_at: datetime | None
