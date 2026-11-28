"""Shared Pydantic response wrappers."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated collection response."""

    items: list[T]
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1)
    total_pages: int = Field(..., ge=0)


class MessageResponse(BaseModel):
    """Simple operational status message."""

    message: str


class ErrorDetail(BaseModel):
    """Consistent error envelope returned on 4xx/5xx responses."""

    code: str
    message: str
    request_id: str | None = None
