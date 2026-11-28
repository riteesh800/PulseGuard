"""Password hashing, JWT issuance/verification, Fernet encryption, and HMAC signing."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings


class TokenKind(StrEnum):
    """Supported JWT token types."""

    ACCESS = "access"
    REFRESH = "refresh"

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return bool(_password_hasher.verify(password_hash, password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    settings: Settings | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT and return (encoded_jwt, jti, expires_at_utc)."""
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    expires_at = now + expires_delta
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "jti": jti,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)
    return encoded, jti, expires_at


def decode_token(
    token: str,
    expected_type: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Decode and validate a JWT signature, expiration, and optional token type."""
    cfg = settings or get_settings()
    payload = jwt.decode(
        token,
        cfg.jwt_secret_key,
        algorithms=[cfg.jwt_algorithm],
        options={"require": ["sub", "jti", "type", "exp", "iat"]},
    )
    if expected_type and payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("Unexpected token type")
    return dict(payload)


def _get_fernet(settings: Settings | None = None) -> Fernet:
    cfg = settings or get_settings()
    return Fernet(cfg.field_encryption_key.encode("utf-8"))


def encrypt_secret(plaintext: str, settings: Settings | None = None) -> str:
    """Encrypt a sensitive string using Fernet symmetric encryption."""
    return _get_fernet(settings).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str, settings: Settings | None = None) -> str:
    """Decrypt a Fernet-encrypted secret."""
    try:
        return _get_fernet(settings).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret with configured encryption key") from exc


def encrypt_json_secret(data: dict[str, Any], settings: Settings | None = None) -> str:
    """Serialize and encrypt a secret config dictionary."""
    return encrypt_secret(json.dumps(data, separators=(",", ":")), settings=settings)


def decrypt_json_secret(ciphertext: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decrypt and parse an encrypted secret config dictionary."""
    raw = decrypt_secret(ciphertext, settings=settings)
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        raise ValueError("Decrypted config payload must be a JSON object")
    return loaded


def mask_url(url: str) -> str:
    """Return a non-sensitive display representation of a webhook URL."""
    parts = urlsplit(url)
    host = parts.netloc or "webhook"
    tail = url[-4:] if len(url) >= 4 else "****"
    return f"{parts.scheme}://{host}/****{tail}"


def mask_email(email: str) -> str:
    """Return a partially masked email address for safe UI display."""
    if "@" not in email:
        return "****"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}****@{domain}"


def sign_webhook_payload(
    secret: str,
    timestamp: str,
    event_id: str,
    body: bytes,
) -> str:
    """Compute hex-encoded HMAC-SHA256 signature for remediation webhooks.

    Canonical signing string: ``<timestamp>.<event_id>.<raw_json_body>``.
    """
    message = f"{timestamp}.{event_id}.".encode() + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_webhook_signature(
    secret: str,
    timestamp: str,
    event_id: str,
    body: bytes,
    provided_signature: str,
) -> bool:
    """Verify HMAC-SHA256 signature in constant time."""
    expected = sign_webhook_payload(secret, timestamp, event_id, body)
    return hmac.compare_digest(expected, provided_signature)
