"""Tests for application configuration and production safety checks."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings


def _valid_production_kwargs() -> dict[str, object]:
    return {
        "app_env": "production",
        "jwt_secret_key": "a" * 48,
        "field_encryption_key": Fernet.generate_key().decode("ascii"),
        "cookie_secure": True,
        "cors_origins": ["https://pulseguard.example.com"],
        "database_url": "postgresql+asyncpg://pguser:sTr0ng_R4nd0m_DB_Key!@db:5432/pulseguard",
        "sync_database_url": "postgresql+psycopg2://pguser:sTr0ng_R4nd0m_DB_Key!@db:5432/pulseguard",
        "ssrf_allow_private_networks": False,
        "ssrf_allowed_internal_hosts": [],
        "metrics_auth_token": "real-scrape-token-value-9911",
    }


def test_development_defaults_load_and_derive_valid_fernet_key() -> None:
    settings = Settings(app_env="development")
    assert settings.app_env == "development"
    fernet = Fernet(settings.field_encryption_key.encode("utf-8"))
    token = fernet.encrypt(b"hello")
    assert fernet.decrypt(token) == b"hello"


def test_production_valid_configuration_passes() -> None:
    settings = Settings(**_valid_production_kwargs())
    assert settings.app_env == "production"
    assert settings.cookie_secure is True


@pytest.mark.parametrize(
    ("override", "expected_fragment"),
    [
        ({"jwt_secret_key": "short"}, "JWT_SECRET_KEY"),
        ({"jwt_secret_key": "dev-only-placeholder-long-enough-to-test-marker"}, "JWT_SECRET_KEY"),
        ({"field_encryption_key": "dev-only-placeholder"}, "FIELD_ENCRYPTION_KEY"),
        ({"field_encryption_key": "not-a-valid-fernet-key"}, "FIELD_ENCRYPTION_KEY"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"cors_origins": ["*"]}, "wildcard"),
        ({"ssrf_allow_private_networks": True}, "SSRF_ALLOW_PRIVATE_NETWORKS"),
        ({"ssrf_allowed_internal_hosts": ["demo-target"]}, "SSRF_ALLOWED_INTERNAL_HOSTS"),
        (
            {
                "database_url": (
                    "postgresql+asyncpg://pulseguard:pulseguard_dev_password_change_me@db:5432/pg"
                )
            },
            "DATABASE_URL",
        ),
        ({"metrics_auth_token": ""}, "METRICS_AUTH_TOKEN"),
    ],
)
def test_production_rejects_unsafe_settings(
    override: dict[str, object], expected_fragment: str
) -> None:
    kwargs = _valid_production_kwargs()
    kwargs.update(override)
    with pytest.raises(ValidationError, match=expected_fragment):
        Settings(**kwargs)


def test_invalid_interval_and_redirect_bounds_rejected() -> None:
    with pytest.raises(ValidationError, match="min_monitor_interval_seconds"):
        Settings(min_monitor_interval_seconds=2)

    with pytest.raises(ValidationError, match="max_redirects"):
        Settings(max_redirects=10)


def test_render_database_and_external_url_normalization() -> None:
    kwargs = _valid_production_kwargs()
    kwargs.pop("sync_database_url")
    kwargs.pop("cors_origins")
    kwargs["database_url"] = "postgres://pguser:sTr0ngKey!@dpg-123.oregon-postgres.render.com/pgdb"
    kwargs["redis_url"] = "redis://red-123:6379"
    kwargs["render_external_url"] = "https://pulseguard-live.onrender.com/"

    settings = Settings(**kwargs)
    assert (
        settings.database_url
        == "postgresql+asyncpg://pguser:sTr0ngKey!@dpg-123.oregon-postgres.render.com/pgdb"
    )
    assert (
        settings.sync_database_url
        == "postgresql+psycopg2://pguser:sTr0ngKey!@dpg-123.oregon-postgres.render.com/pgdb"
    )
    assert settings.celery_broker_url == "redis://red-123:6379"
    assert settings.celery_result_backend == "redis://red-123:6379"
    assert settings.frontend_url == "https://pulseguard-live.onrender.com"
    assert settings.cors_origins == ["https://pulseguard-live.onrender.com"]
