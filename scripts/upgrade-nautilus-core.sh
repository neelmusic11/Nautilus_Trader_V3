#!/usr/bin/env bash
# upgrade-nautilus-core.sh — upgrade the vendored NautilusTrader engine
#
# Usage:
#   ./scripts/upgrade-nautilus-core.sh              # latest stable
#   ./scripts/upgrade-nautilus-core.sh 1.225.0      # pin a specific version
#
# Safety: every run creates a .backups/nautilus_core-<old>-<ts>.tar.gz before
# touching anything. If smoke tests fail after the upgrade, the script auto-
# restores the backup. To disable auto-rollback, set NO_ROLLBACK=1.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log() { echo -e "${BLU}[nt-upgrade]${RST} $*"; }
ok()  { echo -e "${GRN}[ ok ]${RST} $*"; }
warn(){ echo -e "${YEL}[warn]${RST} $*"; }
die() { echo -e "${RED}[FAIL]${RST} $*" >&2; exit 1; }

# ── Arg parsing ─────────────────────────────────────────────────────────────
TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  log "No target version specified → resolving latest from upstream..."
  TARGET=$(curl -sS https://api.github.com/repos/nautechsystems/nautilus_trader/releases/latest \
           | python3 -c "import json,sys; print(json.load(sys.stdin).get('tag_name','').lstrip('v'))" || echo "")
  [[ -z "$TARGET" ]] && die "Could not resolve latest version. Specify explicitly: $0 1.225.0"
  log "Latest upstream: $TARGET"
fi

CURRENT=$(cat nautilus_core/VERSION 2>/dev/null || echo "unknown")
if [[ "$CURRENT" == "$TARGET" ]]; then
  ok "Already at $TARGET — nothing to do."
  exit 0
fi

log "Upgrading: $CURRENT → $TARGET"

# ── Backup ─────────────────────────────────────────────────────────────────
mkdir -p .backups
TS=$(date +%Y%m%d-%H%M%S)
BACKUP=".backups/nautilus_core-${CURRENT}-${TS}.tar.gz"
log "Creating backup: $BACKUP"
tar -czf "$BACKUP" nautilus_core/
ok "Backup: $(du -h "$BACKUP" | cut -f1)"

# ── Fetch target tag ───────────────────────────────────────────────────────
WORK=$(mktemp -d /tmp/nt-upgrade-XXXX)
trap "rm -rf '$WORK'" EXIT
log "Shallow-cloning v${TARGET}..."
git clone --depth 1 --branch "v${TARGET}" \
  https://github.com/nautechsystems/nautilus_trader "$WORK/src" 2>&1 | grep -v "^Cloning" || true
[[ -f "$WORK/src/pyproject.toml" ]] || die "Clone failed or tag not found: v${TARGET}"
rm -rf "$WORK/src/.git"

# ── Overlay onto nautilus_core/ ─────────────────────────────────────────────
log "Rsync'ing new source into nautilus_core/ (preserving VENDORED_FROM.md + VERSION)"
# Save our provenance files before rsync
cp nautilus_core/VENDORED_FROM.md "$WORK/VENDORED_FROM.md.keep"
rsync -a --delete \
  --exclude 'VENDORED_FROM.md' \
  --exclude 'VERSION' \
  "$WORK/src/" nautilus_core/

# Refresh provenance
NEW_SHA=$(cd "$WORK/src" 2>/dev/null && git rev-parse HEAD 2>/dev/null || echo "")
cat > nautilus_core/VENDORED_FROM.md <<EOF
# Vendored from nautechsystems/nautilus_trader

| Field | Value |
|-------|-------|
| Upstream | <https://github.com/nautechsystems/nautilus_trader> |
| Version  | **${TARGET}** |
| Upstream tag | \`v${TARGET}\` |
| Vendored on | $(date +%Y-%m-%d) |
| Upgraded via | \`scripts/upgrade-nautilus-core.sh ${TARGET}\` |
| Previous version | ${CURRENT} (backup: \`${BACKUP}\`) |

See \`scripts/upgrade-nautilus-core.sh\` for details on the upgrade workflow.
EOF
echo "$TARGET" > nautilus_core/VERSION
ok "Source swapped"

# ── Bump requirements pin ──────────────────────────────────────────────────
REQ=nui/manager/requirements.txt
if grep -q "^nautilus-trader==" "$REQ" 2>/dev/null; then
  sed -i.bak "s/^nautilus-trader==.*/nautilus-trader==${TARGET}/" "$REQ"
  rm -f "${REQ}.bak"
  ok "Pinned nui/manager/requirements.txt → nautilus-trader==${TARGET}"
fi

# ── Rebuild manager image ──────────────────────────────────────────────────
log "Rebuilding manager image (~3-10 min)"
docker compose -f docker-compose.yml build manager || {
  warn "Build failed — rolling back"
  rollback
  die "Image rebuild failed. Restored from $BACKUP."
}

# ── Smoke test ─────────────────────────────────────────────────────────────
log "Running smoke tests"
if docker compose -f docker-compose.yml ps manager 2>/dev/null | grep -q "Up"; then
  docker compose -f docker-compose.yml restart manager
  sleep 10
  if ./scripts/smoke-test.sh; then
    ok "Upgrade successful: $CURRENT → $TARGET"
    echo ""
    log "Review the diff before committing:"
    echo "  git status"
    echo "  git diff --stat nautilus_core/"
  else
    warn "Smoke tests failed"
    if [[ "${NO_ROLLBACK:-0}" == "1" ]]; then
      warn "NO_ROLLBACK=1 set — leaving upgrade in place for manual inspection"
    else
      log "Auto-rolling back from $BACKUP"
      rollback
      die "Rolled back. Set NO_ROLLBACK=1 to keep a failed upgrade for debugging."
    fi
  fi
else
  warn "Stack not running — upgrade applied but smoke tests skipped."
  log "Start the stack with: make up"
fi

rollback() {
  tar -xzf "$BACKUP" -C "$REPO_ROOT"
  git checkout nui/manager/requirements.txt 2>/dev/null || true
}
