# syntax=docker/dockerfile:1.7
FROM node:22.23.5-alpine3.24 AS builder

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
COPY frontend/tests ./tests
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24-slim AS runtime

USER root
RUN apk update && apk upgrade --no-cache
USER 101

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8080/nginx-health >/dev/null 2>&1 || exit 1
