"""Explicit development seed command for local demonstration setup.

Never runs automatically on application startup; invoke explicitly via:
``python -m app.seed``
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sync_sessionmaker
from app.core.security import encrypt_secret, hash_password, mask_url
from app.models.monitor import Monitor
from app.models.notification import NotificationChannel
from app.models.remediation import RemediationConfig
from app.models.user import User
from app.services.notifications import build_channel_secrets_and_mask

logger = structlog.get_logger(__name__)


def seed_demo_data() -> None:
    """Create a sample local demo user, demo-target monitor, console channel, and remediation."""
    cfg = get_settings()
    if cfg.app_env == "production":
        raise RuntimeError("Refusing to seed demo data when APP_ENV=production")

    demo_email = os.getenv("SEED_DEMO_EMAIL", "demo@pulseguard.local").strip().lower()
    demo_password = os.getenv("SEED_DEMO_PASSWORD", "DemoPulseGuard123!")
    demo_target_url = os.getenv("SEED_DEMO_TARGET_URL", "http://demo-target:8090/health")
    demo_remediate_url = os.getenv("SEED_DEMO_REMEDIATE_URL", "http://demo-target:8090/remediate")
    demo_hmac_secret = os.getenv(
        "DEMO_REMEDIATION_SECRET", "dev-only-demo-remediation-hmac-secret"
    )

    session_factory = get_sync_sessionmaker()
    with session_factory() as session:
        user = session.scalar(select(User).where(User.email == demo_email))
        if user is None:
            user = User(
                email=demo_email,
                full_name="PulseGuard Demo Operator",
                password_hash=hash_password(demo_password),
                default_check_interval_seconds=10,
                default_timeout_seconds=5,
            )
            session.add(user)
            session.flush()
            logger.info("seed_created_demo_user", email=demo_email)

        monitor = session.scalar(
            select(Monitor).where(Monitor.user_id == user.id, Monitor.url == demo_target_url)
        )
        if monitor is None:
            monitor = Monitor(
                user_id=user.id,
                name="Demo Target Service",
                url=demo_target_url,
                method="GET",
                interval_seconds=10,
                timeout_seconds=5,
                expected_status_codes=[200],
                latency_threshold_ms=500,
                failure_threshold=2,
                recovery_threshold=1,
                status="pending",
                next_check_at=datetime.now(UTC),
            )
            session.add(monitor)
            session.flush()
            logger.info("seed_created_demo_monitor", url=demo_target_url)

        channel = session.scalar(
            select(NotificationChannel).where(
                NotificationChannel.user_id == user.id,
                NotificationChannel.provider == "console",
            )
        )
        if channel is None:
            enc, masked = build_channel_secrets_and_mask(provider="console", settings=cfg)
            channel = NotificationChannel(
                user_id=user.id,
                name="Local Console Alerts",
                provider="console",
                is_enabled=True,
                encrypted_config=enc,
                masked_destination=masked,
            )
            session.add(channel)
            logger.info("seed_created_console_notification_channel")

        rem = session.scalar(
            select(RemediationConfig).where(RemediationConfig.monitor_id == monitor.id)
        )
        if rem is None:
            rem = RemediationConfig(
                user_id=user.id,
                monitor_id=monitor.id,
                name="Demo Target Auto-Recover Webhook",
                encrypted_webhook_url=encrypt_secret(demo_remediate_url, settings=cfg),
                masked_webhook_url=mask_url(demo_remediate_url),
                encrypted_hmac_secret=encrypt_secret(demo_hmac_secret, settings=cfg),
                is_enabled=False,
                confirmed_by_user=False,
                trigger_on="down",
                cooldown_seconds=60,
                max_actions_per_hour=10,
                timeout_seconds=5,
            )
            session.add(rem)
            logger.info("seed_created_disabled_remediation_config")

        session.commit()


if __name__ == "__main__":
    seed_demo_data()
