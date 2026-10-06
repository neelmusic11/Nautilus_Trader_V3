"""005 — T-P2-05 timestamp integrity: float-epoch app/log/command stamps → timestamptz.

D-P2c (operator-ratified 2026-07-04): standardize the float-epoch columns —
DOUBLE PRECISION holding Unix-epoch SECONDS written by Python `time.time()` — for
the application / log / command tables on `timestamptz`, matching the correct
majority already in the schema (live_trades.entry_ts/created_ts,
order_events.created_at, …). The BIGINT ns-epoch convention on the NT-model tables
(order_events.ts_event/ts_init, funding_adjustments.*, live_trades.*_ns) is
deliberately PRESERVED — it carries NT-engine clock fidelity — and is documented in
docs/sys_docs/ARCHITECTURE.md.

DOCUMENTED CARVE-OUTS (stay double precision, by design):
  * nui_audit_log.ts — folded into the immutable audit-hash-chain preimage by
    47_audit_hash_includes_id.sql (audit_hash_v2 renders it as canonical
    numeric(20,6)). Converting the storage type would make verify_audit_chain()
    report every existing row as tampered; the extra_float_digits defect the audit
    worried about is already closed for THIS column. Left as-is intentionally.
    v_audit_log (a view over nui_audit_log) follows its base column.
  * command_log.created_ts/sent_ts — the whole table is dropped in T-P2-09 (Wave 4).

Columns converted (13), grouped per table so each rewrites ONCE under a single brief
ACCESS EXCLUSIVE lock (row counts at authoring, all small → sub-second rewrite:
nui_logs 6327, notification_events 2038, metadata 502, nui_commands 55, strategies 6,
pair_locks 0):
  metadata.updated_at
  notification_events.created_at (its float default EXTRACT(epoch FROM now()) cannot
    auto-cast → DROP DEFAULT before the TYPE change, restore DEFAULT now() after),
    notification_events.sent_at
  nui_commands.issued_at / completed_at / acked_at / lease_expires_ts
  nui_logs.ts
  pair_locks.created_at
  strategies.last_heartbeat / last_data_ts / registered_at / peak_seeded_at

equity_snapshots.ts (float-epoch) is DROPPED — redundant with the table's own ts_ns
(BIGINT ns-epoch), which becomes the sole time column (D-P2c "one convention per
table"). This is a catalog-only DROP COLUMN (no rewrite) despite 28k rows.

USING to_timestamp(col): every source column holds Unix epoch SECONDS, so
to_timestamp yields the correct tz-aware instant; NULLs map to NULL.

prune_operational_logs() is redefined here: its frozen init-file (42) body compared
notification_events.created_at / nui_commands.* via extract(epoch …) and pruned
equity_snapshots by ts — all type errors once those columns are timestamptz / ts is
gone. The redefinition compares the timestamptz columns directly and prunes
equity_snapshots by ts_ns.

Writers (manager/SDK/relay, ~20 sites) and readers (nt_data.js epoch-math,
commands.py stuck-detection) are converted in lockstep in the SAME PR — a float bind
into a timestamptz column throws at runtime, so the fleet deploy is atomic (trimmed
code fleet-wide, THEN this upgrade) per the Wave-3 runbook.
"""
from __future__ import annotations

from alembic import op

revision = "005_timestamp_convention"
down_revision = "004_operational_money_numeric"
branch_labels = None
depends_on = None


_DROP_RESTART_REGISTRATION_TRIGGER = r"""
DO $restart_registration$
BEGIN
    IF pg_catalog.to_regclass('public.strategy_restart_drawdown_events') IS NOT NULL
       AND pg_catalog.to_regprocedure(
           'public.capture_restart_registration_from_strategy()'
       ) IS NOT NULL THEN
        EXECUTE 'DROP TRIGGER IF EXISTS trg_capture_restart_registration '
            || 'ON public.strategies';
    END IF;
END
$restart_registration$;
"""


_RECREATE_RESTART_REGISTRATION_TRIGGER = r"""
DO $restart_registration$
DECLARE
    trigger_oid pg_catalog.oid;
BEGIN
    IF pg_catalog.to_regclass('public.strategy_restart_drawdown_events') IS NOT NULL
       AND pg_catalog.to_regprocedure(
           'public.capture_restart_registration_from_strategy()'
       ) IS NOT NULL THEN
        EXECUTE 'DROP TRIGGER IF EXISTS trg_capture_restart_registration '
            || 'ON public.strategies';
        EXECUTE 'CREATE TRIGGER trg_capture_restart_registration '
            || 'AFTER INSERT OR UPDATE OF registered_at ON public.strategies '
            || 'FOR EACH ROW EXECUTE FUNCTION '
            || 'public.capture_restart_registration_from_strategy()';
        SELECT t.oid
          INTO trigger_oid
          FROM pg_catalog.pg_trigger AS t
         WHERE t.tgrelid = 'public.strategies'::pg_catalog.regclass
           AND t.tgname = 'trg_capture_restart_registration'
           AND NOT t.tgisinternal;
        EXECUTE 'COMMENT ON TRIGGER trg_capture_restart_registration '
            || 'ON public.strategies IS '
            || pg_catalog.quote_literal(
                'restart-drawdown-57:registration-trigger:' || trigger_oid::TEXT || ':'
                || pg_catalog.md5(pg_catalog.pg_get_triggerdef(trigger_oid))
            );
    END IF;
END
$restart_registration$;
"""


def upgrade() -> None:
    # Fail fast rather than stall the fleet behind the per-table ACCESS EXCLUSIVE
    # rewrites / the ts_ns SET-NOT-NULL scan if a live writer holds a conflicting
    # lock — belt to the Wave-3 writers-quiesced window's drain-check suspenders
    # (mirrors 003/004).
    op.execute("SET LOCAL lock_timeout = '3s'")
    # --- per-table TYPE conversions (each table rewrites once) ----------------
    op.execute(
        "ALTER TABLE metadata "
        "ALTER COLUMN updated_at TYPE timestamptz USING to_timestamp(updated_at);"
    )
    # created_at carries a float default EXTRACT(epoch FROM now()) that cannot
    # auto-cast to timestamptz — drop it first, restore a tz-native default after.
    op.execute(
        "ALTER TABLE notification_events "
        "ALTER COLUMN created_at DROP DEFAULT, "
        "ALTER COLUMN created_at TYPE timestamptz USING to_timestamp(created_at), "
        "ALTER COLUMN created_at SET DEFAULT now(), "
        "ALTER COLUMN sent_at TYPE timestamptz USING to_timestamp(sent_at);"
    )
    op.execute(
        "ALTER TABLE nui_commands "
        "ALTER COLUMN issued_at TYPE timestamptz USING to_timestamp(issued_at), "
        "ALTER COLUMN completed_at TYPE timestamptz USING to_timestamp(completed_at), "
        "ALTER COLUMN acked_at TYPE timestamptz USING to_timestamp(acked_at), "
        "ALTER COLUMN lease_expires_ts TYPE timestamptz USING to_timestamp(lease_expires_ts);"
    )
    op.execute(
        "ALTER TABLE nui_logs "
        "ALTER COLUMN ts TYPE timestamptz USING to_timestamp(ts);"
    )
    op.execute(
        "ALTER TABLE pair_locks "
        "ALTER COLUMN created_at TYPE timestamptz USING to_timestamp(created_at);"
    )
    # Migration 57 owns an UPDATE OF registered_at trigger. PostgreSQL will not
    # alter the column's type while that trigger dependency exists, so remove
    # and provenance-preservingly rebuild it around this one table rewrite.
    op.execute(_DROP_RESTART_REGISTRATION_TRIGGER)
    op.execute(
        "ALTER TABLE strategies "
        "ALTER COLUMN last_heartbeat TYPE timestamptz USING to_timestamp(last_heartbeat), "
        "ALTER COLUMN last_data_ts TYPE timestamptz USING to_timestamp(last_data_ts), "
        "ALTER COLUMN registered_at TYPE timestamptz USING to_timestamp(registered_at), "
        "ALTER COLUMN peak_seeded_at TYPE timestamptz USING to_timestamp(peak_seeded_at);"
    )
    op.execute(_RECREATE_RESTART_REGISTRATION_TRIGGER)
    # equity_snapshots.ts is redundant with ts_ns (BIGINT ns-epoch) — drop it.
    # VERIFY-BEFORE-DESTROY (audit R2 H1): ts_ns becomes the SOLE surviving time column
    # after this DROP, yet it is nullable with no default while `ts` was NOT NULL. Before
    # dropping the irreplaceable `ts`, backfill any legacy NULL ts_ns from ts (live: 0
    # such rows, but the migration must be correct on ANY DB / fresh-initdb replay) and
    # promote ts_ns to NOT NULL — the sole time key must never be NULL, else a NULL row
    # sorts FIRST under `ORDER BY ts_ns DESC` and would read as the latest snapshot.
    op.execute(
        "UPDATE equity_snapshots SET ts_ns = (ts * 1000000000)::bigint "
        "WHERE ts_ns IS NULL AND ts IS NOT NULL;"
    )
    op.execute("ALTER TABLE equity_snapshots ALTER COLUMN ts_ns SET NOT NULL;")
    op.execute("ALTER TABLE equity_snapshots DROP COLUMN ts;")
    # DROP COLUMN cascade-drops idx_equity_strategy_ts (frozen init 27:48 built it on
    # (strategy_id, ts DESC)); the equity/balance/comparison readers now ORDER BY ts_ns,
    # so replace the dropped index with an equivalent one on ts_ns to keep the
    # per-strategy "latest snapshot" lookups index-backed (28k+ rows, growing).
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_equity_strategy_ts_ns "
        "ON equity_snapshots (strategy_id, ts_ns DESC);"
    )

    # --- retention function: match the converted types (init-file 42 body would
    # now raise "timestamptz < double precision" / reference the dropped ts) -----
    op.execute(_PRUNE_FN_V2)


def downgrade() -> None:
    # Revert the schema, then restore the init-file (42) prune function. plpgsql is
    # late-binding so the function body is validated only when called; order is safe.
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        "ALTER TABLE metadata "
        "ALTER COLUMN updated_at TYPE double precision USING extract(epoch FROM updated_at);"
    )
    op.execute(
        "ALTER TABLE notification_events "
        "ALTER COLUMN created_at DROP DEFAULT, "
        "ALTER COLUMN created_at TYPE double precision USING extract(epoch FROM created_at), "
        "ALTER COLUMN created_at SET DEFAULT EXTRACT(epoch FROM now()), "
        "ALTER COLUMN sent_at TYPE double precision USING extract(epoch FROM sent_at);"
    )
    op.execute(
        "ALTER TABLE nui_commands "
        "ALTER COLUMN issued_at TYPE double precision USING extract(epoch FROM issued_at), "
        "ALTER COLUMN completed_at TYPE double precision USING extract(epoch FROM completed_at), "
        "ALTER COLUMN acked_at TYPE double precision USING extract(epoch FROM acked_at), "
        "ALTER COLUMN lease_expires_ts TYPE double precision USING extract(epoch FROM lease_expires_ts);"
    )
    op.execute(
        "ALTER TABLE nui_logs "
        "ALTER COLUMN ts TYPE double precision USING extract(epoch FROM ts);"
    )
    op.execute(
        "ALTER TABLE pair_locks "
        "ALTER COLUMN created_at TYPE double precision USING extract(epoch FROM created_at);"
    )
    op.execute(_DROP_RESTART_REGISTRATION_TRIGGER)
    op.execute(
        "ALTER TABLE strategies "
        "ALTER COLUMN last_heartbeat TYPE double precision USING extract(epoch FROM last_heartbeat), "
        "ALTER COLUMN last_data_ts TYPE double precision USING extract(epoch FROM last_data_ts), "
        "ALTER COLUMN registered_at TYPE double precision USING extract(epoch FROM registered_at), "
        "ALTER COLUMN peak_seeded_at TYPE double precision USING extract(epoch FROM peak_seeded_at);"
    )
    op.execute(_RECREATE_RESTART_REGISTRATION_TRIGGER)
    # Re-add ts (nullable — pre-drop data is not restored; ts_ns retained the time)
    # and restore the frozen-init index on (strategy_id, ts DESC); drop the ts_ns index.
    op.execute("DROP INDEX IF EXISTS idx_equity_strategy_ts_ns;")
    # Restore the original nullable ts_ns (audit R2 H1 promoted it to NOT NULL on upgrade).
    op.execute("ALTER TABLE equity_snapshots ALTER COLUMN ts_ns DROP NOT NULL;")
    op.execute("ALTER TABLE equity_snapshots ADD COLUMN ts double precision;")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_equity_strategy_ts "
        "ON equity_snapshots (strategy_id, ts DESC);"
    )
    op.execute(_PRUNE_FN_V1)


# prune_operational_logs — v2 (post-003): notification_events / nui_commands are
# timestamptz (direct compare); equity_snapshots pruned by ts_ns (BIGINT ns-epoch).
_PRUNE_FN_V2 = r"""
CREATE OR REPLACE FUNCTION prune_operational_logs(
    p_equity_days              int DEFAULT 90,
    p_notification_days        int DEFAULT 90,
    p_strategy_events_days     int DEFAULT 7,
    p_nui_strategy_events_days int DEFAULT 30,
    p_component_state_days     int DEFAULT 30,
    p_nui_commands_days        int DEFAULT 30
)
RETURNS TABLE(tbl text, deleted bigint)
LANGUAGE plpgsql
AS $fn$
DECLARE
    _n bigint;
BEGIN
    -- equity_snapshots.ts (float-epoch) was DROPPED by migration 005; the surviving
    -- time column is ts_ns (BIGINT nanoseconds, NT-clock convention). Compare in the
    -- TIMESTAMP domain (to_timestamp(ts_ns/1e9) < cutoff) rather than converting the
    -- cutoff to a ns-bigint — the latter's (epoch * 1e9)::bigint overflows bigint for
    -- large retention windows (out-of-range past instants), whereas to_timestamp
    -- handles the full range safely.
    DELETE FROM equity_snapshots
     WHERE to_timestamp(ts_ns / 1000000000.0) < now() - make_interval(days => p_equity_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'equity_snapshots'; deleted := _n; RETURN NEXT;

    -- notification_events.created_at is timestamptz (migration 005) → direct compare.
    DELETE FROM notification_events
     WHERE created_at < now() - make_interval(days => p_notification_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'notification_events'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'strategy'
       AND created_at < now() - make_interval(days => p_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'nui_strategy'
       AND created_at < now() - make_interval(days => p_nui_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:nui_strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'component_state'
       AND created_at < now() - make_interval(days => p_component_state_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:component_state'; deleted := _n; RETURN NEXT;

    -- nui_commands.completed_at/issued_at are timestamptz (migration 005);
    -- TERMINAL rows only — pending/processing are in-flight, never pruned.
    DELETE FROM nui_commands
     WHERE status IN ('done', 'failed')
       AND COALESCE(completed_at, issued_at) < now() - make_interval(days => p_nui_commands_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'nui_commands'; deleted := _n; RETURN NEXT;

    RETURN;
END;
$fn$;
"""

# prune_operational_logs — v1 (init-file 42 body), restored on downgrade. Compares the
# then-float-epoch equity_snapshots.ts / notification_events.created_at / nui_commands.*
# via extract(epoch …).
_PRUNE_FN_V1 = r"""
CREATE OR REPLACE FUNCTION prune_operational_logs(
    p_equity_days              int DEFAULT 90,
    p_notification_days        int DEFAULT 90,
    p_strategy_events_days     int DEFAULT 7,
    p_nui_strategy_events_days int DEFAULT 30,
    p_component_state_days     int DEFAULT 30,
    p_nui_commands_days        int DEFAULT 30
)
RETURNS TABLE(tbl text, deleted bigint)
LANGUAGE plpgsql
AS $fn$
DECLARE
    _n bigint;
BEGIN
    DELETE FROM equity_snapshots
     WHERE ts < extract(epoch FROM now() - make_interval(days => p_equity_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'equity_snapshots'; deleted := _n; RETURN NEXT;

    DELETE FROM notification_events
     WHERE created_at < extract(epoch FROM now() - make_interval(days => p_notification_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'notification_events'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'strategy'
       AND created_at < now() - make_interval(days => p_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'nui_strategy'
       AND created_at < now() - make_interval(days => p_nui_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:nui_strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'component_state'
       AND created_at < now() - make_interval(days => p_component_state_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:component_state'; deleted := _n; RETURN NEXT;

    DELETE FROM nui_commands
     WHERE status IN ('done', 'failed')
       AND COALESCE(completed_at, issued_at)
           < extract(epoch FROM now() - make_interval(days => p_nui_commands_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'nui_commands'; deleted := _n; RETURN NEXT;

    RETURN;
END;
$fn$;
"""
