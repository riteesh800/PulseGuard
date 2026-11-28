#!/usr/bin/env bash
set -euo pipefail

OUTPUT_FILE="${1:-backups/pulseguard-$(date +%Y%m%d-%H%M%S).dump}"
mkdir -p "$(dirname "$OUTPUT_FILE")"

POSTGRES_USER="${POSTGRES_USER:-pulseguard}"
POSTGRES_DB="${POSTGRES_DB:-pulseguard}"

docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$OUTPUT_FILE"
echo "Backup written to $OUTPUT_FILE"
