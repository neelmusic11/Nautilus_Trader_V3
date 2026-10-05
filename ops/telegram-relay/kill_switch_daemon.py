"""
kill_switch_daemon.py — Per-strategy threshold pause guard.

Runs as a separate asyncio task, independent of the strategy process.
Polls every POLL_INTERVAL_S (default 60s).

Triggers a per-strategy entry pause when ANY of:
  - daily_loss_pct  <= -15%   (today's realized PnL / initial equity)
  - consecutive_losses >= 8   (more than 7 closed losing trades)

Systemwide pause/resume/kill remains user-command only and confirmation-gated.
This daemon never emits fleet-wide commands.

On per-strategy trigger:
  1. Enqueues a `pause` command for the affected strategy only.
  2. Stores a per-strategy watermark in metadata so the same closed trades
     cannot re-trigger after the pause/resume cycle.
  3. Fires KILL_SWITCH_TRIGGERED event through relay (→ Telegram).

Cooldown:
  - After trigger, the kill switch daemon does NOT re-fire for COOLDOWN_SECONDS (3600s)
  - During cooldown, /resume <name> can resume one strategy, but does not
    clear the systemwide cooldown
  - The relay's confirmed /resume_all clears the systemwide cooldown
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from enum import Enum
from typing import Any

log = logging.getLogger(__name__)

# No in-memory equity state — peaks are authoritative in NUI DB (strategies.equity_peak).
# SDK updates peak atomically on each report_equity(). Registration/restart
# never clears it: this is the continuous lifetime high-water safety basis.

POLL_INTERVAL_S  = int(os.environ.get("KILL_SWITCH_POLL_S", "60"))
COOLDOWN_SECONDS = int(os.environ.get("KILL_SWITCH_COOLDOWN_S", "3600"))

# Thresholds (configurable via env). FRACTIONAL contract — -0.05 = -5%.
# Setting these as percent-points (e.g. "-5.0" meaning "-5%") would silently
# disarm the kill switch because the daily-PnL stream and these thresholds
# would no longer share units. The sanity check below catches that footgun.
DAILY_LOSS_THRESHOLD   = float(os.environ.get("KILL_DAILY_LOSS",   "-0.15"))   # -15%
MAX_DRAWDOWN_THRESHOLD = float(os.environ.get("KILL_MAX_DRAWDOWN", "-0.15"))   # -15%
CONSEC_LOSSES          = int(os.environ.get("KILL_CONSEC_LOSSES",  "8"))

# Operator-facing footgun guard (R1 F2 + R2-1 audit).
# Fractional contract: -0.05 means -5%. If either threshold has
# |value| > 1.0, the operator most likely confused units and meant
# percent-points (e.g. set KILL_DAILY_LOSS=-5.0 thinking "-5%"). Under
# the fractional contract that value means -500%, which never trips —
# silently disarming the kill switch. Refuse to arm so the relay fails
# loudly at startup instead of running unprotected.
if abs(DAILY_LOSS_THRESHOLD) > 1.0 or abs(MAX_DRAWDOWN_THRESHOLD) > 1.0:
    raise SystemExit(
        "Kill-switch threshold is mis-configured. "
        f"KILL_DAILY_LOSS={DAILY_LOSS_THRESHOLD!r}, "
        f"KILL_MAX_DRAWDOWN={MAX_DRAWDOWN_THRESHOLD!r}. "
        "Both must be FRACTIONAL values in [-1.0, 1.0] "
        "(e.g. -0.05 for -5%, -0.15 for -15%). "
        "If you intentionally want to disable a threshold, set its "
        "value to a clearly out-of-range fraction like -0.999 (-99.9%). "
        "Refusing to arm so this misconfiguration does not silently "
        "disable the kill switch."
    )
# Grace window (seconds) after equity_peak is first seeded by report_equity().
# During this window the drawdown check is skipped only after first-boot seed.
SEED_GRACE_S           = int(os.environ.get("KILL_SEED_GRACE_S",   "600"))  # 10 min

RESTART_BASELINE_WARN_INTERVAL_S = int(
    os.environ.get("KILL_RESTART_BASELINE_WARN_INTERVAL_S", "900")
)
_restart_baseline_warned_at: dict[tuple[str, str, str], float] = {}

CONSEC_WATERMARK_KEY = "auto_pause_loss_guard_consec_watermark_trade_id"
DAILY_WATERMARK_KEY = "auto_pause_loss_guard_daily_watermark_trade_id"
LAST_REASON_KEY = "auto_pause_loss_guard_last_reason"
LAST_ACTION_KEY = "auto_pause_loss_guard_last_action"

_NON_PNL_RECON_CLOSE_STATUSES: tuple[str, ...] = (
    "cross_strategy_orphan",
    "cache_says_closed",
    "cross_strategy_duplicate_owner",
    "venue_absent_closed",
)
_EXCLUDE_NON_PNL_RECON_SQL: str = (
    "NOT (COALESCE(recon_status, '') IN ("
    + ", ".join("'" + _s + "'" for _s in _NON_PNL_RECON_CLOSE_STATUSES)
    + ") AND pnl_usdt IS NULL)"
)


class ThresholdBreach(str):
    """String-compatible breach reason plus action metadata."""

    def __new__(
        cls,
        reason: str,
        *,
        strategy_id: str | None = None,
        kind: str = "alert",
        watermark_key: str | None = None,
        max_trade_id: int | None = None,
        auto_pause: bool = False,
    ):
        obj = str.__new__(cls, reason)
        obj.strategy_id = strategy_id
        obj.kind = kind
        obj.watermark_key = watermark_key
        obj.max_trade_id = max_trade_id
        obj.auto_pause = auto_pause
        return obj


class KillSwitchState:
    """Shared state object — referenced by relay for /resume command handling."""

    def __init__(self) -> None:
        self.cooldown_until: float = 0.0    # Unix ts when cooldown ends
        self.last_trigger:   str   = ""     # reason string
        self.triggered_count: int  = 0
        self._resume_ack_reason: str = ""

    @property
    def in_cooldown(self) -> bool:
        return time.time() < self.cooldown_until

    def trigger(self, reason: str) -> None:
        self.cooldown_until   = time.time() + COOLDOWN_SECONDS
        self.last_trigger     = reason
        self._resume_ack_reason = ""
        self.triggered_count += 1
        log.warning(f"[kill_switch] TRIGGERED: {reason}. Cooldown until {self.cooldown_until:.0f}")

    def clear_cooldown(self) -> None:
        self.cooldown_until = 0.0
        if self.last_trigger:
            self._resume_ack_reason = self.last_trigger

    def should_suppress_repeat(self, reason: str) -> bool:
        return bool(reason and self._resume_ack_reason == reason)

    def clear_repeat_suppression(self) -> None:
        self._resume_ack_reason = ""


def build_drawdown_evidence(
    strategy_id: str,
    capital_state: dict[str, Any],
    restart_state: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Calculate each drawdown only against its explicitly declared basis."""
    current_raw = capital_state.get("equity")
    peak_raw = capital_state.get("peak")
    try:
        current = float(current_raw)
    except (TypeError, ValueError, OverflowError):
        current = math.nan
    try:
        peak = float(peak_raw)
    except (TypeError, ValueError, OverflowError):
        peak = math.nan

    lifetime_available = (
        math.isfinite(current) and current > 0 and math.isfinite(peak) and peak > 0
    )
    lifetime = {
        "basis": "lifetime_high_water",
        "available": lifetime_available,
        "drawdown": ((current - peak) / peak) if lifetime_available else None,
        "baseline_equity": peak if lifetime_available else None,
        "current_equity": current if math.isfinite(current) else None,
        "state": "AVAILABLE" if lifetime_available else "UNAVAILABLE",
    }

    restart = restart_state or {}
    event_state = str(restart.get("state") or "MISSING")
    baseline_raw = restart.get("baseline_equity")
    try:
        restart_baseline = float(baseline_raw)
    except (TypeError, ValueError, OverflowError):
        restart_baseline = math.nan
    restart_available = (
        event_state == "ESTABLISHED"
        and math.isfinite(current)
        and current > 0
        and math.isfinite(restart_baseline)
        and restart_baseline > 0
    )
    restart_reason = None
    if not restart_available:
        restart_reason = (
            "malformed_baseline" if event_state == "ESTABLISHED"
            else "missing_event" if event_state == "MISSING"
            else "baseline_not_established"
        )
    container_restart = {
        "basis": "container_restart",
        "available": restart_available,
        "drawdown": (
            (current - restart_baseline) / restart_baseline
            if restart_available else None
        ),
        "baseline_equity": restart_baseline if restart_available else None,
        "current_equity": current if math.isfinite(current) else None,
        "event_id": restart.get("event_id"),
        "state": event_state,
        "source": restart.get("source"),
        "established_at": restart.get("established_at"),
        "reason": restart_reason,
    }
    return {
        "strategy_id": strategy_id,
        "lifetime_high_water": lifetime,
        # Generic legacy metadata is intentionally not an authority. A future
        # typed approval workflow can populate this independent basis.
        "operator_approval": {
            "basis": "operator_approval",
            "available": False,
            "drawdown": None,
            "state": "UNAVAILABLE",
            "reason": "no_typed_operator_baseline",
        },
        "container_restart": container_restart,
    }


def _warn_unavailable_restart_baseline(strategy_id: str, restart: dict[str, Any]) -> None:
    if restart.get("available"):
        return
    state = str(restart.get("state") or "MISSING")
    event_id = str(restart.get("event_id") or "none")
    key = (strategy_id, event_id, state)
    now = time.time()
    if now - _restart_baseline_warned_at.get(key, 0.0) < RESTART_BASELINE_WARN_INTERVAL_S:
        return
    _restart_baseline_warned_at[key] = now
    log.warning(
        "[kill_switch] %s: container-restart drawdown unavailable "
        "(event_id=%s state=%s reason=%s). Lifetime high-water policy remains active.",
        strategy_id,
        event_id,
        state,
        restart.get("reason") or "unknown",
    )
class TerminalKilledState(str, Enum):
    """Authoritative terminal status used to gate restart and resume actuation."""

    KILLED = "KILLED"
    NOT_KILLED = "NOT_KILLED"
    UNKNOWN = "UNKNOWN"


def get_terminal_killed_state(strategy_id: str) -> TerminalKilledState:
    """Read one strategy's terminal kill state, failing closed on uncertainty.

    This deliberately does not use the historical boolean interface: callers that
    actuate containers or resume entries must distinguish a confirmed non-killed
    strategy from an unavailable or malformed state read.
    """
    sid = str(strategy_id or "").strip()
    if not sid:
        return TerminalKilledState.UNKNOWN
    try:
        import psycopg2
        from dsn import resolve_dsn_or_none

        dsn = resolve_dsn_or_none("trading_ops")
        if not dsn:
            return TerminalKilledState.UNKNOWN
        conn = None
        try:
            conn = psycopg2.connect(
                dsn, connect_timeout=5, options="-c statement_timeout=10000",
            )
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT state, version FROM strategy_terminal_kill_latch "
                    "WHERE strategy_id=%s",
                    (sid,),
                )
                row = cur.fetchone()
            if row is None:
                return TerminalKilledState.NOT_KILLED
            if not isinstance(row, (tuple, list)) or len(row) != 2:
                return TerminalKilledState.UNKNOWN
            status = row[0]
            version = row[1]
            if (
                not isinstance(status, str)
                or status not in (TerminalKilledState.KILLED.value, TerminalKilledState.NOT_KILLED.value)
                or isinstance(version, bool)
                or int(version) <= 0
            ):
                return TerminalKilledState.UNKNOWN
            return TerminalKilledState(status)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    except Exception:
        log.exception("[kill_switch] terminal killed-state lookup failed for %r", sid)
        return TerminalKilledState.UNKNOWN


def is_strategy_killed(strategy_id: str) -> bool:
    """Compatibility wrapper for non-actuating callers; automation must use enum."""
    return get_terminal_killed_state(strategy_id) is TerminalKilledState.KILLED


async def run_kill_switch_daemon(relay, state: KillSwitchState) -> None:
    """
    Async coroutine — polls every POLL_INTERVAL_S seconds.
    Never returns unless cancelled. Never raises.
    """
    log.info(f"[kill_switch] Daemon started (poll={POLL_INTERVAL_S}s, "
             f"daily_loss={DAILY_LOSS_THRESHOLD:.0%}, "
             f"drawdown={MAX_DRAWDOWN_THRESHOLD:.0%}, "
             f"consec_losses={CONSEC_LOSSES})")

    while True:
        await asyncio.sleep(POLL_INTERVAL_S)

        if state.in_cooldown:
            continue

        try:
            loop = asyncio.get_running_loop()
            breach = await loop.run_in_executor(None, _check_thresholds)
        except asyncio.CancelledError:
            raise
        except Exception:
            # R1 audit RT-F2 — was `log.debug(...)`; the production
            # telegram-relay logger runs at WARNING level, so a DEBUG
            # swallow is invisible to operators and is precisely what
            # hid the V2 `TRADES_DIR` AttributeError for months. WARNING
            # with exception traceback is loud enough for the operator
            # to notice when the safety mechanism degrades.
            log.exception(
                "[kill_switch] Threshold-check raised; this cycle's "
                "evaluation was discarded. The kill-switch will retry "
                "next poll. Investigate the traceback for the underlying "
                "cause (typically a PG-read failure)."
            )
            continue

        if not breach:
            state.clear_repeat_suppression()
            continue

        trigger_reason = str(breach)
        if state.should_suppress_repeat(trigger_reason):
            log.warning(
                "[kill_switch] Suppressing repeated trigger after operator "
                "resume; reason unchanged: %s",
                trigger_reason,
            )
            continue

        # R1 audit RT-F5 — defense in depth: `_fire_kill_switch` catches
        # its own internal failures, but the daemon's docstring promises
        # "Never returns unless cancelled. Never raises." An unforeseen
        # exception escaping the helper would silently kill the daemon
        # coroutine and the kill-switch would be inert until container
        # restart. Catch and log; the cooldown clock was already set
        # inside `_fire_kill_switch.state.trigger()` so a partial fire
        # still suppresses repeat firing.
        try:
            await _fire_kill_switch(relay, state, breach)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception(
                "[kill_switch] Unexpected exception escaped the trigger "
                "fan-out helper. The kill-switch was likely partially "
                "fired (state was set; PG enqueues may or may not have "
                "landed). Inspect PG `nui_commands` and container logs."
            )


async def _fire_kill_switch(
    relay, state: KillSwitchState, breach: ThresholdBreach | str,
) -> None:
    """Execute the kill-switch threshold alert.

    Behaviour:
      1. Mark the state as triggered (starts the cooldown clock).
      2. Emit the KILL_SWITCH_TRIGGERED event so the relay routes a
         Telegram alert to the operator.

    Exposed as a standalone async function (instead of inline inside
    ``run_kill_switch_daemon``) so the breach→operator-alert wiring can be
    exercised in tests without driving the polling loop. The function never
    raises: Telegram notification failures are caught and logged so the
    surrounding daemon loop keeps running through the cooldown window.

    Closes NT-V3 #46 — the integration-test gap that left the
    breach→alert wiring untested.
    """
    trigger_reason = str(breach)
    auto_paused = False
    pause_command_id = None
    if isinstance(breach, ThresholdBreach) and breach.auto_pause and breach.strategy_id:
        try:
            pause_command_id = _enqueue_strategy_pause(breach)
            _persist_breach_watermark(breach, pause_command_id)
            auto_paused = pause_command_id is not None
        except Exception:
            log.exception(
                "[kill_switch] Per-strategy auto-pause FAILED for %s after "
                "threshold breach. The daemon will retry next poll unless a "
                "watermark already landed.",
                breach.strategy_id,
            )

    # ── Trigger ──────────────────────────────────────────────────────────────
    state.trigger(trigger_reason)
    if auto_paused:
        log.warning(
            "[kill_switch] Per-strategy pause enqueued for %s (command_id=%s). "
            "No systemwide pause/force-exit commands were enqueued.",
            getattr(breach, "strategy_id", "unknown"),
            pause_command_id,
        )
    else:
        log.warning(
            "[kill_switch] ACTION REQUIRED: threshold breached; no systemwide "
            "pause/force-exit commands were enqueued. Confirm explicitly with "
            "/pause_all or /kill_all only if fleet-wide operator action is required."
        )

    # R1 audit RT-F5 — Telegram notify path is independent of the
    # fan-out and the daemon must NOT crash on a notify-side failure
    # (Telegram API outage, relay's own internal raise from rate
    # limiter / formatter / mute_state, etc.). The safety mechanism
    # already fired; the operator's alert is best-effort.
    try:
        await relay.on_event("KILL_SWITCH_TRIGGERED", {
            "strategy_id": getattr(breach, "strategy_id", None) or "system",
            "reason":      trigger_reason,
            "cooldown_s":  COOLDOWN_SECONDS,
        })
    except Exception:
        log.exception(
            "[kill_switch] Telegram notify FAILED after threshold breach. "
            "No automatic trading commands were enqueued; inspect container "
            "logs and issue an explicit confirmed /pause_all or /kill_all if "
            "operator action is required."
        )


def _pg_query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    try:
        import psycopg2
        import psycopg2.extras
        from dsn import resolve_dsn_or_none
    except Exception:
        return []
    dsn = resolve_dsn_or_none("trading_ops")
    if not dsn:
        return []
    conn = None
    try:
        conn = psycopg2.connect(dsn, connect_timeout=5, options="-c statement_timeout=10000")
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        conn.commit()
        return [dict(r) for r in rows]
    except Exception:
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        log.exception("[kill_switch] PG helper query failed")
        return []
    finally:
        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass


def _pg_dsn_configured() -> bool:
    try:
        from dsn import resolve_dsn_or_none
        return bool(resolve_dsn_or_none("trading_ops"))
    except Exception:
        return False


def _pg_execute(sql: str, params: tuple = ()) -> None:
    try:
        import psycopg2
        from dsn import resolve_dsn_or_none
    except Exception:
        return
    dsn = resolve_dsn_or_none("trading_ops")
    if not dsn:
        return
    conn = None
    try:
        conn = psycopg2.connect(dsn, connect_timeout=5, options="-c statement_timeout=10000")
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    except Exception:
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        log.exception("[kill_switch] PG helper execute failed")
    finally:
        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass


def _metadata_int_map(key: str) -> dict[str, int]:
    rows = _pg_query(
        "SELECT strategy_id, value FROM metadata WHERE key=%s",
        (key,),
    )
    out: dict[str, int] = {}
    for row in rows:
        try:
            out[str(row["strategy_id"])] = int(str(row.get("value") or "0"))
        except Exception:
            continue
    return out


def _set_metadata(strategy_id: str, key: str, value: str) -> None:
    _pg_execute(
        """
        INSERT INTO metadata(strategy_id, key, value, updated_at)
        VALUES (%s, %s, %s, now())
        ON CONFLICT (strategy_id, key)
        DO UPDATE SET value=EXCLUDED.value, updated_at=EXCLUDED.updated_at
        """,
        (strategy_id, key, value),
    )


def _daily_loss_rows_since_watermark() -> dict[str, tuple[float, int, int, int]]:
    rows = _pg_query(
        """
        WITH wm AS (
            SELECT strategy_id, COALESCE(NULLIF(value, '')::bigint, 0) AS watermark_id
            FROM metadata
            WHERE key = %s
        )
        SELECT
            lt.strategy_id,
            COUNT(*) AS n_total,
            COUNT(COALESCE(lt.pnl_usdt_num, lt.pnl_usdt::numeric)) AS n_non_null,
            COALESCE(SUM(COALESCE(lt.pnl_usdt_num, lt.pnl_usdt::numeric)), 0.0) AS total_pnl_usdt,
            COALESCE(MAX(lt.id), 0) AS max_trade_id
        FROM live_trades lt
        LEFT JOIN wm ON wm.strategy_id = lt.strategy_id
        WHERE lt.status = 'closed'
          AND lt.exit_ts >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
          AND lt.id > COALESCE(wm.watermark_id, 0)
          AND """ + _EXCLUDE_NON_PNL_RECON_SQL.replace("recon_status", "lt.recon_status").replace("pnl_usdt", "lt.pnl_usdt") + """
        GROUP BY lt.strategy_id
        """,
        (DAILY_WATERMARK_KEY,),
    )
    out: dict[str, tuple[float, int, int, int]] = {}
    for r in rows:
        sid = str(r.get("strategy_id") or "")
        if not sid:
            continue
        out[sid] = (
            float(r.get("total_pnl_usdt") or 0.0),
            int(r.get("n_non_null") or 0),
            int(r.get("n_total") or 0),
            int(r.get("max_trade_id") or 0),
        )
    return out


def _consec_loss_breaches_since_watermark(n_required: int) -> tuple[
    list[tuple[str, list[float], int]],
    list[tuple[str, int, int]],
]:
    if int(n_required) <= 0:
        return [], []
    rows = _pg_query(
        """
        WITH wm AS (
            SELECT strategy_id, COALESCE(NULLIF(value, '')::bigint, 0) AS watermark_id
            FROM metadata
            WHERE key = %s
        ),
        ranked AS (
            SELECT
                lt.strategy_id,
                lt.id,
                lt.pnl_usdt,
                ROW_NUMBER() OVER (
                    PARTITION BY lt.strategy_id
                    ORDER BY lt.exit_ts DESC, lt.id DESC
                ) AS rn
            FROM live_trades lt
            LEFT JOIN wm ON wm.strategy_id = lt.strategy_id
            WHERE lt.status = 'closed'
              AND lt.exit_ts IS NOT NULL
              AND lt.id > COALESCE(wm.watermark_id, 0)
              AND """ + _EXCLUDE_NON_PNL_RECON_SQL.replace("recon_status", "lt.recon_status").replace("pnl_usdt", "lt.pnl_usdt") + """
        )
        SELECT
            strategy_id,
            COUNT(*) AS n_total,
            COUNT(pnl_usdt) AS n_non_null,
            ARRAY_AGG(pnl_usdt ORDER BY rn) AS recent_pnls,
            COALESCE(MAX(id), 0) AS max_trade_id,
            BOOL_AND(pnl_usdt < 0) AS all_non_null_negative
        FROM ranked
        WHERE rn <= %s
        GROUP BY strategy_id
        HAVING COUNT(*) >= %s
        ORDER BY strategy_id
        """,
        (CONSEC_WATERMARK_KEY, int(n_required), int(n_required)),
    )
    breaches: list[tuple[str, list[float], int]] = []
    warnings: list[tuple[str, int, int]] = []
    for r in rows:
        sid = str(r.get("strategy_id") or "")
        if not sid:
            continue
        n_total = int(r.get("n_total") or 0)
        n_non_null = int(r.get("n_non_null") or 0)
        if n_total <= 0:
            continue
        if (n_total - n_non_null) / n_total > 0.5:
            warnings.append((sid, n_non_null, n_total))
            continue
        if r.get("all_non_null_negative") is True and n_non_null >= 1:
            pnls = [float(p) for p in (r.get("recent_pnls") or []) if p is not None]
            breaches.append((sid, pnls, int(r.get("max_trade_id") or 0)))
    return breaches, warnings


def _enqueue_strategy_pause(breach: ThresholdBreach) -> int | None:
    import commands_writer as _cw
    payload = {
        "source": "auto_pause_loss_guard",
        "kind": breach.kind,
        "reason": str(breach),
        "watermark_trade_id": breach.max_trade_id,
    }
    return _cw.write_kill_latched_pause(
        breach.strategy_id,
        payload,
        reason=str(breach),
        source="kill_switch_daemon",
        actor="auto_pause_loss_guard",
    )


def _persist_breach_watermark(breach: ThresholdBreach, command_id: int | None) -> None:
    if not breach.strategy_id:
        return
    if breach.watermark_key and breach.max_trade_id is not None:
        _set_metadata(breach.strategy_id, breach.watermark_key, str(int(breach.max_trade_id)))
    _set_metadata(breach.strategy_id, LAST_REASON_KEY, str(breach))
    _set_metadata(
        breach.strategy_id,
        LAST_ACTION_KEY,
        json.dumps({
            "kind": breach.kind,
            "command_id": command_id,
            "watermark_trade_id": breach.max_trade_id,
            "ts": int(time.time()),
        }, sort_keys=True),
    )


def _check_thresholds() -> ThresholdBreach | None:
    """
    Blocking check of kill-switch thresholds.
    Returns a reason string if any threshold is breached, else None.
    """
    try:
        import queries as q

        # R1 audit RT-F3 — surface PG unavailability so a silent-degrade
        # doesn't hide a blind safety mechanism. `_trades_available()`
        # returning False means daily-loss + consec-loss reads will
        # quietly return empty; the drawdown check uses a separate
        # connection path (`get_nui_capital_state`) so it may still
        # work, but if PG is fully down it will also fail. Either way
        # the operator needs to know.
        try:
            trades_ok = q._trades_available()
        except Exception:
            trades_ok = False
        if not trades_ok:
            log.warning(
                "[kill_switch] PG trade-read unavailable this cycle. "
                "Daily-loss and consecutive-loss checks are SKIPPED. "
                "Drawdown still runs against the `strategies` table. "
                "The kill-switch is partially blind until PG recovers."
            )

        # ── 1. Daily loss ─────────────────────────────────────────────────────
        # R2 audit R2-F2 follow-up — per-branch try/except isolation. An
        # unexpected exception from `get_pnl_today` must NOT propagate to
        # the function-level outer except (which would silently skip both
        # consec-loss and drawdown — exactly the dead-branch class that
        # NT-V3 #45 closed for consec-loss). On failure: log loudly with
        # traceback so the operator sees the safety mechanism degrading,
        # then fall through to consec-loss + drawdown with an empty pnl
        # map (no daily-loss breach this cycle).
        #
        # R1 audit A7 + R2-B/F follow-up — this wrap is a layer-2 net.
        # Layer 1 is queries.py's own inner try/except inside
        # `get_pnl_today` (see queries.py:540 — wraps the PG read,
        # log.warning on failure, returns ``{}``). This wrap (layer 2)
        # only fires if layer 1 regresses to re-raise OR if attribute
        # lookup on `q.get_pnl_today` itself raises AttributeError
        # because the helper was renamed/removed. Production trigger
        # frequency today is ~zero; keep the wrap as defense-in-depth
        # so a future regression surfaces here instead of recreating
        # NT-V3 #45's invisibility class.
        # Corrected metric (2026-06-21 incident fix). The daily loss is a TRUE
        # portfolio loss: today's realized pnl_usdt / initial_equity — NOT the
        # old Σ(pnl_usdt/stake) per-trade-fraction sum, which is path-dependent
        # on trade count + stake sizing and false-fired the −5% breaker on many
        # small / reconciliation closes after a restart (real loss was −0.05%,
        # the metric read −5.61%, and it re-fired every cooldown). Plus the
        # same >50%-NULL data-quality guard the consec-loss check already uses
        # (NULL pnl_usdt = recon / cache-projection rows that aren't real P&L).
        pnl_today_usdt = _daily_loss_rows_since_watermark()
        if not pnl_today_usdt and not _pg_dsn_configured():
            # Unit-test/developer fallback only. Production containers have a
            # DSN, so the watermarked SQL path above is authoritative there.
            try:
                pnl_today_usdt = {
                    sid: (total, nn, nt, 0)
                    for sid, (total, nn, nt) in q.get_realized_pnl_today_usdt().items()
                }
            except Exception:
                log.exception(
                    "[kill_switch] Daily-loss check pnl-read raised; daily-loss "
                    "branch SKIPPED this cycle. Consec-loss and drawdown still "
                    "run. Investigate the traceback for the underlying cause "
                    "(typically a PG-read failure)."
                )
                pnl_today_usdt = {}
        # initial_equity baseline — independent capital-state read so a failure
        # here isolates to the daily-loss branch (per-branch isolation, matching
        # the drawdown branch below).
        dl_cap: dict = {}
        if pnl_today_usdt:
            try:
                dl_cap = q.get_nui_capital_state()
            except Exception:
                log.exception(
                    "[kill_switch] Daily-loss check capital-state read raised; "
                    "daily-loss branch SKIPPED this cycle (no equity baseline). "
                    "Consec-loss and drawdown still run."
                )
                dl_cap = {}
        for sid, (total_usdt, n_non_null, n_total, max_trade_id) in pnl_today_usdt.items():
            # Data-quality guard: skip a strategy whose today's closes are mostly
            # NULL pnl_usdt (recon artifacts) — too sparse to trust, exactly as
            # the consec-loss check does. Fail-safe = do NOT trip on bad data.
            if n_total > 0 and n_non_null * 2 < n_total:
                log.warning(
                    "[kill_switch] %s: daily-loss check SKIPPED this cycle — "
                    "%s of %s closed rows today have NULL pnl_usdt (likely "
                    "reconciliation closes that don't represent real P&L). The "
                    "kill-switch cannot evaluate daily loss for this strategy "
                    "until the close path writes PnL.",
                    sid, n_total - n_non_null, n_total,
                )
                continue
            if n_non_null == 0:
                continue  # nothing real closed today
            initial = (dl_cap.get(sid) or {}).get("initial_equity")
            if not initial or float(initial) <= 0:
                # No trustworthy equity baseline (post-reconcile / unseeded) →
                # skip rather than divide by a bad denominator. Drawdown's
                # peak-unseeded skip uses the same fail-safe posture.
                log.warning(
                    "[kill_switch] %s: daily-loss check SKIPPED this cycle — no "
                    "initial_equity baseline to compute a portfolio loss %%.",
                    sid,
                )
                continue
            frac = float(total_usdt) / float(initial)
            if frac <= DAILY_LOSS_THRESHOLD:
                return ThresholdBreach(
                    f"daily_loss {frac:.2%} <= {DAILY_LOSS_THRESHOLD:.0%} "
                    f"since last pause watermark (strategy: {sid}, "
                    f"max_trade_id: {max_trade_id})",
                    strategy_id=sid,
                    kind="daily_loss",
                    watermark_key=DAILY_WATERMARK_KEY,
                    max_trade_id=max_trade_id,
                    auto_pause=True,
                )

        # ── 2. Consecutive losses ──────────────────────────────────────────────
        # V3 PG-native (closes NT-V3 #45). The previous V2 SQLite-era
        # pattern (`q.TRADES_DIR` + `q._open_trades_dbs`) raised
        # AttributeError every poll cycle because both helpers were
        # removed during the PG migration. The AttributeError was
        # silently swallowed by the outer `except Exception` at the
        # bottom of this function, AND because the failing call sat
        # ABOVE the drawdown branch (below), the drawdown check has
        # never run in V3 either. The single V3 helper restores both
        # trigger paths.
        try:
            breaches, dq_warnings = _consec_loss_breaches_since_watermark(CONSEC_LOSSES)
            if not breaches and not dq_warnings and not _pg_dsn_configured():
                old_breaches, dq_warnings = q.find_consec_loss_breaches(CONSEC_LOSSES)
                breaches = [(sid, pnls, 0) for sid, pnls in old_breaches]
        except Exception:
            # R1 audit RT-F2 — was `log.debug(...)`; the production
            # telegram-relay logger is at WARNING level so DEBUG would
            # be invisible (the exact swallow mode that hid the V2
            # bug). WARNING with traceback gives the operator a
            # breadcrumb when the safety check degrades.
            log.exception(
                "[kill_switch] consec-loss check raised; this branch "
                "is SKIPPED this cycle. Drawdown still runs. "
                "Investigate the traceback."
            )
            breaches, dq_warnings = [], []

        # R1 audit RT-F1 — surface data-quality issues so the operator
        # knows the kill-switch is partially blind to strategies whose
        # recent close history is mostly NULL pnl_usdt (typically
        # reconciliation closes or cache-projection rows that don't
        # represent real P&L). Without this, those strategies would be
        # silently un-checked.
        for sid, n_non_null, n_total in dq_warnings:
            log.warning(
                "[kill_switch] %s: consec-loss check SKIPPED this cycle "
                "— %s of the last %s closed rows have NULL pnl_usdt "
                "(likely reconciliation closes or cache-projection rows "
                "that don't represent real P&L). Investigate the close "
                "path for missing PnL writes; the kill-switch cannot "
                "evaluate consecutive losses for this strategy until "
                "the data quality improves.",
                sid, n_total - n_non_null, n_total,
            )

        for sid, recent_pnls, max_trade_id in breaches:
            # R2 audit RT-F1 follow-up — when the consec-loss check
            # evaluates fewer than CONSEC_LOSSES rows (because some
            # had NULL pnl_usdt and were filtered before BOOL_AND
            # could see them), the reason string must reflect what
            # was actually observed. Without this, the operator at
            # 3 AM would read "last 5 closed trades all negative"
            # but the evidence base was 3 negative + 2 NULL. The
            # full-evidence path keeps the simpler message.
            n_eval = len(recent_pnls)
            n_null = CONSEC_LOSSES - n_eval
            window = _format_loss_window(recent_pnls)
            if n_null <= 0:
                return ThresholdBreach(
                    f"consecutive_losses: last {CONSEC_LOSSES} closed "
                    f"trades all negative since last pause watermark "
                    f"(strategy: {sid}, max_trade_id: {max_trade_id}{window})",
                    strategy_id=sid,
                    kind="consecutive_losses",
                    watermark_key=CONSEC_WATERMARK_KEY,
                    max_trade_id=max_trade_id,
                    auto_pause=True,
                )
            return ThresholdBreach(
                f"consecutive_losses: {n_eval} of last {CONSEC_LOSSES} "
                f"closed trades had negative pnl_usdt; {n_null} had "
                f"NULL pnl_usdt and were skipped since last pause watermark "
                f"(strategy: {sid}, max_trade_id: {max_trade_id}{window})",
                strategy_id=sid,
                kind="consecutive_losses",
                watermark_key=CONSEC_WATERMARK_KEY,
                max_trade_id=max_trade_id,
                auto_pause=True,
            )

        # ── 3. Max drawdown ───────────────────────────────────────────────────
        # Peaks are authoritative in NUI DB (strategies.equity_peak column).
        # SDK registration and container restarts never clear the lifetime
        # high-water mark; report_equity() only raises it atomically.
        now = time.time()
        # R2 audit R2-F2 follow-up — per-branch try/except isolation. An
        # unexpected exception from `get_nui_capital_state` (or the
        # legacy-fallback `get_nui_equity_with_peak`) must NOT propagate
        # to the function-level outer except. Daily-loss + consec-loss
        # have already finished above; the drawdown branch is allowed to
        # be skipped independently when its data source fails. The
        # legacy-fallback AttributeError path is kept as an inner
        # try/except so the broader except can catch real PG-side
        # failures (ConnectionError, RuntimeError, psycopg-side errors)
        # without swallowing the legacy-API signal.
        #
        # R1 audit A7 + R2-B/F follow-up — like the daily-loss wrap
        # above, this is a layer-2 net. queries.py's
        # `get_nui_capital_state` (see queries.py:375) already wraps
        # the PG read in an inner try/except and returns ``{}`` on
        # failure; this wrap (layer 2) only fires if queries.py
        # regresses to re-raise OR if `q.get_nui_capital_state` itself
        # fails attribute lookup because the helper was
        # renamed/removed. Production trigger frequency today is ~zero;
        # the wrap is defense-in-depth against future regressions that
        # would otherwise recreate NT-V3 #45's invisibility class for
        # the drawdown branch.
        try:
            try:
                cap = q.get_nui_capital_state()
            except AttributeError:
                # Older queries.py without get_nui_capital_state — fall back to
                # the 2-tuple variant. The grace/drift checks are unavailable.
                cap = {
                    sid: {"equity": eq, "peak": pk,
                          "initial_equity": None, "peak_seeded_at": None}
                    for sid, (eq, pk) in q.get_nui_equity_with_peak().items()
                }
        except Exception:
            log.exception(
                "[kill_switch] Drawdown check capital-state read raised; "
                "drawdown branch SKIPPED this cycle. Daily-loss and "
                "consec-loss results from earlier in this cycle are "
                "unaffected. Investigate the traceback for the underlying "
                "cause (typically a PG-read failure)."
            )
            cap = {}

        try:
            restart_states = q.get_restart_drawdown_states()
        except Exception:
            log.exception(
                "[kill_switch] Restart-baseline state read raised; restart-basis "
                "telemetry is unavailable this cycle. Lifetime drawdown remains active."
            )
            restart_states = {}

        for sid, state in cap.items():
            current_equity = state["equity"]
            peak           = state["peak"]
            initial        = state["initial_equity"]
            seeded_at      = state["peak_seeded_at"]
            evidence = build_drawdown_evidence(sid, state, restart_states.get(sid))
            restart_evidence = evidence["container_restart"]
            _warn_unavailable_restart_baseline(sid, restart_evidence)

            if current_equity <= 0:
                continue

            # Case A: peak not seeded yet (first boot). Kill switch cannot
            # compute drawdown without a basis — skip until report_equity seeds it.
            if peak is None or peak <= 0:
                log.debug(f"[kill_switch] {sid}: peak unseeded, skipping DD check")
                continue

            # Case A2: legacy row — peak is populated but peak_seeded_at is NULL
            # AND initial_equity is NULL. This means the row was written by the
            # old SDK (pre capital-truth-source cutover, 2026-04-12) which did
            # not stamp peak_seeded_at and did not persist config initial_equity.
            # We cannot trust such a peak: it may be stale from a prior capital
            # config that no longer applies (this is exactly the 2026-04-11
            # incident, where a 4000 peak survived a 4000→1500 config edit).
            # Skip with a one-time WARN so operator sees strategies needing
            # re-registration. Once the strategy restarts with new SDK the
            # CASE-reconcile in register() + atomic stamp in report_equity()
            # populate both fields and we resume normal checks.
            if seeded_at is None and initial is None:
                log.warning(
                    f"[kill_switch] {sid}: legacy row (peak={peak:.2f}, "
                    f"peak_seeded_at=NULL, initial_equity=NULL). Skipping DD "
                    f"check until strategy re-registers with new SDK."
                )
                continue

            # Case B: peak was seeded very recently on first boot. Grant the
            # original grace window; restarts never reset the seed timestamp.
            if seeded_at is not None and (now - float(seeded_at)) < SEED_GRACE_S:
                log.debug(
                    f"[kill_switch] {sid}: seed grace "
                    f"({int(now - float(seeded_at))}s < {SEED_GRACE_S}s), skipping DD check"
                )
                continue

            dd = (current_equity - peak) / peak   # negative when below peak
            if dd < MAX_DRAWDOWN_THRESHOLD:
                restart_state = restart_evidence["state"]
                restart_event = restart_evidence.get("event_id") or "none"
                return ThresholdBreach(
                    f"lifetime_high_water_drawdown {dd:.2%} < {MAX_DRAWDOWN_THRESHOLD:.0%} "
                    f"(strategy: {sid}, peak: {peak:.2f}, current: {current_equity:.2f}, "
                    f"restart_event: {restart_event}, restart_state: {restart_state})",
                    strategy_id=sid,
                    kind="max_drawdown",
                    auto_pause=False,
                )

    except Exception:
        # R1 audit RT-F2 — THIS is the swallow that hid the V2
        # `TRADES_DIR` AttributeError for months in production. Was
        # `log.debug(...)` with prod logger at WARNING level → invisible.
        # WARNING with traceback is loud enough that the next regression
        # in any branch (daily-loss, consec-loss, or drawdown) surfaces
        # to the operator instead of silently disabling the kill-switch.
        log.exception(
            "[kill_switch] _check_thresholds raised. The kill-switch "
            "skipped this cycle's evaluation. Inspect the traceback for "
            "the underlying cause (typically a PG-read failure or a "
            "queries.py API drift). The kill-switch will retry next "
            "poll cycle."
        )

        return None


def _format_loss_window(recent_pnls) -> str:
    """Compact fingerprint for repeated-trigger suppression."""
    vals: list[str] = []
    for pnl in recent_pnls or []:
        try:
            vals.append(f"{float(pnl):.4f}")
        except Exception:
            vals.append(str(pnl))
    return f"; pnl_window=[{','.join(vals)}]" if vals else ""
