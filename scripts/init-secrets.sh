#!/usr/bin/env bash
# init-secrets.sh — interactive secret generator for NT-V3
# Writes ./secrets/*.secret + ./.env (both gitignored)
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log() { echo -e "${BLU}[secrets]${RST} $*"; }
ok()  { echo -e "${GRN}[ ok ]${RST} $*"; }
warn(){ echo -e "${YEL}[warn]${RST} $*"; }

# ── Generate or prompt ──────────────────────────────────────────────────────
mkdir -p secrets
chmod 700 secrets

write_secret() {
  local name="$1" value="$2"
  local file="secrets/${name}.secret"
  if [[ -s "$file" ]]; then
    warn "${file} already exists — keeping existing value"
    return
  fi
  printf '%s' "$value" > "$file"
  chmod 600 "$file"
  ok "Wrote secrets/${name}.secret"
}

prompt_secret() {
  local name="$1" desc="$2" default_action="$3"  # "random" | "blank-ok" | "admin"
  local file="secrets/${name}.secret"
  if [[ -s "$file" ]]; then
    warn "${file} already exists — skipping prompt (delete + rerun to regenerate)"
    return
  fi
  local prompt="? ${desc}"
  case "$default_action" in
    random)   prompt+=" [press Enter for random]: " ;;
    blank-ok) prompt+=" [optional, blank to skip]: " ;;
    admin)    prompt+=" [press Enter for default 'admin' — you'll be asked to change it on first start]: " ;;
  esac
  read -rsp "$prompt" value; echo
  if [[ -z "$value" ]]; then
    case "$default_action" in
      random)   value="$(openssl rand -hex 32)" ;;
      admin)    value="admin"
                warn "Using default password 'admin' — start.sh will prompt to change it." ;;
      blank-ok) write_secret "$name" ""; return ;;
    esac
  fi
  write_secret "$name" "$value"
}

echo -e "${BLU}NT-V3 secret setup${RST}"
echo "Secrets are stored in ./secrets/*.secret with mode 0600 + the dir is gitignored."
echo "Pre-existing secrets are kept as-is. Delete a file first to regenerate it."
echo ""

# Required
# Dashboard password defaults to 'admin' for fast first-login on demo deploys.
# start.sh detects this and prompts the operator to change it before the
# stack is exposed to anyone else.
prompt_secret nautilus_ui_password    "Dashboard password (default 'admin' — change at start.sh)" admin
prompt_secret nautilus_ui_secret      "JWT signing secret (32-byte hex)"      random
prompt_secret pg_password             "Postgres password"                     random

# Compose DSNs from password
PG_PASS="$(cat secrets/pg_password.secret)"
PG_DSN_PROD="postgresql://nt_trading_ops:${PG_PASS}@postgres:5432/nt_trading"
PG_DSN_MD="postgresql://nt_trading_ops:${PG_PASS}@postgres:5432/nt_marketdata"
PG_DSN_OPS="postgresql://nt_trading_ops:${PG_PASS}@postgres:5432/nt_trading"
write_secret pg_dsn            "$PG_DSN_PROD"
write_secret pg_marketdata_dsn "$PG_DSN_MD"
write_secret trading_ops_dsn   "$PG_DSN_OPS"
# Dedicated coordinator DSN is intentionally not derived from the bootstrap
# password. The scoped value is populated by provision-db-credentials.sh.
write_secret accounting_dsn ""
write_secret accounting_manager_dsn ""

# Optional
prompt_secret telegram_bot_token "Telegram bot token (for alerts)" blank-ok
prompt_secret telegram_chat_id   "Telegram chat ID (for alerts)"   blank-ok

# Binance API keys
# Single-line keys can be pasted at the prompt. For multi-line PEM (Ed25519)
# keys, press Enter to skip and write the file directly:
#   cat ~/Downloads/binance_demo_key.pem > ./secrets/binance_demo_api_key.secret
#   chmod 600 ./secrets/binance_demo_api_key.secret
prompt_secret binance_demo_api_key    "Binance DEMO API key (paper trading)"             blank-ok
prompt_secret binance_demo_api_secret "Binance DEMO API secret"                          blank-ok
prompt_secret binance_live_api_key    "Binance LIVE API key (REAL FUNDS — blank = skip)" blank-ok
prompt_secret binance_live_api_secret "Binance LIVE API secret"                          blank-ok

# Market-data API keys (used by binance-data-updater for daily market-cap snapshots)
# Both optional — if blank, the data-updater skips that fetch step. Get keys at:
#   https://coinmarketcap.com/api/   (CMC)
#   https://www.coingecko.com/en/api  (CG)
prompt_secret cmc_api_key             "CoinMarketCap API key (market caps; optional)"    blank-ok
prompt_secret cg_api_key              "CoinGecko API key (market caps fallback; optional)" blank-ok

# .env from .env.example
if [[ ! -f .env ]]; then
  cp .env.example .env
  ok "Wrote .env (copy of .env.example) — edit if you want to change ports / log level"
else
  warn ".env already exists — keeping existing"
fi

# STRATEGIES_DIR — required for any strategy plugin to start. Prompt only if
# .env doesn't already have a non-empty value. STRATEGIES_DIR is in .env (not
# a secret) because it's a host filesystem path, not a credential.
if ! grep -q '^STRATEGIES_DIR=.\+' .env 2>/dev/null; then
  echo ""
  echo -e "${BLU}Strategy code path${RST}"
  echo "STRATEGIES_DIR points at YOUR strategy code on the host. The platform"
  echo "mounts it read-only into every strategy container at /app/strategies."
  echo "Required before any strategies.d/*.yml overlay can start. Leave blank"
  echo "to skip — you can set it later by editing .env."
  read -rp "? Strategies repo absolute path (e.g. /home/me/my-strategies): " strat_dir
  if [[ -n "$strat_dir" ]]; then
    if grep -q '^STRATEGIES_DIR=' .env; then
      sed -i "s|^STRATEGIES_DIR=.*|STRATEGIES_DIR=${strat_dir}|" .env
    else
      echo "STRATEGIES_DIR=${strat_dir}" >> .env
    fi
    ok "Set STRATEGIES_DIR=${strat_dir} in .env"
  else
    warn "STRATEGIES_DIR left empty — set in .env before starting any strategy"
  fi
fi

echo ""
ok "Secret setup complete."
echo ""
echo "What you provided (existing files preserved):"
ls -1 secrets/ 2>/dev/null | awk -F.secret '/.secret/{
  cmd="stat -c %s secrets/" $1 ".secret 2>/dev/null"
  cmd | getline size; close(cmd)
  printf "  %-32s %s\n", $1, (size>0 ? "set" : "(empty — opt-out)")
}'
echo ""
echo "Next steps:"
echo "  ./scripts/setup-host-dirs.sh   # creates ./data/postgres, ./backups, ./logs with right perms"
echo "  ./scripts/preflight.sh         # validates ports + secrets + compose"
echo "  ./scripts/start.sh             # builds + brings up the platform"
