#!/usr/bin/env bash
# check-nautilus-updates.sh — compare vendored NT core to upstream latest
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

CURRENT=$(cat nautilus_core/VERSION 2>/dev/null || echo "unknown")
echo -e "${BLU}Vendored version:${RST} $CURRENT"
echo "Fetching latest stable release from nautechsystems/nautilus_trader..."

# Query GitHub Releases API — use the *latest* non-prerelease tag
LATEST_JSON=$(curl -sS https://api.github.com/repos/nautechsystems/nautilus_trader/releases/latest 2>/dev/null || true)
LATEST=$(echo "$LATEST_JSON" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('tag_name','unknown').lstrip('v'))" 2>/dev/null || echo "unknown")

if [[ "$LATEST" == "unknown" ]]; then
  echo -e "${YEL}Could not fetch latest release info (rate-limit or offline?)${RST}"
  exit 1
fi

echo -e "${BLU}Latest upstream:${RST}  $LATEST"

if [[ "$CURRENT" == "$LATEST" ]]; then
  echo -e "${GRN}✓ Up to date.${RST}"
  exit 0
fi

# Show release notes URL + simple version compare
echo -e "${YEL}→ Upgrade available: $CURRENT → $LATEST${RST}"
echo ""
echo "Release notes: https://github.com/nautechsystems/nautilus_trader/releases/tag/v${LATEST}"
echo ""
echo "To upgrade:"
echo "  ./scripts/upgrade-nautilus-core.sh ${LATEST}"
echo ""
echo "The upgrade script auto-backs-up, runs smoke tests, and rolls back on failure."
