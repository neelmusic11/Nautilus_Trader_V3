"""Kill-switch: exclude reconciliation-cleanup closes from the breaker queries.

Reference incident (2026-06-21, S8 elliotv5ho_5m)
-------------------------------------------------
After the universal-force_exit fleet restart, S8's ``live_trades`` held many
``status='closed'`` rows with ``recon_status='cross_strategy_orphan'`` and NULL
``pnl_usdt`` — positions that belonged to OTHER strategies on the shared venue
account, closed by S8's bridge orphan-cleanup. They carry no S8 P&L by
construction. With 11 of 20 closed rows NULL (55%), BOTH kill-switch breakers —
``get_realized_pnl_today_usdt_all`` (daily-loss) and ``find_consec_loss_breaches``
(consec-loss) — tripped their >50%-NULL data-quality skip every cycle, leaving
S8 evaluated by NOTHING but the −15% drawdown breaker.

Root cause: the breaker queries counted these non-fill bookkeeping rows in the
NULL-pnl denominator. Fix (operator decision 2026-06-21, Option A): exclude the
two verified ``status='closed'`` non-fill recon_status values
(``cross_strategy_orphan``, ``cache_says_closed`` — enumerated in
``pg_live_trades._NON_PNL_RECON_CLOSE_STATUSES``) from BOTH queries' scans, so the
denominator and the consec-loss ranking see only real P&L closes. Real closes
(``recon_status`` NULL = fill, or ``'event_closed'`` = authoritative writeback)
stay in and remain subject to the data-quality guard.

This locks the fix two ways (mirrors test_f001_portfolio_stats_upsert):

  1. Always-on structural tests — the denylist holds exactly the two verified
     statuses, and the exclusion fragment is wired into BOTH query sources. A
     future contributor who drops the exclusion or widens it to a status that
     carries real P&L (blinding the breaker) fails these immediately.
  2. Behavioural test against the real postgres container in a session-local
     TEMP TABLE (BEGIN/ROLLBACK — never touches live ``live_trades``), driven by
     the IMPORTED ``_EXCLUDE_NON_PNL_RECON_SQL`` fragment, reproducing the
     incident row-shape and asserting the denominator/ranking exclude the
     cleanup rows. Skips only when the container is unreachable, paired with the
     always-on tests per feedback_skip_in_acceptance_gates_is_silent_failure.

See KILLSWITCH_DAILY_LOSS_AND_AUTONOMOUS_CLOSE_FIX_2026_06_21.md (Follow-ups) and
handover_2026_06_21_forceexit_deploy_killswitch_incident.md.
"""
from __future__ import annotations

import inspect
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

import kill_switch_daemon  # noqa: E402
import pg_live_trades  # noqa: E402


# ── 1. always-on: the denylist + wiring contract ───────────────────────────


def test_denylist_holds_current_verified_nonfill_statuses():
    # These are the current status='closed' writers in the NS bridge
    # (nui_bridge_actor) that intentionally do not write pnl_usdt because they
    # are reconciliation bookkeeping closes, not realized fills. Adding a status
    # here that DOES carry P&L would blind the breaker to real losses — the
    # dangerous direction — so the set stays explicit and pinned.
    assert pg_live_trades._NON_PNL_RECON_CLOSE_STATUSES == (
        "cross_strategy_orphan",
        "cache_says_closed",
        "cross_strategy_duplicate_owner",
        "venue_absent_closed",
    )
    assert (
        kill_switch_daemon._NON_PNL_RECON_CLOSE_STATUSES
        == pg_live_trades._NON_PNL_RECON_CLOSE_STATUSES
    )


def test_cache_verified_open_stamp_is_not_excluded_from_breaker_scans():
    # recon-cache-verified-stamp (NS bridge) stamps HEALTHY OPEN rows with
    # recon_status='cache_verified'. Open rows carry NULL pnl_usdt (unrealized),
    # so it is safety-critical that the breaker exclusion never sweeps them out.
    # Two independent reasons it does not: (a) the denylist is status='closed'
    # scoped and 'cache_verified' is an open-row state; (b) 'cache_verified' is
    # not in the denylist. Pin (b): were it ever added, a real closed loss
    # mislabelled cache_verified with NULL pnl could be hidden from the breaker.
    assert "cache_verified" not in pg_live_trades._NON_PNL_RECON_CLOSE_STATUSES
    assert "cache_verified" not in pg_live_trades._EXCLUDE_NON_PNL_RECON_SQL


def test_venue_present_open_stamp_is_not_excluded_from_breaker_scans():
    # Layer 2 (venue_present) stamps HEALTHY OPEN rows that the venue was observed
    # holding but that are invisible to the strategy-filtered cache (EXTERNAL-tagged).
    # Same safety-critical invariant as cache_verified: open rows carry NULL pnl_usdt,
    # so 'venue_present' must never enter the breaker exclusion — else a real closed
    # loss mislabelled venue_present with NULL pnl could be hidden from the breaker.
    assert "venue_present" not in pg_live_trades._NON_PNL_RECON_CLOSE_STATUSES
    assert "venue_present" not in pg_live_trades._EXCLUDE_NON_PNL_RECON_SQL


def test_exclusion_fragment_is_null_conditional():
    frag = pg_live_trades._EXCLUDE_NON_PNL_RECON_SQL
    # NULL-conditional: a cleanup-status row is excluded ONLY when pnl_usdt IS
    # NULL. COALESCE keeps NULL recon_status (fill closes); the `AND pnl_usdt IS
    # NULL` keeps any cleanup row that carries a real pnl (never hide a real
    # loss). This exact shape is the R1-audit safety fix — do not relax it to an
    # unconditional `NOT IN`.
    assert frag == (
        "NOT (COALESCE(recon_status, '') IN "
        "('cross_strategy_orphan', 'cache_says_closed', "
        "'cross_strategy_duplicate_owner', 'venue_absent_closed') "
        "AND pnl_usdt IS NULL)"
    )
    assert kill_switch_daemon._EXCLUDE_NON_PNL_RECON_SQL == frag


def test_both_breaker_queries_wire_in_the_exclusion():
    # The fix must live in BOTH decision queries, not one. (The daily-loss SUM
    # already ignored NULLs; the bug was the denominator / ranking, present in
    # both.) Source-level assert because the SQL is assembled at call time.
    dl = inspect.getsource(pg_live_trades.get_realized_pnl_today_usdt_all)
    cl = inspect.getsource(pg_live_trades.find_consec_loss_breaches)
    assert "_EXCLUDE_NON_PNL_RECON_SQL" in dl, "daily-loss query missing exclusion"
    assert "_EXCLUDE_NON_PNL_RECON_SQL" in cl, "consec-loss query missing exclusion"


def test_display_metric_is_not_changed_by_the_fix():
    # get_pnl_today_all powers the BOT'S PnL DISPLAY (not a breaker decision) and
    # must keep its prior semantics — the fix is decision-query-scoped only.
    assert "_EXCLUDE_NON_PNL_RECON_SQL" not in inspect.getsource(
        pg_live_trades.get_pnl_today_all
    )


# ── 2. behavioural: real postgres, session-local TEMP TABLE ────────────────

_PG_CONTAINER = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG_CONTAINER],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


# Incident row-shape in a TEMP TABLE: 7 NULL-pnl cleanup closes (orphans +
# cache-flat own close) made MOST RECENT (recon fires at restart = newest
# exit_ts), 1 cleanup-status row that carries a REAL pnl (the live S8 −0.22 — a
# realized close a later recon cycle relabelled cross_strategy_orphan), and 4
# real P&L closes underneath. The 7 NULL cleanup rows are 7/12 = 58% of closes ->
# they WOULD trip the >50%-NULL skip if counted.
#
# The fix must do BOTH: exclude the 7 NULL cleanup rows (restore coverage) AND
# KEEP the −0.22 cleanup-with-pnl row (never hide a real loss — the R1 audit
# safety property). {frag} is the IMPORTED production predicate, so relaxing it to
# an unconditional NOT IN (which would drop the −0.22) breaks this test. The date
# filter (daily-loss "today") is orthogonal and unchanged; we test the exclusion
# predicate's effect on the denominator/ranking directly.
def _behaviour_sql(frag: str) -> str:
    return f"""
BEGIN;
CREATE TEMP TABLE lt_test (
    id BIGSERIAL PRIMARY KEY,
    strategy_id  TEXT NOT NULL,
    status       TEXT NOT NULL,
    recon_status TEXT,
    pnl_usdt     DOUBLE PRECISION,
    exit_ts      TIMESTAMPTZ
) ON COMMIT DROP;
INSERT INTO lt_test (strategy_id, status, recon_status, pnl_usdt, exit_ts) VALUES
    -- 5 cross_strategy_orphan, NULL pnl — newest (restart recon artifacts)
    ('s8', 'closed', 'cross_strategy_orphan', NULL, now() - interval '1 min'),
    ('s8', 'closed', 'cross_strategy_orphan', NULL, now() - interval '2 min'),
    ('s8', 'closed', 'cross_strategy_orphan', NULL, now() - interval '3 min'),
    ('s8', 'closed', 'cross_strategy_orphan', NULL, now() - interval '4 min'),
    ('s8', 'closed', 'cross_strategy_orphan', NULL, now() - interval '5 min'),
    -- 2 cache_says_closed, NULL pnl (own position, cache-flat, no fill)
    ('s8', 'closed', 'cache_says_closed',     NULL, now() - interval '6 min'),
    ('s8', 'closed', 'cache_says_closed',     NULL, now() - interval '7 min'),
    -- 2 current production cleanup statuses (2026-08-07 S3/S8 incident)
    ('s8', 'closed', 'venue_absent_closed', NULL, now() - interval '7 min 10 sec'),
    ('s8', 'closed', 'cross_strategy_duplicate_owner', NULL, now() - interval '7 min 20 sec'),
    -- 1 cross_strategy_orphan that DOES carry a real loss (must be KEPT)
    ('s8', 'closed', 'cross_strategy_orphan', -0.22, now() - interval '8 min'),
    -- 4 REAL closes (fill = NULL recon_status, event_closed = writeback)
    ('s8', 'closed', NULL,                   -0.75, now() - interval '9 min'),
    ('s8', 'closed', NULL,                    0.05, now() - interval '10 min'),
    ('s8', 'closed', 'event_closed',         -3.00, now() - interval '11 min'),
    ('s8', 'closed', 'event_closed',         -1.55, now() - interval '12 min');

-- daily-loss aggregation shape (no date filter; exclusion is the variable)
SELECT 'DL_BEFORE=' || COUNT(*) || ',' || COUNT(pnl_usdt) || ',' ||
       round(COALESCE(SUM(pnl_usdt),0)::numeric, 2)
  FROM lt_test WHERE status='closed';
SELECT 'DL_AFTER='  || COUNT(*) || ',' || COUNT(pnl_usdt) || ',' ||
       round(COALESCE(SUM(pnl_usdt),0)::numeric, 2)
  FROM lt_test WHERE status='closed' AND {frag};

-- consec-loss ranked window (top 3 newest), BEFORE vs AFTER exclusion
WITH r AS (
    SELECT pnl_usdt, ROW_NUMBER() OVER (ORDER BY exit_ts DESC, id DESC) rn
    FROM lt_test WHERE status='closed' AND exit_ts IS NOT NULL)
SELECT 'CL_BEFORE=' || COUNT(*) || ',' || COUNT(pnl_usdt) || ',' ||
       COALESCE(BOOL_AND(pnl_usdt < 0)::text, 'null')
  FROM r WHERE rn <= 3;
WITH r AS (
    SELECT pnl_usdt, ROW_NUMBER() OVER (ORDER BY exit_ts DESC, id DESC) rn
    FROM lt_test WHERE status='closed' AND exit_ts IS NOT NULL AND {frag})
SELECT 'CL_AFTER=' || COUNT(*) || ',' || COUNT(pnl_usdt) || ',' ||
       COALESCE(BOOL_AND(pnl_usdt < 0)::text, 'null')
  FROM r WHERE rn <= 3;
ROLLBACK;
"""


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_exclusion_restores_breaker_coverage_against_real_postgres():
    sql = _behaviour_sql(pg_live_trades._EXCLUDE_NON_PNL_RECON_SQL)
    r = subprocess.run(
        ["docker", "exec", _PG_CONTAINER, "psql", "-U", "nt_trading_ops",
         "-d", "nt_trading", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"behaviour SQL failed: {r.stderr}"
    out = r.stdout

    # ── daily-loss ────────────────────────────────────────────────────────
    # BEFORE: 14 closed / 5 non-NULL -> 64% NULL -> daemon's n_non_null*2 < n_total
    #         (10 < 14) is TRUE -> SKIP (the bug).
    assert "DL_BEFORE=14,5,-5.47" in out, out
    null_ratio_before = (14 - 5) / 14
    assert null_ratio_before > 0.5  # would trip the >50% skip
    # AFTER: only the 7 NULL-pnl cleanup rows are dropped -> 5 closed / 5 non-NULL
    #        -> 0% NULL -> EVALUATED. The −0.22 cleanup-with-pnl row is KEPT, so
    #        n_total is 5 (not 4) and SUM still includes it (−5.47): the safety
    #        property — a mislabelled real loss is never hidden.
    assert "DL_AFTER=5,5,-5.47" in out, out
    null_ratio_after = (5 - 5) / 5
    assert null_ratio_after == 0.0  # n_non_null*2 < n_total is False -> no skip

    # ── consec-loss (top-3 newest) ────────────────────────────────────────
    # BEFORE: the 3 newest are NULL-pnl cross_strategy_orphan -> 0 non-NULL ->
    #         100% NULL -> SKIP; the orphans also crowd out the real window.
    assert "CL_BEFORE=3,0,null" in out, out
    # AFTER: the NULL cleanup rows drop out; the newest kept rows are
    #        {−0.22 (kept cleanup-with-pnl), −0.75, +0.05} -> BOOL_AND(<0) = FALSE
    #        (the +0.05 breaks the streak) -> NO false breach, 0% NULL -> evaluated.
    #        The −0.22 ranking in surfaces proves the kept cleanup-with-pnl row
    #        participates in the consec window too.
    assert "CL_AFTER=3,3,false" in out, out
