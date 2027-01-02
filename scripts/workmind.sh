#!/usr/bin/env bash
# Admin commands: create-admin, reindex, seed, unseed.
#
# Usage (from anywhere, inside WSL):  bash scripts/workmind.sh --help
# The venv path can be changed with WORKMIND_VENV.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${WORKMIND_VENV:-$HOME/.venvs/workmind}"
cd "$REPO_ROOT"

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "No Python environment at $VENV. Follow step 4 of the setup in README.md." >&2
  exit 1
fi
if [[ ! -f .env && -z "${JWT_SECRET:-}" ]]; then
  echo "No .env file. Follow step 5 of the setup in README.md." >&2
  exit 1
fi

PYTHONPATH=backend exec "$VENV/bin/python" -m app.cli "$@"
