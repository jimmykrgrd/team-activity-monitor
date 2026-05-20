#!/usr/bin/env bash
# Run backend tests with the project venv (includes pytest-cov).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ ! -x "$ROOT/.venv/bin/pytest" ]]; then
  echo "Creating venv and installing dependencies…"
  python3 -m venv .venv
  .venv/bin/pip install -r requirements-dev.txt
fi

exec "$ROOT/.venv/bin/pytest" tests/ "$@"
