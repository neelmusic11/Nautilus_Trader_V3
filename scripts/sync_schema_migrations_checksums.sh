#!/usr/bin/env bash
# sync_schema_migrations_checksums.sh — auto-regenerate the trailing
# `INSERT INTO [public.]schema_migrations(filename, checksum) VALUES ('NN_*.sql',
# 'MD5HEX') ON CONFLICT DO NOTHING;` line in every postgres/init/*.sql.
#
# AUD-021 + AUD-023 closure (A2.T3 Commit 1/5). Mirrors A2.T2's
# scripts/sync_dsn_resolver.sh (ε) pattern — canonical source-of-truth
# + auto-sync + CI drift gate.
#
# Checksum semantics
# ──────────────────
# The md5 is computed over the file contents *excluding* the trailing
# INSERT INTO [public.]schema_migrations(...) line itself, so the checksum is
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

drift_count=0
for f in "$INIT_DIR"/*.sql; do
  basename="$(basename "$f")"
  # Strip the trailing tail INSERT (and any blank lines after it) for md5.
  # The tail line pattern permits the canonical legacy unqualified form and
  # the schema-qualified `public.schema_migrations` form used by migration 57.
  body="$(awk -v fname="$basename" '
    BEGIN { tail_re = "^INSERT INTO (public\\.)?schema_migrations\\(filename, checksum\\) VALUES \\('\''" fname "'\'', '\''[^'\'']*'\''\\) ON CONFLICT DO NOTHING;[[:space:]]*$" }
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
  # Format: INSERT INTO [public.]schema_migrations(filename, checksum) VALUES ('NN_*.sql', 'HEX32') ON CONFLICT DO NOTHING;
  # awk -F"'" fields: $2=filename, $4=checksum.
  current="$({ grep -E "^INSERT INTO (public\\.)?schema_migrations\\(filename, checksum\\) VALUES \\('${basename}'," "$f" 2>/dev/null || true; } \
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
    BEGIN { tail_re = "^INSERT INTO (public\\.)?schema_migrations\\(filename, checksum\\) VALUES \\('\''" fname "'\'', '\''[^'\'']*'\''\\) ON CONFLICT DO NOTHING;[[:space:]]*$" }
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
  ledger_relation="schema_migrations"
  if grep -Fq "INSERT INTO public.schema_migrations(filename, checksum) VALUES ('${basename}'" "$f"; then
    ledger_relation="public.schema_migrations"
  fi
  echo "INSERT INTO ${ledger_relation}(filename, checksum) VALUES ('$basename', '$computed') ON CONFLICT DO NOTHING;" >> "$tmp"
  mv "$tmp" "$f"
  # mktemp creates 600; init files MUST be world-readable (644) or the
  # container postgres user cannot read the bind-mounted file at
  # docker-entrypoint init time → `psql: error: <file>: Permission denied`
  # (the 600→644 blocker first fixed under DB-013 P1; re-introduced here every
  # time this script rewrote a file). Restore the canonical init-file mode.
  chmod 644 "$f"
  echo "synced: $basename  checksum=$computed"
done

if [[ "$CHECK_ONLY" -eq 1 && "$drift_count" -gt 0 ]]; then
  echo "$drift_count file(s) drifted — run scripts/sync_schema_migrations_checksums.sh (without --check) to fix." >&2
  exit 1
fi

exit 0
