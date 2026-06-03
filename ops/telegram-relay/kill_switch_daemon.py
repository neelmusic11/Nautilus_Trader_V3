"""
kill_switch_daemon.py — Threshold-based automatic kill switch daemon (Sprint 4, F48).

Runs as a separate asyncio task, independent of the strategy process.
Polls every POLL_INTERVAL_S (default 60s).

Triggers when ANY of:
  - daily_loss_pct  < -5%     (today's realized PnL / initial equity)
  - max_drawdown    < -15%    (peak-to-current equity drop, any strategy)
  - consecutive_losses >= 5  (closed trades per strategy)

On trigger:
  1. Writes PAUSE_ENTRIES + FORCE_EXIT ALL commands to NautilusUI DB for all strategies
  2. Fires KILL_SWITCH_TRIGGERED event through relay (→ Telegram)
  3. Activates 1h cooldown (operator must /resume with Yes/No confirm to unblock)

Cooldown:
  - After trigger, the kill switch daemon does NOT re-fire for COOLDOWN_SECONDS (3600s)
  - During cooldown, the RESUME command clears the paused flag in each strategy
  - The relay's /resume command checks cooldown_until before allowing resume
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

log = logging.getLogger(__name__)

# No in-memory equity state — peaks are authoritative in NUI DB (strategies.equity_peak).
# SDK updates peak atomically on each report_equity(). When a strategy's
# config-declared initial_equity changes, SDK.register() resets equity_peak to
# NULL and clears peak_seeded_at; the next report_equity() re-seeds both.
# The daemon grants a SEED_GRACE_S window after reseed before re-applying the
# drawdown check, so a freshly-seeded peak can settle without false fires.

POLL_INTERVAL_S  = int(os.environ.get("KILL_SWITCH_POLL_S", "60"))
COOLDOWN_SECONDS = int(os.environ.get("KILL_SWITCH_COOLDOWN_S", "3600"))

# Thresholds (configurable via env)
DAILY_LOSS_THRESHOLD   = float(os.environ.get("KILL_DAILY_LOSS",   "-0.05"))   # -5%
MAX_DRAWDOWN_THRESHOLD = float(os.environ.get("KILL_MAX_DRAWDOWN", "-0.15"))   # -15%
CONSEC_LOSSES          = int(os.environ.get("KILL_CONSEC_LOSSES",  "5"))
# Grace window (seconds) after equity_peak is first seeded by report_equity().
# During this window the drawdown check is skipped for that strategy so the
# baseline can settle after a config reconcile or first-boot seed.
SEED_GRACE_S           = int(os.environ.get("KILL_SEED_GRACE_S",   "600"))  # 10 min
# When stored initial_equity is known, skip the drawdown check entirely if the
# current equity is within INITIAL_SANITY_PCT of it. Prevents false fires when
# a new config lands but report_equity hasn't seeded the peak yet (short race).
INITIAL_SANITY_PCT     = float(os.environ.get("KILL_INITIAL_SANITY_PCT", "0.10"))  # 10%


class KillSwitchState:
    """Shared state object — referenced by relay for /resume command handling."""

    def __init__(self) -> None:
        self.cooldown_until: float = 0.0    # Unix ts when cooldown ends
        self.last_trigger:   str   = ""     # reason string
        self.triggered_count: int  = 0

    @property
    def in_cooldown(self) -> bool:
        return time.time() < self.cooldown_until

    def trigger(self, reason: str) -> None:
        self.cooldown_until   = time.time() + COOLDOWN_SECONDS
        self.last_trigger     = reason
        self.triggered_count += 1
        log.warning(f"[kill_switch] TRIGGERED: {reason}. Cooldown until {self.cooldown_until:.0f}")

    def clear_cooldown(self) -> None:
        self.cooldown_until = 0.0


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
            trigger_reason = await loop.run_in_executor(None, _check_thresholds)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug(f"[kill_switch] Check error: {exc}")
            continue

        if not trigger_reason:
            continue

        # ── Trigger ───────────────────────────────────────────────────────────
        state.trigger(trigger_reason)
        log.warning("[kill_switch] ACTION: issuing PAUSE_ENTRIES + FORCE_EXIT ALL")

        try:
            import commands_writer as cw
            pause_count = cw.write_command_all_strategies("PAUSE_ENTRIES")
            # FORCE_EXIT canonical payload: {"tradeid": "all"} per
            # strategies/shared/nui_pg_wiring.py:_build_force_exit_callback
            # and nt_data.js:1106 (dashboard's manual Force-Exit button).
            # Sending `{"symbol": "all"}` was historically tolerated by some
            # custom callbacks (NS4DCA, AT-V11, S1-VD-*, S7) but produced
            # `"missing tradeid"` refusals on every strategy that uses the
            # default callback (S2, S3, S4, S5, S8) — see the 2026-06-03
            # incident report. The canonical form is now the only form.
            force_exit_count = cw.write_command_all_strategies(
                "FORCE_EXIT", {"tradeid": "all"},
            )
            log.warning(
                "[kill_switch] Fan-out complete. PAUSE_ENTRIES enqueued for "
                "%s strategies; FORCE_EXIT (close-all) enqueued for %s "
                "strategies. Each strategy's runtime poller will pick the "
                "commands up within one poll interval (default 1800s).",
                pause_count, force_exit_count,
            )
        except Exception:
            # `log.exception` auto-attaches the full traceback so an
            # operator (or post-incident reviewer) sees the stack
            # context for the underlying failure, not just `str(exc)`.
            # Was `log.error("…: %s", exc)` before R2 audit CRITICAL #1.
            log.exception(
                "[kill_switch] Fan-out FAILED to write one or more "
                "commands to the strategy command queue. Some strategies "
                "may not pause or exit. See traceback below for the "
                "underlying error."
            )

        # Fire KILL_SWITCH_TRIGGERED event through relay → Telegram
        await relay.on_event("KILL_SWITCH_TRIGGERED", {
            "strategy_id": "system",
            "reason":      trigger_reason,
            "cooldown_s":  COOLDOWN_SECONDS,
        })


def _check_thresholds() -> str | None:
    """
    Blocking check of kill-switch thresholds.
    Returns a reason string if any threshold is breached, else None.
    """
    try:
        import queries as q

        # ── 1. Daily loss ─────────────────────────────────────────────────────
        pnl_today = q.get_pnl_today()
        for sid, pnl in pnl_today.items():
            if pnl < DAILY_LOSS_THRESHOLD:
                return f"daily_loss {pnl:.2%} < {DAILY_LOSS_THRESHOLD:.0%} (strategy: {sid})"

        # ── 2. Consecutive losses ──────────────────────────────────────────────
        trades_dir = q.TRADES_DIR
        dbs = q._open_trades_dbs(trades_dir)
        try:
            for sid, conn in dbs.items():
                try:
                    rows = conn.execute(
                        "SELECT pnl_pct FROM live_trades WHERE status='closed' "
                        "ORDER BY exit_time_ns DESC LIMIT ?",
                        (CONSEC_LOSSES,)
                    ).fetchall()
                    if len(rows) >= CONSEC_LOSSES:
                        if all((r[0] or 0.0) < 0.0 for r in rows):
                            return (f"consecutive_losses >= {CONSEC_LOSSES} "
                                    f"(strategy: {sid})")
                except Exception:
                    pass
        finally:
            for conn in dbs.values():
                conn.close()

        # ── 3. Max drawdown ───────────────────────────────────────────────────
        # Peaks are authoritative in NUI DB (strategies.equity_peak column).
        # SDK.register() resets peak to NULL when the config-declared
        # initial_equity changes; SDK.report_equity() reseeds it atomically
        # and stamps peak_seeded_at so we can grant a grace window.
        # Capital-state query returns initial_equity as an additional truth
        # source — a large gap between initial_equity and peak suggests drift
        # that the daemon should not punish with a false fire.
        now = time.time()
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

        for sid, state in cap.items():
            current_equity = state["equity"]
            peak           = state["peak"]
            initial        = state["initial_equity"]
            seeded_at      = state["peak_seeded_at"]

            if current_equity <= 0:
                continue

            # Case A: peak not seeded yet. This is the post-reconcile /
            # first-boot state. Kill switch cannot compute drawdown without
            # a baseline — skip until report_equity seeds the peak.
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

            # Case B: peak was seeded very recently. Grant the grace window so
            # the first-post-reset snapshots don't trip on transient MtM noise.
            if seeded_at is not None and (now - float(seeded_at)) < SEED_GRACE_S:
                log.debug(
                    f"[kill_switch] {sid}: seed grace "
                    f"({int(now - float(seeded_at))}s < {SEED_GRACE_S}s), skipping DD check"
                )
                continue

            # Case C: config-declared initial_equity is known AND current
            # equity is within INITIAL_SANITY_PCT of it → this is a freshly
            # reconciled strategy that hasn't drifted yet. Skip DD check even
            # if the stored peak somehow survived (belt + suspenders).
            if initial is not None and initial > 0:
                try:
                    drift_vs_initial = (current_equity - float(initial)) / float(initial)
                    if abs(drift_vs_initial) <= INITIAL_SANITY_PCT:
                        log.debug(
                            f"[kill_switch] {sid}: current {current_equity:.2f} "
                            f"within {INITIAL_SANITY_PCT:.0%} of config initial "
                            f"{float(initial):.2f}, skipping DD check"
                        )
                        continue
                except Exception:
                    pass

                # Case D: peak >> initial_equity by more than a credible amount.
                # This implies the stored peak is stale (pre-reconcile) and
                # the reconciliation path did not run (e.g. strategy did not
                # pass initial_equity to NautilusUIClient). Log loudly and
                # skip rather than fire — operator must investigate.
                peak_vs_initial = peak / float(initial)
                if peak_vs_initial > 2.0:
                    log.warning(
                        f"[kill_switch] {sid}: peak {peak:.2f} is {peak_vs_initial:.1f}x "
                        f"the config initial_equity {float(initial):.2f}. "
                        f"Likely stale peak — strategy should be re-registered with "
                        f"initial_equity to reconcile. Skipping DD check."
                    )
                    continue

            dd = (current_equity - peak) / peak   # negative when below peak
            if dd < MAX_DRAWDOWN_THRESHOLD:
                return (f"max_drawdown {dd:.2%} < {MAX_DRAWDOWN_THRESHOLD:.0%} "
                        f"(strategy: {sid}, peak: {peak:.2f}, current: {current_equity:.2f})")

    except Exception as exc:
        log.debug(f"[kill_switch] _check_thresholds error: {exc}")

    return None
