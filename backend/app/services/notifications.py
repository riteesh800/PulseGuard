"""Pluggable notification providers (Console/Mock, Slack, Discord, SMTP) and delivery logic."""

from __future__ import annotations

import asyncio
import smtplib
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.async_helpers import run_sync
from app.core.config import Settings, get_settings
from app.core.metrics import NOTIFICATIONS_TOTAL
from app.core.security import (
    decrypt_json_secret,
    encrypt_json_secret,
    mask_email,
    mask_url,
)
from app.models.notification import NotificationChannel, NotificationEvent
from app.monitoring.ssrf import SSRFError, build_ssrf_safe_client, validate_target_url

logger = structlog.get_logger(__name__)

# In-process trace buffer for console/mock notifications during local demos & tests.
CONSOLE_NOTIFICATION_LOG: list[dict[str, Any]] = []


@dataclass(slots=True)
class NotificationPayload:
    """Standardized notification payload independent of provider."""

    event_type: str
    monitor_name: str
    monitor_url: str
    summary: str
    timestamp_iso: str
    diagnostic: str


@dataclass(slots=True)
class DeliveryOutcome:
    """Result returned by a notification provider."""

    success: bool
    error_message: str | None = None


class NotificationProvider(ABC):
    """Abstract interface all notification providers must implement."""

    @abstractmethod
    async def send(
        self,
        config: dict[str, Any],
        payload: NotificationPayload,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> DeliveryOutcome:
        """Send a notification payload using provider-specific configuration."""


class ConsoleNotificationProvider(NotificationProvider):
    """Local credential-free notification provider logging structured notifications."""

    async def send(
        self,
        config: dict[str, Any],
        payload: NotificationPayload,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> DeliveryOutcome:
        record = {
            "provider": "console",
            "event_type": payload.event_type,
            "monitor_name": payload.monitor_name,
            "monitor_url": payload.monitor_url,
            "summary": payload.summary,
            "timestamp": payload.timestamp_iso,
            "diagnostic": payload.diagnostic,
        }
        CONSOLE_NOTIFICATION_LOG.append(record)
        if len(CONSOLE_NOTIFICATION_LOG) > 200:
            del CONSOLE_NOTIFICATION_LOG[:-200]
        logger.info("console_notification_dispatched", **record)
        return DeliveryOutcome(success=True)


class WebhookNotificationProvider(NotificationProvider):
    """Shared SSRF-safe webhook delivery base for Slack and Discord."""

    provider_name: str = "webhook"

    def build_body(self, payload: NotificationPayload) -> dict[str, Any]:
        raise NotImplementedError

    async def send(
        self,
        config: dict[str, Any],
        payload: NotificationPayload,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> DeliveryOutcome:
        webhook_url = str(config.get("webhook_url", ""))
        try:
            validate_target_url(webhook_url, settings=settings, resolve_dns=(transport is None))
        except SSRFError as exc:
            return DeliveryOutcome(
                success=False, error_message=f"Blocked webhook URL: {exc.message}"
            )

        body = self.build_body(payload)
        client = (
            httpx.AsyncClient(transport=transport, timeout=5.0)
            if transport is not None
            else build_ssrf_safe_client(timeout_seconds=5.0, settings=settings)
        )
        try:
            async with client:
                response = await client.post(webhook_url, json=body)
            if 200 <= response.status_code < 300:
                return DeliveryOutcome(success=True)
            return DeliveryOutcome(
                success=False,
                error_message=f"{self.provider_name} returned HTTP {response.status_code}",
            )
        except Exception as exc:
            return DeliveryOutcome(
                success=False,
                error_message=f"{self.provider_name} delivery failed: {type(exc).__name__}",
            )


class SlackNotificationProvider(WebhookNotificationProvider):
    """Slack Incoming Webhook adapter."""

    provider_name = "slack"

    def build_body(self, payload: NotificationPayload) -> dict[str, Any]:
        return {
            "text": (
                f"*[PulseGuard]* `{payload.event_type}` — *{payload.monitor_name}*\n"
                f"URL: {payload.monitor_url}\n"
                f"Time (UTC): {payload.timestamp_iso}\n"
                f"Details: {payload.diagnostic}"
            )
        }


class DiscordNotificationProvider(WebhookNotificationProvider):
    """Discord Webhook adapter."""

    provider_name = "discord"

    def build_body(self, payload: NotificationPayload) -> dict[str, Any]:
        color = 0xE11D48 if payload.event_type == "incident_opened" else 0x10B981
        return {
            "content": f"[PulseGuard] {payload.event_type}: {payload.monitor_name}",
            "embeds": [
                {
                    "title": f"{payload.monitor_name} ({payload.event_type})",
                    "description": payload.summary,
                    "color": color,
                    "fields": [
                        {"name": "Target URL", "value": payload.monitor_url, "inline": False},
                        {"name": "Diagnostic", "value": payload.diagnostic, "inline": False},
                        {"name": "Timestamp (UTC)", "value": payload.timestamp_iso, "inline": True},
                    ],
                }
            ],
        }


class SMTPNotificationProvider(NotificationProvider):
    """Configurable SMTP email notification adapter."""

    def _send_sync(
        self, config: dict[str, Any], payload: NotificationPayload, settings: Settings
    ) -> None:
        host = str(config.get("smtp_host") or settings.smtp_host).strip()
        port = int(config.get("smtp_port") or settings.smtp_port)
        username = str(config.get("smtp_username") or settings.smtp_username).strip()
        password = str(config.get("smtp_password") or settings.smtp_password)
        use_tls = bool(config.get("smtp_use_tls", settings.smtp_use_tls))
        recipient = str(config.get("recipient_email", "")).strip()

        if not host:
            raise ValueError("SMTP host is not configured")
        if not recipient:
            raise ValueError("Recipient email is missing")

        msg = EmailMessage()
        msg["Subject"] = f"[PulseGuard] {payload.event_type}: {payload.monitor_name}"
        msg["From"] = settings.smtp_from_email
        msg["To"] = recipient
        msg.set_content(
            f"Event: {payload.event_type}\n"
            f"Monitor: {payload.monitor_name}\n"
            f"URL: {payload.monitor_url}\n"
            f"Timestamp (UTC): {payload.timestamp_iso}\n"
            f"Summary: {payload.summary}\n"
            f"Diagnostic: {payload.diagnostic}\n"
        )

        with smtplib.SMTP(host=host, port=port, timeout=10) as smtp:
            if use_tls:
                smtp.starttls()
            if username and password:
                smtp.login(username, password)
            smtp.send_message(msg)

    async def send(
        self,
        config: dict[str, Any],
        payload: NotificationPayload,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> DeliveryOutcome:
        try:
            await asyncio.to_thread(self._send_sync, config, payload, settings)
            return DeliveryOutcome(success=True)
        except Exception as exc:
            return DeliveryOutcome(success=False, error_message=f"SMTP error: {exc}")


PROVIDERS: dict[str, NotificationProvider] = {
    "console": ConsoleNotificationProvider(),
    "slack": SlackNotificationProvider(),
    "discord": DiscordNotificationProvider(),
    "smtp": SMTPNotificationProvider(),
}


def build_channel_secrets_and_mask(
    *,
    provider: str,
    webhook_url: str | None = None,
    recipient_email: str | None = None,
    smtp_host: str | None = None,
    smtp_port: int | None = 587,
    smtp_username: str | None = None,
    smtp_password: str | None = None,
    smtp_use_tls: bool = True,
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Validate provider parameters, encrypt secrets, and produce a masked display string."""
    cfg = settings or get_settings()
    if provider == "console":
        return encrypt_json_secret({"mode": "console"}, settings=cfg), "console://local-log"

    if provider in ("slack", "discord"):
        if not webhook_url:
            raise ValueError(f"webhook_url is required for {provider}")
        validate_target_url(webhook_url, settings=cfg, resolve_dns=False)
        encrypted = encrypt_json_secret({"webhook_url": webhook_url}, settings=cfg)
        return encrypted, mask_url(webhook_url)

    if provider == "smtp":
        if not recipient_email:
            raise ValueError("recipient_email is required for smtp")
        secret_data = {
            "recipient_email": recipient_email,
            "smtp_host": smtp_host or "",
            "smtp_port": smtp_port or 587,
            "smtp_username": smtp_username or "",
            "smtp_password": smtp_password or "",
            "smtp_use_tls": smtp_use_tls,
        }
        encrypted = encrypt_json_secret(secret_data, settings=cfg)
        return encrypted, mask_email(recipient_email)

    raise ValueError(f"Unsupported notification provider: {provider}")


def dispatch_notification_event_sync(
    session: Session,
    event_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> NotificationEvent | None:
    """Deliver a queued NotificationEvent synchronously inside a worker or test."""
    cfg = settings or get_settings()
    event = session.scalar(select(NotificationEvent).where(NotificationEvent.id == event_id))
    if event is None:
        return None
    if event.status == "sent":
        return event

    channel = session.scalar(
        select(NotificationChannel).where(NotificationChannel.id == event.channel_id)
    )
    if channel is None or not channel.is_enabled:
        event.status = "suppressed"
        event.error_message = "Channel disabled or deleted"
        session.commit()
        return event

    # Deduplicate non-test alerts sharing the same dedup_key already sent
    if event.dedup_key and event.event_type != "test":
        existing_sent = session.scalar(
            select(NotificationEvent).where(
                NotificationEvent.dedup_key == event.dedup_key,
                NotificationEvent.status == "sent",
                NotificationEvent.id != event.id,
            )
        )
        if existing_sent is not None:
            event.status = "suppressed"
            event.error_message = "Duplicate notification suppressed"
            NOTIFICATIONS_TOTAL.labels(provider=channel.provider, status="suppressed").inc()
            session.commit()
            return event

    provider = PROVIDERS.get(channel.provider)
    if provider is None:
        event.status = "failed"
        event.error_message = f"Unknown provider '{channel.provider}'"
        NOTIFICATIONS_TOTAL.labels(provider=channel.provider, status="failed").inc()
        session.commit()
        return event

    secret_config = decrypt_json_secret(channel.encrypted_config, settings=cfg)
    payload_parts = event.payload_summary.split(" | ")
    monitor_name = payload_parts[0] if len(payload_parts) > 0 else "Monitor"
    monitor_url = payload_parts[1] if len(payload_parts) > 1 else ""
    diagnostic = payload_parts[2] if len(payload_parts) > 2 else event.payload_summary

    payload = NotificationPayload(
        event_type=event.event_type,
        monitor_name=monitor_name,
        monitor_url=monitor_url,
        summary=event.payload_summary,
        timestamp_iso=datetime.now(UTC).isoformat(),
        diagnostic=diagnostic,
    )

    event.attempts += 1
    outcome = run_sync(provider.send(secret_config, payload, cfg, transport=transport))
    if outcome.success:
        event.status = "sent"
        event.sent_at = datetime.now(UTC)
        event.error_message = None
        NOTIFICATIONS_TOTAL.labels(provider=channel.provider, status="sent").inc()
    else:
        event.status = "failed"
        event.error_message = (outcome.error_message or "Delivery failed")[:500]
        NOTIFICATIONS_TOTAL.labels(provider=channel.provider, status="failed").inc()

    session.commit()
    return event
