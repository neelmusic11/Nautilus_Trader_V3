#!/usr/bin/env bash
# AUD-025 closure: canonical DSN resolver sync.
#
# The canonical source-of-truth lives at nui/sdk/dsn.py. Because each ops
# container has a narrow Docker build context (./nui, ./ops/telegram-relay,
# etc.) and Docker COPY can't reach files outside its build context, we
# maintain byte-identical copies at each deployment path under version
# control. This script regenerates them from the canonical source.
#
# Run automatically:
#   - pre-commit hook on every commit touching nui/sdk/dsn.py
#   - manually:  bash scripts/sync_dsn_resolver.sh
#
# Drift detection: tests/test_dsn_resolver_drift.py asserts all 5 files
# share the same SHA256. CI fails if any drift.
#
# The NS-side mirror at strategies/shared/dsn.py (in the Nautilus_Strategies
# repo) is NOT touched by this script — it's a separate git repo. Syncing
# the NS-side mirror is a manual + reviewed step at NS commit time.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CANONICAL="${REPO_ROOT}/nui/sdk/dsn.py"

if [[ ! -f "${CANONICAL}" ]]; then
  echo "ERROR: canonical source not found at ${CANONICAL}" >&2
  exit 1
fi

DEPLOY_PATHS=(
  "${REPO_ROOT}/nui/manager/dsn.py"
  "${REPO_ROOT}/ops/telegram-relay/dsn.py"
  "${REPO_ROOT}/ops/health-monitor/dsn.py"
  "${REPO_ROOT}/ops/binance-data-updater/scripts/dsn.py"
)

CHANGED=0
for dest in "${DEPLOY_PATHS[@]}"; do
  mkdir -p "$(dirname "${dest}")"
  if ! cmp -s "${CANONICAL}" "${dest}"; then
    cp "${CANONICAL}" "${dest}"
    echo "synced: ${dest#${REPO_ROOT}/}"
    CHANGED=$((CHANGED + 1))
  fi
done

if [[ "${CHANGED}" -eq 0 ]]; then
  echo "sync_dsn_resolver: all 4 deployment copies already in sync."
else
  echo "sync_dsn_resolver: updated ${CHANGED} of 4 deployment copies."
fi
