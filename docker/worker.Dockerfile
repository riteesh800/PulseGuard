# syntax=docker/dockerfile:1.7
FROM python:3.11.18-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --upgrade pip==26.3 && pip install .

FROM python:3.11.18-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -r -g 10001 pulseguard && \
    useradd -r -u 10001 -g pulseguard -d /app -s /sbin/nologin pulseguard

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=pulseguard:pulseguard backend/app ./app

USER 10001:10001

CMD ["celery", "-A", "app.workers.celery_app", "worker", "--loglevel=info", "--queues=checks,notifications,remediations,maintenance"]
