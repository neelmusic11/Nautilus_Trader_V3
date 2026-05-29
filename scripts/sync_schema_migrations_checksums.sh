#!/usr/bin/env bash
# sync_schema_migrations_checksums.sh — auto-regenerate the trailing
# `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql',
# 'MD5HEX') ON CONFLICT DO NOTHING;` line in every postgres/init/*.sql.
#
# AUD-021 + AUD-023 closure (A2.T3 Commit 1/5). Mirrors A2.T2's
# scripts/sync_dsn_resolver.sh (ε) pattern — canonical source-of-truth
# + auto-sync + CI drift gate.
#
# Checksum semantics
# ──────────────────
# The md5 is computed over the file contents *excluding* the trailing
# INSERT INTO schema_migrations(...) line itself, so the checksum is
# stable across recomputation. Adding the INSERT line at the tail does
# NOT change the file's "logical" content hash.
#
# Pre-commit hook integration: .pre-commit-config.yaml runs this on every
# pre-commit; if any init file's tail INSERT drifts from md5(file - tail),
# the script rewrites it and `git add`s the file. The CI gate
# tests/test_schema_migrations_drift.py asserts no drift in the committed
# state — operator manual edits to the tail INSERT will fail CI.
#
# Usage
# ─────
#   ./scripts/sync_schema_migrations_checksums.sh           # regenerate all
#   ./scripts/sync_schema_migrations_checksums.sh --check   # exit non-zero on drift, no rewrite
#
# Exit codes
#   0  every init file's tail matches md5(file - tail)
#   1  --check mode: at least one file drifted; not rewritten
#   2  usage / argument error

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INIT_DIR="${REPO_ROOT}/postgres/init"

CHECK_ONLY=0
if [[ "${1:-}" == "--check" ]]; then
  CHECK_ONLY=1
elif [[ -n "${1:-}" ]]; then
  echo "usage: $0 [--check]" >&2
  exit 2
fi

if [[ ! -d "$INIT_DIR" ]]; then
  echo "init dir not found: $INIT_DIR" >&2
  exit 2
fi

# A3.T5-β.1 (PR_STACK_REVIEW_2026_05_28.md finding #6): files that run
# BEFORE 00a_schema_migrations.sql creates the ledger table must NOT
# carry a tail INSERT. Under LC_ALL=C lexicographic sort (the order the
# postgres docker entrypoint applies init files via `*` glob), any file
# whose basename comes before "00a_" is in this pre-ledger bucket.
#
# Currently only one such file exists; new pre-ledger init files must
# be added to this list AND have any tail INSERT manually stripped.
# Without this guard, a fresh-volume deploy aborts the entrypoint on
# the first file with `ERROR: 42P01 relation "schema_migrations" does
# not exist` under ON_ERROR_STOP=1.
#
# Companion test: tests/test_pre_ledger_init_no_tail_insert.py asserts
# that the listed files have no tail INSERT in the committed tree.
PRE_LEDGER_FILES=(
  "00_cluster_config.sql"
)

# Helper: strip any existing tail INSERT from $1 (defensive cleanup for
# files migrated into the pre-ledger bucket).
_strip_tail_insert() {
  local f="$1"
  local basename="$2"
  if ! grep -qF "INSERT INTO schema_migrations(filename, checksum) VALUES ('${basename}'" "$f"; then
    return 0
  fi
  local tmp
  tmp="$(mktemp)"
  awk -v fname="$basename" '
    BEGIN { tail_re = "^INSERT INTO schema_migrations\\(filename, checksum\\) VALUES \\('\''" fname "'\'', '\''[^'\'']*'\''\\) ON CONFLICT DO NOTHING;[[:space:]]*$" }
    { lines[NR] = $0 }
    END {
      end = NR
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      if (end > 0 && lines[end] ~ tail_re) end--
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      for (i = 1; i <= end; i++) print lines[i]
    }
  ' "$f" > "$tmp"
  mv "$tmp" "$f"
  echo "stripped tail INSERT (pre-ledger): $basename"
}

drift_count=0
for f in "$INIT_DIR"/*.sql; do
  basename="$(basename "$f")"

  # A3.T5-β.1 finding #6: skip pre-ledger files entirely. The script
  # neither computes nor writes a tail INSERT for them — but does
  # defensively strip an existing tail INSERT (no-op if absent).
  skip=0
  for pre in "${PRE_LEDGER_FILES[@]}"; do
    if [[ "$basename" == "$pre" ]]; then skip=1; break; fi
  done
  if [[ "$skip" -eq 1 ]]; then
    if [[ "$CHECK_ONLY" -eq 1 ]]; then
      if grep -qF "INSERT INTO schema_migrations(filename, checksum) VALUES ('${basename}'" "$f"; then
        echo "drift: $basename has tail INSERT but is in PRE_LEDGER_FILES" >&2
        drift_count=$((drift_count + 1))
      fi
    else
      _strip_tail_insert "$f" "$basename"
    fi
    continue
  fi

  # Strip the trailing tail INSERT (and any blank lines after it) for md5.
  # The tail line pattern: INSERT INTO schema_migrations(filename, checksum) VALUES ('<basename>', '<hex>') ON CONFLICT DO NOTHING;
  body="$(awk -v fname="$basename" '
    BEGIN { tail_re = "^INSERT INTO schema_migrations\\(filename, checksum\\) VALUES \\('\''" fname "'\'', '\''[^'\'']*'\''\\) ON CONFLICT DO NOTHING;[[:space:]]*$" }
    { lines[NR] = $0 }
    END {
      # Find the LAST non-blank line. If it matches the tail pattern, drop it.
      end = NR
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      if (end > 0 && lines[end] ~ tail_re) end--
      # Also drop any blank lines immediately before the dropped tail
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      for (i = 1; i <= end; i++) print lines[i]
    }
  ' "$f")"

  computed="$(printf '%s\n' "$body" | md5sum | awk '{print $1}')"

  # Extract current literal from the tail INSERT, if present. grep exits 1
  # when the file has no tail INSERT yet (first-run state), and under
  # `set -o pipefail` that aborts the whole script — `|| true` guards it.
  # Format: INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', 'HEX32') ON CONFLICT DO NOTHING;
  # awk -F"'" fields: $2=filename, $4=checksum.
  current="$({ grep -F "INSERT INTO schema_migrations(filename, checksum) VALUES ('${basename}'" "$f" 2>/dev/null || true; } \
    | awk -F"'" '{print $4}' | head -1)"

  if [[ "$current" == "$computed" ]]; then
    continue   # already in sync
  fi

  drift_count=$((drift_count + 1))
  if [[ "$CHECK_ONLY" -eq 1 ]]; then
    echo "drift: $basename  current=$current  computed=$computed" >&2
    continue
  fi

  # Rewrite: strip any existing tail INSERT for this filename, then append the new one.
  tmp="$(mktemp)"
  awk -v fname="$basename" '
    BEGIN { tail_re = "^INSERT INTO schema_migrations\\(filename, checksum\\) VALUES \\('\''" fname "'\'', '\''[^'\'']*'\''\\) ON CONFLICT DO NOTHING;[[:space:]]*$" }
    { lines[NR] = $0 }
    END {
      end = NR
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      if (end > 0 && lines[end] ~ tail_re) end--
      while (end > 0 && lines[end] ~ /^[[:space:]]*$/) end--
      for (i = 1; i <= end; i++) print lines[i]
    }
  ' "$f" > "$tmp"
  echo "" >> "$tmp"
  echo "INSERT INTO schema_migrations(filename, checksum) VALUES ('$basename', '$computed') ON CONFLICT DO NOTHING;" >> "$tmp"
  mv "$tmp" "$f"
  echo "synced: $basename  checksum=$computed"
done

if [[ "$CHECK_ONLY" -eq 1 && "$drift_count" -gt 0 ]]; then
  echo "$drift_count file(s) drifted — run scripts/sync_schema_migrations_checksums.sh (without --check) to fix." >&2
  exit 1
fi

exit 0
