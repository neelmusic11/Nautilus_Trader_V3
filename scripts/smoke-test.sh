#!/usr/bin/env bash
# smoke-test.sh — end-to-end verification against a running stack
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; FAIL=0
pass() { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }

PORT="${NT_V3_MANAGER_PORT:-8095}"
BASE="http://localhost:${PORT}"

echo -e "${BLU}NT-V3 smoke test against ${BASE}${RST}"

# ── 1. Ping ─────────────────────────────────────────────────────────────────
resp=$(curl -sSf -w '%{http_code}' -o /tmp/nt-v3-smoke.ping "${BASE}/api/v1/ping" 2>/dev/null || echo "FAIL")
if [[ "$resp" == "200" && $(cat /tmp/nt-v3-smoke.ping) == *pong* ]]; then
  pass "GET /api/v1/ping → 200 pong"
else
  fail "GET /api/v1/ping failed (resp=$resp, body=$(cat /tmp/nt-v3-smoke.ping 2>/dev/null))"
fi

# ── 2. Login (with configured password) ─────────────────────────────────────
if [[ -s secrets/nautilus_ui_password.secret ]]; then
  PASSWORD=$(cat secrets/nautilus_ui_password.secret)
  login_resp=$(curl -sS -o /tmp/nt-v3-smoke.login -w '%{http_code}' \
    -H 'Content-Type: application/json' \
    -d "{\"password\":\"${PASSWORD}\"}" \
    "${BASE}/api/v1/token/login" || echo "FAIL")
  if [[ "$login_resp" == "200" ]] && grep -q "access_token" /tmp/nt-v3-smoke.login; then
    pass "POST /api/v1/token/login with configured password → 200 + access_token"
    TOKEN=$(python3 -c "import json; print(json.load(open('/tmp/nt-v3-smoke.login'))['access_token'])")
  else
    fail "Login failed (resp=$login_resp)"
    TOKEN=""
  fi
else
  fail "secrets/nautilus_ui_password.secret missing — cannot test login"
  TOKEN=""
fi

# ── 3. Authed endpoint ──────────────────────────────────────────────────────
if [[ -n "$TOKEN" ]]; then
  strat_resp=$(curl -sS -o /tmp/nt-v3-smoke.strats -w '%{http_code}' \
    -H "Authorization: Bearer $TOKEN" "${BASE}/api/v1/strategies" || echo "FAIL")
  if [[ "$strat_resp" == "200" ]]; then
    pass "GET /api/v1/strategies with token → 200"
  else
    fail "Authed /strategies failed (resp=$strat_resp)"
  fi
fi

# ── 4. Dashboard HTML served ────────────────────────────────────────────────
home_resp=$(curl -sS -o /tmp/nt-v3-smoke.home -w '%{http_code}' "${BASE}/" || echo "FAIL")
if [[ "$home_resp" == "200" ]] && grep -q "Nautilus Trader" /tmp/nt-v3-smoke.home; then
  pass "GET / → 200 + dashboard HTML"
else
  fail "Dashboard HTML not served (resp=$home_resp)"
fi

# ── 5. Static JS served ─────────────────────────────────────────────────────
js_resp=$(curl -sS -o /dev/null -w '%{http_code}' "${BASE}/static/v3/dist/v3_app.js" || echo "FAIL")
[[ "$js_resp" == "200" ]] && pass "GET /static/v3/dist/v3_app.js → 200" || fail "Static JS 404 (resp=$js_resp) — check Dockerfile builder stage + dist/ commit"

# ── 6. Static CSS served ────────────────────────────────────────────────────
css_resp=$(curl -sS -o /dev/null -w '%{http_code}' "${BASE}/static/v3/styles.css" || echo "FAIL")
[[ "$css_resp" == "200" ]] && pass "GET /static/v3/styles.css → 200" || fail "Static CSS 404 (resp=$css_resp)"

# ── 7. Font served ──────────────────────────────────────────────────────────
font_resp=$(curl -sS -o /dev/null -w '%{http_code}' "${BASE}/static/v3/fonts/inter-tight-var.woff2" || echo "FAIL")
[[ "$font_resp" == "200" ]] && pass "GET /static/v3/fonts/inter-tight-var.woff2 → 200" || fail "Self-hosted font 404"

# ── 8. Postgres reachable from manager ──────────────────────────────────────
if docker compose -f docker-compose.yml ps postgres 2>/dev/null | grep -q "Up"; then
  pg_ready=$(docker compose -f docker-compose.yml exec -T postgres pg_isready -U nt_trading_ops -d nt_trading 2>/dev/null || echo "FAIL")
  [[ "$pg_ready" == *accepting* ]] && pass "postgres accepting connections" || fail "postgres not accepting (got: $pg_ready)"
fi

# ── Summary ─────────────────────────────────────────────────────────────────
rm -f /tmp/nt-v3-smoke.*
echo ""
echo "──────────────────────────────────────"
echo -e "${GRN}${PASS} passed${RST}  ${RED}${FAIL} failed${RST}"
echo "──────────────────────────────────────"
[[ $FAIL -eq 0 ]] || exit 1
