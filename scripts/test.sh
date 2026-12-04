#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${ROOT_DIR}/backend/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="${ROOT_DIR}/backend/.venv/Scripts/python.exe"
fi
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="python3"
fi

echo "==> Running backend tests, ML model validation, Ruff, Mypy, Bandit"
(
  cd "${ROOT_DIR}/backend"
  "$PYTHON_BIN" -m app.ml.validation
  "$PYTHON_BIN" -m pytest tests -v
  "$PYTHON_BIN" -m ruff check app tests
  "$PYTHON_BIN" -m mypy app
  "$PYTHON_BIN" -m bandit -r app -c pyproject.toml
)

echo "==> Running demo-target tests"
(
  cd "${ROOT_DIR}/demo-target"
  "$PYTHON_BIN" -m pytest tests -v
)

echo "==> Running frontend lint, tests, and build"
(
  cd "${ROOT_DIR}/frontend"
  npm run lint
  npm test
  npm run build
)

echo "All local checks passed."
