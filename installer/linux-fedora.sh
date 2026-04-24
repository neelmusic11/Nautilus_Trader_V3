#!/usr/bin/env bash
# linux-fedora.sh — thin wrapper around scripts/bootstrap.sh for Fedora/RHEL
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$REPO_ROOT/scripts/bootstrap.sh"
