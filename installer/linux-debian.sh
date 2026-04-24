#!/usr/bin/env bash
# linux-debian.sh — thin wrapper around scripts/bootstrap.sh for Debian/Ubuntu
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$REPO_ROOT/scripts/bootstrap.sh"
