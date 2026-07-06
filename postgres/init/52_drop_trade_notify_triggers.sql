-- 52_drop_trade_notify_triggers.sql
-- Retire the duplicate TRADE_ENTRY / TRADE_EXIT Telegram-notification producers.
--
-- Context
-- -------
-- The NS NUI bridge (strategies/shared/nui_bridge_actor.py) already emits
-- TRADE_ENTRY on PositionOpened and TRADE_EXIT on PositionClosed via
-- `NOTIFY nautilus_events`. The two live_trades triggers created in
-- 15_event_triggers.sql (trg_live_trades_entry / trg_live_trades_exit) emitted
-- the SAME two events a SECOND time — INSERT into `events` -> notify_event()
-- fires the SAME `nautilus_events` channel — so every trade produced FOUR
-- Telegram messages (2 entry + 2 exit) instead of two. TRADE_ENTRY/TRADE_EXIT
-- carry a zero rate-limit cooldown (rate_limiter._DEFAULT_COOLDOWN = 0), so
-- nothing deduped the pair. Operator decision (2026-07-06): the bridge is the
-- single source of truth; these triggers are retired.
--
-- Blast radius (verified 2026-07-06)
-- ----------------------------------
-- Nothing READS events(type IN ('TRADE_ENTRY','TRADE_EXIT')): the telegram
-- relay ingests trade events via LISTEN/NOTIFY (pg_subscriber.py), never by
-- querying the events table, and the canonical trade record is `live_trades`
-- (persistent), not the 7-day-pruned `events` audit rows. The risk_state
-- circuit-breaker triggers from 15_event_triggers.sql are intentionally left
-- INTACT — this migration touches only the two trade triggers + their
-- functions.
--
-- Idempotent: DROP ... IF EXISTS. Safe to re-run and safe on fresh initdb
-- (15_event_triggers.sql creates the pair earlier in lexical order; this file
-- drops them, leaving the target no-trigger state).
--
-- Rollback: postgres/rollback/52_drop_trade_notify_triggers.rollback.sql
-- recreates both functions + triggers verbatim from 15_event_triggers.sql.
--
-- APPLY IS OPERATOR-GATED. Sequence with the bridge deploy: ship the bridge
-- change (canonical strategy_id + enriched TRADE_EXIT) and verify its messages
-- render correctly FIRST; only then apply this drop, so exit messages never
-- transiently lose fields or regress the displayed strategy name.

DROP TRIGGER  IF EXISTS trg_live_trades_entry ON live_trades;
DROP TRIGGER  IF EXISTS trg_live_trades_exit  ON live_trades;
DROP FUNCTION IF EXISTS notify_trade_entry();
DROP FUNCTION IF EXISTS notify_trade_exit();

INSERT INTO schema_migrations(filename, checksum) VALUES ('52_drop_trade_notify_triggers.sql', '075cecd87d8ed75742c59273af60fc39') ON CONFLICT DO NOTHING;
