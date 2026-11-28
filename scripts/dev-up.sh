#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "Created .env from .env.example (run ./scripts/generate-dev-secrets.sh to rotate dev secrets)."
fi

WITH_OBS="${1:-}"
if [[ "$WITH_OBS" == "--observability" ]]; then
  docker compose -f compose.yaml -f compose.observability.yaml up --build -d
else
  docker compose up --build -d
fi

echo "PulseGuard started:"
echo "  Dashboard:   http://localhost:3000"
echo "  API Docs:    http://localhost:8000/docs"
echo "  Demo Target: http://localhost:8090"
