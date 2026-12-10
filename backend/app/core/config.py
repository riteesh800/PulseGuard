"""Application settings and production fail-safe validation."""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from typing import Annotated, Any, Literal

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRET_MARKERS = (
    "placeholder",
    "change-me",
    "change_me",
    "dev-only",
    "secret",
    "password",
)


def _looks_like_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    if not lowered:
        return True
    return any(marker in lowered for marker in _WEAK_SECRET_MARKERS)


def _parse_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            import json

            parsed = json.loads(stripped)
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(value, list | tuple | set):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError(f"Expected comma-separated string or list, got {type(value).__name__}")


def _parse_int_list(value: Any) -> list[int]:
    items = _parse_str_list(value) if not isinstance(value, list) else value
    return [int(item) for item in items]


def _normalize_async_database_url(url: str) -> str:
    """Ensure Render/PaaS postgres:// or postgresql:// URLs use the asyncpg driver."""
    normalized = url.strip()
    if normalized.startswith("postgres://"):
        normalized = "postgresql+asyncpg://" + normalized[len("postgres://") :]
    elif normalized.startswith("postgresql://"):
        normalized = "postgresql+asyncpg://" + normalized[len("postgresql://") :]
    if "+asyncpg" in normalized and "sslmode=" in normalized:
        normalized = normalized.replace("sslmode=", "ssl=")
    return normalized


def _derive_sync_database_url(async_or_raw_url: str) -> str:
    """Derive a synchronous psycopg2/sqlite URL from DATABASE_URL for Celery & Alembic."""
    normalized = async_or_raw_url.strip()
    if normalized.startswith("postgres://"):
        normalized = "postgresql+psycopg2://" + normalized[len("postgres://") :]
    elif normalized.startswith("postgresql://"):
        normalized = "postgresql+psycopg2://" + normalized[len("postgresql://") :]
    elif normalized.startswith("postgresql+asyncpg://"):
        normalized = "postgresql+psycopg2://" + normalized[len("postgresql+asyncpg://") :]
    elif normalized.startswith("sqlite+aiosqlite://"):
        normalized = "sqlite://" + normalized[len("sqlite+aiosqlite://") :]
    if "+psycopg2" in normalized and "ssl=" in normalized and "sslmode=" not in normalized:
        normalized = normalized.replace("ssl=", "sslmode=")
    return normalized


class Settings(BaseSettings):
    """Central configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "PulseGuard"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    frontend_url: str = "http://localhost:5173"
    render_external_url: str = ""
    serve_frontend_dist: bool = False
    frontend_dist_dir: str = "/app/frontend_dist"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"

    # Database
    database_url: str = (
        "postgresql+asyncpg://pulseguard:pulseguard_dev_password_change_me@localhost:5432/pulseguard"
    )
    sync_database_url: str = (
        "postgresql+psycopg2://pulseguard:pulseguard_dev_password_change_me@localhost:5432/pulseguard"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Auth & Cryptography
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    field_encryption_key: str = ""

    # Monitoring & Retention
    scheduler_poll_interval_seconds: int = 5
    min_monitor_interval_seconds: int = 10
    max_monitor_interval_seconds: int = 86400
    default_check_interval_seconds: int = 60
    default_check_timeout_seconds: int = 5
    max_response_body_bytes: int = 65536
    max_redirects: int = 3
    check_retention_days: int = 30
    retention_cleanup_interval_seconds: int = 3600

    # SSRF Protection
    ssrf_allow_private_networks: bool = False
    ssrf_allowed_internal_hosts: Annotated[list[str], NoDecode] = Field(default_factory=list)
    allowed_monitor_ports: Annotated[list[int], NoDecode] = Field(
        default_factory=lambda: [80, 443, 8090]
    )

    # Remediation
    remediation_timeout_seconds: int = 5
    remediation_max_retries: int = 2
    remediation_cooldown_seconds: int = 300
    remediation_max_actions_per_hour: int = 6

    # Notifications
    notifications_default_provider: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@pulseguard.local"
    smtp_use_tls: bool = True

    # Observability & Rate Limiting
    metrics_auth_token: str = ""
    worker_metrics_port: int = 9101
    scheduler_metrics_port: int = 9102
    rate_limit_enabled: bool = True

    @field_validator("cors_origins", "ssrf_allowed_internal_hosts", mode="before")
    @classmethod
    def _validate_str_lists(cls, value: Any) -> list[str]:
        return _parse_str_list(value)

    @field_validator("allowed_monitor_ports", mode="before")
    @classmethod
    def _validate_port_list(cls, value: Any) -> list[int]:
        ports = _parse_int_list(value)
        for port in ports:
            if port < 1 or port > 65535:
                raise ValueError(f"Invalid TCP port in allowed_monitor_ports: {port}")
        return ports

    @model_validator(mode="after")
    def _validate_environment_safety(self) -> Settings:
        self.database_url = _normalize_async_database_url(self.database_url)
        if (
            "database_url" in self.model_fields_set
            and "sync_database_url" not in self.model_fields_set
        ):
            self.sync_database_url = _derive_sync_database_url(self.database_url)
        else:
            self.sync_database_url = _derive_sync_database_url(self.sync_database_url)

        if "redis_url" in self.model_fields_set:
            if "celery_broker_url" not in self.model_fields_set:
                self.celery_broker_url = self.redis_url
            if "celery_result_backend" not in self.model_fields_set:
                self.celery_result_backend = self.redis_url

        if self.render_external_url.strip():
            ext_origin = self.render_external_url.strip().rstrip("/")
            if "frontend_url" not in self.model_fields_set:
                self.frontend_url = ext_origin
            if "cors_origins" not in self.model_fields_set:
                self.cors_origins = [ext_origin]
            elif ext_origin not in self.cors_origins:
                self.cors_origins = [*self.cors_origins, ext_origin]

        if self.min_monitor_interval_seconds < 5:
            raise ValueError("min_monitor_interval_seconds must be at least 5 seconds")
        if self.default_check_interval_seconds < self.min_monitor_interval_seconds:
            raise ValueError(
                "default_check_interval_seconds cannot be smaller than min_monitor_interval_seconds"
            )
        if not 0 <= self.max_redirects <= 5:
            raise ValueError("max_redirects must be between 0 and 5")
        if self.check_retention_days < 1:
            raise ValueError("check_retention_days must be at least 1")

        if self.app_env == "production":
            if len(self.jwt_secret_key.strip()) < 32 or _looks_like_placeholder(
                self.jwt_secret_key
            ):
                raise ValueError(
                    "Production startup blocked: JWT_SECRET_KEY must be a non-placeholder "
                    "secret of at least 32 characters."
                )
            if _looks_like_placeholder(self.field_encryption_key):
                raise ValueError(
                    "Production startup blocked: FIELD_ENCRYPTION_KEY must be a real Fernet key."
                )
            try:
                Fernet(self.field_encryption_key.encode("utf-8"))
            except Exception as exc:
                raise ValueError(
                    "Production startup blocked: FIELD_ENCRYPTION_KEY is not a valid Fernet key."
                ) from exc

            if not self.cookie_secure:
                raise ValueError(
                    "Production startup blocked: COOKIE_SECURE must be true in production."
                )
            if "*" in self.cors_origins:
                raise ValueError(
                    "Production startup blocked: wildcard CORS_ORIGINS is forbidden."
                )
            if self.ssrf_allow_private_networks:
                raise ValueError(
                    "Production startup blocked: SSRF_ALLOW_PRIVATE_NETWORKS must be false."
                )
            if self.ssrf_allowed_internal_hosts:
                raise ValueError(
                    "Production startup blocked: SSRF_ALLOWED_INTERNAL_HOSTS must be empty."
                )
            if "pulseguard_dev_password_change_me" in self.database_url:
                raise ValueError(
                    "Production startup blocked: default password detected in DATABASE_URL."
                )
            if not self.metrics_auth_token or _looks_like_placeholder(self.metrics_auth_token):
                raise ValueError(
                    "Production startup blocked: METRICS_AUTH_TOKEN is required in production."
                )
        else:
            # Local dev/test fallback: derive non-production keys if placeholders/empty are used.
            if _looks_like_placeholder(self.jwt_secret_key):
                self.jwt_secret_key = hashlib.sha256(
                    f"{self.app_name}-local-dev-jwt".encode()
                ).hexdigest()
            if _looks_like_placeholder(self.field_encryption_key):
                digest = hashlib.sha256(self.jwt_secret_key.encode()).digest()
                self.field_encryption_key = base64.urlsafe_b64encode(digest).decode("ascii")
            else:
                # Validate caller-supplied non-placeholder Fernet key even in dev/test
                Fernet(self.field_encryption_key.encode())

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
