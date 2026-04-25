#!/usr/bin/env bash
# setup_relay.sh — ONE-TIME setup for the telegram-relay system.
#
# Run this ONCE after cloning the repo on a new machine, or after any VPS rebuild.
# Safe to re-run — it is idempotent.
#
# What this script does (and WHY each step is required):
#
#   1. Creates relay_state/ directory (mode 700)
#      WHY: relay_state/ contains control-plane state (chat_id). It must not be
#      world-accessible. The relay container runs as a non-root uid (1000) and
#      writes to this directory via a bind mount.
#
#   2. Creates telegram_chat_id.secret (mode 600)
#      WHY: This file is security-critical: if an attacker can modify it they can
#      redirect operator alerts/commands. Only the service user must be able to
#      write it.
#
#   3. Normalizes secrets/ permissions (dir 700, files 600)
#      WHY: Docker Compose reads the host secret files and injects them into the
#      container at /run/secrets/. The host-side files must never be world-readable.
#
#   4. Validates bot token format
#      WHY: The most common setup failure is a partial token (missing the numeric
#      prefix). This check catches it before the container starts, not minutes later
#      in a debug log that nobody sees.
#
#   5. Tests Telegram API connectivity (getMe)
#      WHY: Verifies the complete chain: host → internet → Telegram → bot token valid.
#      If this fails, the relay will start but silently never deliver any alert.
#
# Usage:
#   bash ops/telegram-relay/setup_relay.sh
#
# Prerequisites:
#   - secrets/telegram_bot_token.secret must exist and contain the full bot token
#     (get from @BotFather → /mybots → API Token)
#     Format: <numeric_id>:<35+char_secret>  e.g.  7123456789:AAFk1yV-apgbWsvSEu...
#   - secrets/redis_url.secret must exist

set -euo pipefail

NT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SECRETS_DIR="$NT/secrets"
RELAY_STATE_DIR="$NT/relay_state"

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  telegram-relay setup"
echo "═══════════════════════════════════════════════════════════"
echo ""

# ── 1. relay_state/ directory ─────────────────────────────────────────────────
echo "[setup] Step 1/5 — relay_state/ directory"
mkdir -p "$RELAY_STATE_DIR"
chmod 700 "$RELAY_STATE_DIR"
echo "        $RELAY_STATE_DIR  (mode 700 ✓)"

# ── 2. telegram_chat_id.secret file ──────────────────────────────────────────
echo "[setup] Step 2/5 — telegram_chat_id.secret"
CHAT_ID_FILE="$RELAY_STATE_DIR/telegram_chat_id.secret"
if [ ! -f "$CHAT_ID_FILE" ]; then
    touch "$CHAT_ID_FILE"
    echo "        Created empty $CHAT_ID_FILE"
else
    # Check for stale wrong-format content (e.g. "Telegram_Bot_Username = ...")
    content=$(cat "$CHAT_ID_FILE" 2>/dev/null || echo "")
    if [ -n "$content" ] && ! echo "$content" | grep -qE '^[0-9]+$'; then
        echo "        WARNING: $CHAT_ID_FILE contains non-numeric content: '$content'"
        echo "        Clearing stale content..."
        echo -n "" > "$CHAT_ID_FILE"
    else
        echo "        $CHAT_ID_FILE already exists"
    fi
fi
chmod 600 "$CHAT_ID_FILE"
echo "        $(ls -la "$CHAT_ID_FILE") ✓"

# ── 3. Normalize secrets/ directory permissions ───────────────────────────────
echo "[setup] Step 3/5 — secrets/ permissions"
chmod 700 "$SECRETS_DIR" 2>/dev/null || true

# NOTE: Docker Compose reads these host files to create /run/secrets/* inside
# the container. Host-side files must never be world-readable.
TOKEN_FILE="$SECRETS_DIR/telegram_bot_token.secret"
if [ ! -f "$TOKEN_FILE" ]; then
    echo ""
    echo "  ❌ ERROR: $TOKEN_FILE does not exist."
    echo "  Create it with your bot token from @BotFather:"
    echo "    echo 'YOUR_FULL_TOKEN' > $TOKEN_FILE"
    echo "  Token format: <numeric_id>:<35+char_secret>"
    echo "  Example:      7123456789:AAFk1yV-apgbWsvSEuQLe7NE_3NH2iSp0"
    echo ""
    exit 1
fi
chmod 600 "$TOKEN_FILE"
echo "        $(ls -la "$TOKEN_FILE") ✓"

# redis_url.secret is required by the relay to subscribe/publish control-plane events.
REDIS_FILE="$SECRETS_DIR/redis_url.secret"
if [ ! -f "$REDIS_FILE" ]; then
    echo "  ❌ ERROR: $REDIS_FILE does not exist."
    exit 1
fi
chmod 600 "$REDIS_FILE"
echo "        $(ls -la "$REDIS_FILE") ✓"

# ── 4. Validate bot token format ──────────────────────────────────────────────
echo "[setup] Step 4/5 — Validate bot token format"
TOKEN=$(cat "$TOKEN_FILE" | tr -d '[:space:]')
TOKEN_LEN=${#TOKEN}
if ! echo "$TOKEN" | grep -qE '^[0-9]+:.+'; then
    echo ""
    echo "  ❌ INVALID TOKEN FORMAT"
    echo "  Token is $TOKEN_LEN characters and does not start with a numeric ID."
    echo "  A valid token looks like: 7123456789:AAFk1yV-apgbWsvSEuQLe7NE_3NH2iSp0"
    echo "  The part before the colon is your bot's numeric ID (get from @BotFather)."
    echo ""
    echo "  Steps to fix:"
    echo "    1. Open Telegram → search @BotFather"
    echo "    2. Send: /mybots"
    echo "    3. Select your bot → API Token"
    echo "    4. Copy the FULL token (including the numbers before the colon)"
    echo "    5. Run: echo 'FULL_TOKEN' > $TOKEN_FILE"
    echo "    6. Re-run this script"
    echo ""
    exit 1
fi
NUMERIC_ID=$(echo "$TOKEN" | cut -d: -f1)
echo "        Token format OK — bot ID: $NUMERIC_ID, length: $TOKEN_LEN chars ✓"

# ── 5. Test Telegram API (getMe) ──────────────────────────────────────────────
echo "[setup] Step 5/5 — Test Telegram API (getMe)"
GETME_RESULT=$(curl -sf "https://api.telegram.org/bot${TOKEN}/getMe" 2>/dev/null || echo '{"ok":false,"description":"curl failed"}')
OK=$(echo "$GETME_RESULT" | python3 -c "import sys,json; d=json.load(sys.stdin); print('yes' if d.get('ok') else 'no')" 2>/dev/null || echo "no")

if [ "$OK" = "yes" ]; then
    BOT_NAME=$(echo "$GETME_RESULT" | python3 -c "import sys,json; d=json.load(sys.stdin); print('@' + d['result'].get('username','?'))" 2>/dev/null || echo "?")
    echo "        Telegram API OK — bot is $BOT_NAME ✓"
else
    DESC=$(echo "$GETME_RESULT" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('description','unknown error'))" 2>/dev/null || echo "unknown")
    echo ""
    echo "  ❌ Telegram API rejected the token: $DESC"
    echo "  The token may have been revoked. Revoke + regenerate in @BotFather."
    echo ""
    exit 1
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  Setup complete. Next steps:"
echo ""
echo "  1. Start the full stack:"
echo "       bash ops/scripts/start_stack.sh"
echo ""
echo "  2. Send /start to your bot ($BOT_NAME) in Telegram"
echo "     The relay will register your chat ID automatically."
echo ""
echo "  3. Verify in relay logs:"
echo "       docker logs telegram-relay --tail 20"
echo "     You should see: 'registered via /start'"
echo "═══════════════════════════════════════════════════════════"
echo ""
