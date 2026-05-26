-- 03_capital_pool_seed.sql
-- Seeds the capital pool configuration for the $12k S6+S7 combined pool.
-- Run once after Phase 10 is deployed. Safe to re-run (ON CONFLICT DO NOTHING).
--
-- Pool design (from DYNAMIC_CAPITAL_POOL.md backtested analysis):
--   Total: $12,000 USDT
--   S6 max: 60% = $7,200 (split across active Binance strategies)
--   S7 max: 40% = $4,800 (residual after S6)
--   Circuit breaker: pause S7 entries when pool < $9,500 (S6 priority preserved)
--
-- To activate:
--   docker exec nautilus-postgres bash -c "psql -U \$(cat /run/secrets/pg_user) -d nautilus \
--     -f /docker-entrypoint-initdb.d/03_capital_pool_seed.sql"

INSERT INTO capital_pool_config (pool_id, total_usdt, cb_threshold)
VALUES ('main', 12000.0, 9500.0)
ON CONFLICT (pool_id) DO NOTHING;

-- S6 AdaptiveTrend strategies (priority=1, total cap $7,200 across all Binance S6)
INSERT INTO capital_pool (pool_id, strategy_id, allocated_usdt, max_usdt, priority)
VALUES
    ('main', 'at_v11_ho_binance', 0, 3600.0, 1),
    ('main', 'at_v11_binance',    0, 3600.0, 1)
ON CONFLICT (pool_id, strategy_id) DO NOTHING;

-- S7 FundingCarry strategy (priority=2, residual up to $4,800)
INSERT INTO capital_pool (pool_id, strategy_id, allocated_usdt, max_usdt, priority)
VALUES
    ('main', 'fra_cnc_p1', 0, 4800.0, 2)
ON CONFLICT (pool_id, strategy_id) DO NOTHING;

INSERT INTO schema_migrations(filename, checksum) VALUES ('03_capital_pool_seed.sql', 'dc9ff0a355bd080a3bc7c044d09c14ca') ON CONFLICT DO NOTHING;
