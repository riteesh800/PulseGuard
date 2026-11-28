"""Tests for stateless scheduler dispatching and retention cleanup."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.monitor import Monitor, MonitorCheck
from app.models.user import RevokedToken, User
from app.workers.scheduler import dispatch_due_monitors
from app.workers.tasks import run_retention_cleanup_sync


def test_scheduler_dispatches_only_due_active_monitors(
    test_db_urls: tuple[str, str], sync_session: Session
) -> None:
    user = User(
        email="sched@example.com",
        full_name="Scheduler Tester",
        password_hash=hash_password("StrongPass123!"),
    )
    sync_session.add(user)
    sync_session.flush()

    now = datetime.now(UTC)
    due_mon = Monitor(
        user_id=user.id,
        name="Due Monitor",
        url="https://example.com/due",
        interval_seconds=60,
        next_check_at=now - timedelta(seconds=5),
        is_paused=False,
    )
    paused_mon = Monitor(
        user_id=user.id,
        name="Paused Monitor",
        url="https://example.com/paused",
        interval_seconds=60,
        next_check_at=now - timedelta(seconds=5),
        is_paused=True,
        status="paused",
    )
    future_mon = Monitor(
        user_id=user.id,
        name="Future Monitor",
        url="https://example.com/future",
        interval_seconds=60,
        next_check_at=now + timedelta(minutes=5),
        is_paused=False,
    )
    sync_session.add_all([due_mon, paused_mon, future_mon])
    sync_session.commit()

    dispatched: list[tuple[str, str]] = []
    count = dispatch_due_monitors(
        sync_session,
        now=now,
        dispatch_fn=lambda mid, did: dispatched.append((mid, did)),
    )
    assert count == 1
    assert dispatched[0][0] == str(due_mon.id)

    sync_session.refresh(due_mon)
    next_at = (
        due_mon.next_check_at.replace(tzinfo=UTC)
        if due_mon.next_check_at.tzinfo is None
        else due_mon.next_check_at
    )
    assert next_at > now

    # Second immediate pass dispatches 0 because next_check_at was advanced
    assert (
        dispatch_due_monitors(
            sync_session,
            now=now,
            dispatch_fn=lambda mid, did: dispatched.append((mid, did)),
        )
        == 0
    )


def test_retention_cleanup_deletes_old_checks_and_expired_tokens(
    test_db_urls: tuple[str, str], sync_session: Session
) -> None:
    user = User(
        email="ret@example.com",
        full_name="Retention Tester",
        password_hash=hash_password("StrongPass123!"),
    )
    sync_session.add(user)
    sync_session.flush()

    mon = Monitor(
        user_id=user.id,
        name="Retention Target",
        url="https://example.com/ret",
    )
    sync_session.add(mon)
    sync_session.flush()

    now = datetime.now(UTC)
    old_check = MonitorCheck(
        monitor_id=mon.id,
        checked_at=now - timedelta(days=45),
        success=True,
        status_code=200,
    )
    recent_check = MonitorCheck(
        monitor_id=mon.id,
        checked_at=now - timedelta(days=2),
        success=True,
        status_code=200,
    )
    expired_token = RevokedToken(
        jti=str(uuid.uuid4()),
        user_id=user.id,
        token_type="access",
        expires_at=now - timedelta(hours=1),
    )
    active_revoked = RevokedToken(
        jti=str(uuid.uuid4()),
        user_id=user.id,
        token_type="refresh",
        expires_at=now + timedelta(days=5),
    )
    sync_session.add_all([old_check, recent_check, expired_token, active_revoked])
    sync_session.commit()

    summary = run_retention_cleanup_sync(retention_days=30)
    assert summary["deleted_checks"] == 1
    assert summary["deleted_revoked_tokens"] == 1

    remaining_checks = sync_session.scalars(select(MonitorCheck)).all()
    assert len(remaining_checks) == 1
    assert remaining_checks[0].id == recent_check.id

    remaining_tokens = sync_session.scalars(select(RevokedToken)).all()
    assert len(remaining_tokens) == 1
    assert remaining_tokens[0].id == active_revoked.id
