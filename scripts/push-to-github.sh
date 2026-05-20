#!/usr/bin/env bash
# Create a public GitHub repo and push (requires GitHub CLI: brew install gh)
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v gh >/dev/null 2>&1; then
  echo "Install GitHub CLI first: brew install gh && gh auth login"
  exit 1
fi

REPO_NAME="${1:-team-activity-monitor}"
gh repo create "$REPO_NAME" --public --source=. --remote=origin --push \
  --description "Team Activity Monitor — AI Application Engineer Assessment"
echo "Done: https://github.com/$(gh api user -q .login)/$REPO_NAME"
