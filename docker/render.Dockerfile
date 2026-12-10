# syntax=docker/dockerfile:1.7
FROM node:22.23.5-alpine3.24 AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
COPY frontend/tests ./tests
RUN npm run build

FROM python:3.11.18-slim-bookworm AS backend-builder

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
    PATH="/opt/venv/bin:$PATH" \
    PORT=10000

RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -r -g 10001 pulseguard && \
    useradd -r -u 10001 -g pulseguard -d /app -s /sbin/nologin pulseguard

WORKDIR /app

COPY --from=backend-builder /opt/venv /opt/venv
COPY --chown=pulseguard:pulseguard backend/app ./app
COPY --chown=pulseguard:pulseguard backend/migrations ./migrations
COPY --chown=pulseguard:pulseguard backend/alembic.ini ./alembic.ini
COPY --chown=pulseguard:pulseguard --from=frontend-builder /frontend/dist ./frontend_dist
COPY --chown=pulseguard:pulseguard docker/render-start.sh ./render-start.sh
RUN sed -i 's/\r$//' /app/render-start.sh && chmod +x /app/render-start.sh

USER 10001:10001

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"10000\")}/health/live', timeout=3)"

CMD ["/app/render-start.sh"]
