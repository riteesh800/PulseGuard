"""Authentication and user account schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    """Payload to register a new PulseGuard user."""

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class UserLoginRequest(BaseModel):
    """Payload to sign in with email and password."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserSettingsUpdateRequest(BaseModel):
    """Payload to update user profile and default monitoring settings."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    default_check_interval_seconds: int | None = Field(default=None, ge=10, le=86400)
    default_timeout_seconds: int | None = Field(default=None, ge=1, le=30)


class UserResponse(BaseModel):
    """Public user representation (never includes password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    default_check_interval_seconds: int
    default_timeout_seconds: int
    created_at: datetime


class AuthTokenResponse(BaseModel):
    """Authentication response carrying user profile and bearer token for API clients."""

    user: UserResponse
    access_token: str
    token_type: str = Field(default="bearer")
    expires_in_seconds: int
