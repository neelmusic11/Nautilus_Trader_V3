-- 38_live_trades_unique_open.sql
-- SLBT Gate-3 Remediation §6.1 NEW-1: SQL-level race guard on live_trades.
--
-- Belt-and-braces against a TOCTOU race between the two writers:
--   1. PgTradeWriter.log_trade_open (nui/sdk/pg_trade_writer.py:198-249)
--      — advisory-locked on (strategy_id, nt_position_id) only.
--   2. NUIBridgeActor._project_cache_to_pg (strategy_actor/shared/
--      nui_bridge_actor.py:3060-3091) — in-memory `if key not in pg_index`
--      guard, not SQL-level NOT EXISTS.
--
-- A race between (1) and (2) can produce duplicate `status='open'` rows
-- for the same `(strategy_id, symbol, pos_dir)`. The bridge's
-- `_prepare_reconciliation_rows` (nui_bridge_actor.py:2130-2185) already
-- closes such duplicates on its next cycle by marking them
-- `status='reconciled_closed', recon_status='reconciled_duplicate'` —
-- but the duplicate is visible to operators (and to the dashboard)
-- between the race firing and the next bridge cycle (1-10s).
--
-- This index closes the race at the SQL boundary. Both writers now fail
-- atomically on the second INSERT and can be converted to ON CONFLICT
-- DO UPDATE to upsert the canonical row. See the cross-repo edit at
-- nui_bridge_actor.py:3071 for the bridge-side conversion.
--
-- Verified SAFE schema-wide (S1, S6, S11, S4, S5): every strategy's
-- _open_positions dict is keyed by symbol with one direction per entry,
-- MAX_OPEN_TRADES limits prevent a second entry for the same symbol+dir,
-- and HEDGE mode uses distinct pos_dir values for long+short on the same
-- symbol. Detailed audit: Explore agent 2026-05-16 (per SLBT plan §6.1).
--
-- Idempotent: CREATE UNIQUE INDEX IF NOT EXISTS + pre-cleanup UPDATE on
-- (status='open' rows only). Uses the same fresh-DB to_regclass guard
-- pattern used across the init migrations.
--
-- Production deployment NOTE: this migration takes ACCESS EXCLUSIVE LOCK
-- on live_trades while building the index. For a heavily-loaded prod DB,
-- run it during a maintenance window OR apply the index manually with
-- CONCURRENTLY (which cannot live inside a transaction and so cannot be
-- included in this init script). The Step-1 pre-cleanup is scoped to
-- duplicate rows only and is bounded by duplicate-count, not table-size,
-- so it remains fast even on a large live_trades.

DO $$
BEGIN
    IF to_regclass('live_trades') IS NOT NULL THEN
        -- Step 1: Close any lingering duplicate `status='open'` rows
        -- BEFORE creating the unique index, otherwise CREATE UNIQUE
        -- INDEX fails. Matches the canonical bridge-side dedup pattern
        -- at nui_bridge_actor.py:2157-2185 (ROW_NUMBER() OVER
        -- PARTITION BY (strategy_id, symbol, pos_dir) keeping the row
        -- most-likely to be truth: non-zero entry_price + non-null
        -- upnl + freshest timestamp). The kept row stays open; older
        -- duplicates close as `reconciled_closed`/`reconciled_duplicate`,
        -- which the live bridge will treat as already-reconciled on
        -- next cycle.
        --
        -- Idempotent: if no duplicates exist, the UPDATE is a no-op.
        -- Bounded by duplicate count, not table size.
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY strategy_id, symbol, COALESCE(pos_dir, 1)
                       ORDER BY
                           CASE WHEN COALESCE(entry_price, 0) > 0 THEN 1 ELSE 0 END DESC,
                           CASE WHEN upnl_usdt IS NOT NULL THEN 1 ELSE 0 END DESC,
                           COALESCE(last_price_ts, recon_ts, entry_ts, created_ts) DESC,
                           id DESC
                   ) AS rn
            FROM live_trades
            WHERE status = 'open'
        )
        UPDATE live_trades lt
           SET status       = 'reconciled_closed',
               recon_status = 'reconciled_duplicate',
               recon_ts     = now(),
               exit_ts      = COALESCE(exit_ts, now()),
               reason       = COALESCE(reason, 'pre_uniq_index_migration')
          FROM ranked r
         WHERE lt.id = r.id
           AND r.rn > 1
           AND lt.status = 'open';

        -- Step 2: enforce the invariant going forward. Open rows from a
        -- single strategy are now constrained to ONE row per
        -- (strategy_id, symbol, pos_dir). Closed/reconciled_closed rows
        -- are excluded from the index so historical rows accumulate
        -- freely.
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
            ON live_trades (strategy_id, symbol, pos_dir)
            WHERE status = 'open';
    END IF;
END $$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('38_live_trades_unique_open.sql', 'a56f24dee476f9a15f45294f320d0efd') ON CONFLICT DO NOTHING;
