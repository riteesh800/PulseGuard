#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${1:-.env}"

if [[ ! -f ".env.example" ]]; then
  echo "Error: .env.example not found in repository root." >&2
  exit 1
fi

if [[ -f "$ENV_FILE" ]]; then
  echo "$ENV_FILE already exists. Remove it first or pass a different filename to regenerate."
  exit 0
fi

cp .env.example "$ENV_FILE"

JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))" 2>/dev/null || python -c "import secrets; print(secrets.token_urlsafe(48))")
FERNET_KEY=$(python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())" 2>/dev/null || python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
METRICS_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))" 2>/dev/null || python -c "import secrets; print(secrets.token_urlsafe(24))")
DEMO_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))" 2>/dev/null || python -c "import secrets; print(secrets.token_urlsafe(32))")

python3 - "$ENV_FILE" "$JWT_SECRET" "$FERNET_KEY" "$METRICS_TOKEN" "$DEMO_SECRET" <<'PYEOF' 2>/dev/null || python - "$ENV_FILE" "$JWT_SECRET" "$FERNET_KEY" "$METRICS_TOKEN" "$DEMO_SECRET" <<'PYEOF'
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
jwt_secret, fernet_key, metrics_token, demo_secret = sys.argv[2:6]
text = env_path.read_text(encoding="utf-8")
text = text.replace("JWT_SECRET_KEY=dev-only-placeholder-replace-with-32-byte-random-secret", f"JWT_SECRET_KEY={jwt_secret}")
text = text.replace("FIELD_ENCRYPTION_KEY=dev-only-placeholder-replace-with-fernet-key", f"FIELD_ENCRYPTION_KEY={fernet_key}")
text = text.replace("METRICS_AUTH_TOKEN=dev-only-metrics-scrape-token", f"METRICS_AUTH_TOKEN={metrics_token}")
text = text.replace("DEMO_REMEDIATION_SECRET=dev-only-demo-remediation-hmac-secret", f"DEMO_REMEDIATION_SECRET={demo_secret}")
env_path.write_text(text, encoding="utf-8")
PYEOF

echo "Generated $ENV_FILE with fresh local development secrets."
