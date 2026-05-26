-- Performance index for load_funding_rates_s1 in pg_marketdata.py.
-- The query: SELECT symbol, ts, rate FROM funding_rates WHERE ts > NOW() - INTERVAL 'N days' ORDER BY symbol, ts
-- Without this index: full hypertable scan ~2M rows, >10s (exceeds global statement_timeout).
-- With this index: TimescaleDB per-chunk index scans, ~1.3s for 720-day window.
CREATE INDEX IF NOT EXISTS idx_funding_rates_sym_ts_asc
    ON funding_rates (symbol, ts ASC);

INSERT INTO schema_migrations(filename, checksum) VALUES ('24_funding_rates_sym_ts_index.sql', '4ab8b7f2abe900b6ee2705c948c43788') ON CONFLICT DO NOTHING;
