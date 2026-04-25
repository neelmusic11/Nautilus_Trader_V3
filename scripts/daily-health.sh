#!/usr/bin/env bash
# daily-health.sh — DBA-style daily health snapshot.
# Cron: 0 9 * * * /path/to/scripts/daily-health.sh > /tmp/v3-daily.log 2>&1
#
# Reports:
#   - Container status table
#   - Top 10 PG tables by size
#   - Recent activity (last 24h candle rows, trade count, alerts)
#   - Disk usage of the postgres volume

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"

echo "═══════════════════════════════════════════════════════════════"
echo "NT-V3 Daily Health   $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "═══════════════════════════════════════════════════════════════"

echo ""
echo "── Containers ─────────────────────────────────────────────────"
docker ps --filter "name=nt-v3" --format 'table {{.Names}}\t{{.Status}}'

echo ""
echo "── Top 10 PG tables by size ──────────────────────────────────"
docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -c "
SELECT
  schemaname AS schema,
  relname AS table,
  pg_size_pretty(pg_total_relation_size(schemaname||'.'||relname)) AS size,
  n_live_tup AS rows
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(schemaname||'.'||relname) DESC
LIMIT 10;
"

echo "── Recent activity (last 24h) ─────────────────────────────────"
docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -c "
SELECT 'candles_24h'    AS metric, COUNT(*)::text AS value FROM candles    WHERE ts > NOW() - INTERVAL '24 hours'
UNION ALL
SELECT 'candles_5m_24h' AS metric, COUNT(*)::text AS value FROM candles_5m WHERE ts > NOW() - INTERVAL '24 hours'
UNION ALL
SELECT 'funding_24h'    AS metric, COUNT(*)::text AS value FROM funding_rates WHERE ts > NOW() - INTERVAL '24 hours'
UNION ALL
SELECT 'candles_max_ts' AS metric, MAX(ts)::text AS value FROM candles WHERE venue='BINANCE'
UNION ALL
SELECT 'strategies_online' AS metric, COUNT(*)::text AS value FROM strategies WHERE status='online';
"

echo "── PG volume disk usage ───────────────────────────────────────"
docker exec -i "$V3_PG_CONTAINER" df -h /var/lib/postgresql/data 2>&1 | head -3 || true

echo ""
echo "═══════════════════════════════════════════════════════════════"
