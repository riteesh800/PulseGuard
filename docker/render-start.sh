#!/bin/sh
set -eu

echo "Running Alembic database migrations..."
alembic upgrade head

if [ "${PULSEGUARD_EMBEDDED_WORKERS:-false}" = "true" ]; then
  echo "Starting embedded PulseGuard scheduler and Celery worker..."
  python -m app.workers.scheduler &
  SCHED_PID=$!
  celery -A app.workers.celery_app worker --loglevel=info --concurrency=1 --queues=checks,notifications,remediations,maintenance &
  WORKER_PID=$!
  trap 'kill -TERM "$SCHED_PID" "$WORKER_PID" 2>/dev/null || true' INT TERM
fi

echo "Starting PulseGuard API + SPA on port ${PORT:-10000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}"
