#!/usr/bin/env bash
# build-frontend.sh — local frontend build (no Docker required)
# Useful for fast JSX edit-test cycles without rebuilding the manager image.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT/nui/manager/static/v3"

if ! command -v npm >/dev/null 2>&1; then
  echo "npm not installed. Install Node.js 20+ first." >&2
  exit 1
fi

echo "Installing npm deps (locked via package-lock.json)..."
npm ci --no-audit --no-fund --omit=optional

echo "Compiling JSX → dist/"
npm run build

echo "✓ Build complete:"
ls -lh dist/
