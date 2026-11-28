"""Incident response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class IncidentResponse(BaseModel):
    """Serialized outage or degradation incident."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    monitor_id: uuid.UUID
    monitor_name: str | None = None
    status: str
    incident_type: str
    trigger_condition: str
    opening_check_id: uuid.UUID | None
    closing_check_id: uuid.UUID | None
    started_at: datetime
    resolved_at: datetime | None
    duration_seconds: int | None
    failure_count: int
