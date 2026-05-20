#!/usr/bin/env bash
# Create venv and install Python dependencies (Python 3.11+).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "Python 3.11+ required. Found: $($PY --version 2>&1 || echo 'not found')"
  echo "Try: brew install python@3.11"
  exit 1
fi

if [[ ! -d .venv ]]; then
  echo "Creating .venv…"
  "$PY" -m venv .venv
fi

echo "Installing packages into .venv…"
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt

echo "Done. Activate with: source .venv/bin/activate"
echo "Run tests: ./scripts/test.sh"
