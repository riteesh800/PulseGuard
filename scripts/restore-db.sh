#!/usr/bin/env bash
set -euo pipefail

DUMP_FILE="${1:-}"
if [[ -z "$DUMP_FILE" || ! -f "$DUMP_FILE" ]]; then
  echo "Usage: $0 <path-to-dump-file>" >&2
  exit 1
fi

POSTGRES_USER="${POSTGRES_USER:-pulseguard}"
POSTGRES_DB="${POSTGRES_DB:-pulseguard}"

cat "$DUMP_FILE" | docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists
echo "Restore completed from $DUMP_FILE"
