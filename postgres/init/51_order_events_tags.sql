-- 51_order_events_tags.sql
-- I-4 H1: badge protective/exit orders as "safety" in the Failed Entries panel.
--
-- Operator problem (S8 SAHARA incident, 2026-06-23): a DENIED protective
-- close renders in the Failed Entries panel as a normal, Retry/Modify-able
-- entry. A STOP-typed denial is already discriminated by order_type in
-- /reports/failed-entries, but a MARKET reduce-only protective close
-- (order_type='MARKET') is indistinguishable from a real entry by order_type
-- alone. The canonical signal is the order's "safety" tag, stamped on every
-- protective/exit order by the Phase I discriminator (hard_floor stops + every
-- reduce-only close + the SDK force_exit/close/reduce path), but that signal
-- never reached order_events because the table has no tags column.
--
-- This migration adds a tags TEXT[] column carrying the raw NT order.tags
-- (list[str] | NULL). The NUIBridgeActor enriches each row from the cached
-- Order at write time (the denied order IS in the cache — NT RiskEngine
-- _deny_order adds it before emitting OrderDenied; risk/engine.pyx:1121-1122),
-- so the panel can classify is_safety := 'safety' = ANY(tags) — the ground
-- truth — rather than the order_type='STOP*' proxy. Storing the raw tags
-- (not a precomputed bool) keeps classification at read time and preserves
-- the full tag set for audit / future consumers (cmd:<id>, hard_floor, …).
--
-- No index: the Failed Entries reader already filters by
-- (event_type, ts_event, dismissed_at) via idx_order_events_undismissed_rejections
-- and membership-checks tags in Python over the bounded (≤500-row) result set.
-- A GIN index on tags would only tax the high-frequency order_events write
-- path for no read benefit here.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS — safe on fresh initdb and on the live
-- DB. A nullable array column with no default is a metadata-only change in
-- PostgreSQL (no table rewrite).
--
-- DEPLOY ORDERING (coordinated atomic change, CLAUDE.md §5 rule 10): this
-- migration MUST be applied to the live DB BEFORE the coupled bridge writer
-- (Nautilus_Strategies nui_bridge_actor._insert_order_event) is deployed by a
-- fleet restart. The writer carries a column-existence guard so an out-of-order
-- restart degrades gracefully (writes rows without tags) instead of failing
-- every order_events insert, but the intended order is migration → fleet
-- restart → manager rebuild (reports.py read side is backward-compatible).

ALTER TABLE order_events
    ADD COLUMN IF NOT EXISTS tags TEXT[];

INSERT INTO schema_migrations(filename, checksum) VALUES ('51_order_events_tags.sql', 'c3d8a64ff2a8b4501ab45de078de6a01') ON CONFLICT DO NOTHING;
