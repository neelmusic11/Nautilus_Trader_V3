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

# Thresholds (configurable via env). FRACTIONAL contract — -0.05 = -5%.
# Setting these as percent-points (e.g. "-5.0" meaning "-5%") would silently
# disarm the kill switch because the daily-PnL stream and these thresholds
# would no longer share units. The sanity check below catches that footgun.
DAILY_LOSS_THRESHOLD   = float(os.environ.get("KILL_DAILY_LOSS",   "-0.05"))   # -5%
MAX_DRAWDOWN_THRESHOLD = float(os.environ.get("KILL_MAX_DRAWDOWN", "-0.15"))   # -15%
CONSEC_LOSSES          = int(os.environ.get("KILL_CONSEC_LOSSES",  "5"))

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

        if not trigger_reason:
            state.clear_repeat_suppression()
            continue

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
            await _fire_kill_switch(relay, state, trigger_reason)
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
    relay, state: KillSwitchState, trigger_reason: str,
) -> None:
    """Execute the kill-switch trigger fan-out.

    Behaviour:
      1. Mark the state as triggered (starts the cooldown clock).
      2. Enqueue PAUSE_ENTRIES then FORCE_EXIT (close-all) for every
         strategy. Order matters: PAUSE_ENTRIES prevents new positions
         opening in the window between the trip and the close fan-out
         landing.
      3. Emit the KILL_SWITCH_TRIGGERED event so the relay routes a
         Telegram alert to the operator.

    Exposed as a standalone async function (instead of inline inside
    ``run_kill_switch_daemon``) so the breach→fan-out wiring can be
    exercised in tests without driving the polling loop. The function
    never raises: the fan-out write failure path is caught and logged
    with traceback so the surrounding daemon loop keeps running through
    the cooldown window.

    Closes NT-V3 #46 — the integration-test gap that left the
    breach→fan-out wiring untested.
    """
    # ── Trigger ──────────────────────────────────────────────────────────────
    state.trigger(trigger_reason)
    log.warning("[kill_switch] ACTION: issuing PAUSE_ENTRIES + FORCE_EXIT ALL")

    # R1 audit RT-F4 — `cw.write_command_all_strategies` opens N short-
    # lived `psycopg2.connect(connect_timeout=5)` per strategy (= 20
    # connect+INSERT+close round-trips for a 10-strategy fleet). Inline
    # in the asyncio loop it stalls every other relay task during the
    # fan-out window (Telegram bot poller, margin/stats/daily-summary,
    # auto-remediation). Offload to the default executor so the loop
    # keeps servicing those tasks. The fan-out itself is independent
    # of asyncio state, so this is safe.
    def _do_fan_out_sync() -> tuple[int, int]:
        import commands_writer as cw
        pause = cw.write_command_all_strategies("PAUSE_ENTRIES")
        # FORCE_EXIT canonical payload: {"tradeid": "all"} per
        # strategies/shared/nui_pg_wiring.py:_build_force_exit_callback
        # and nt_data.js:1106 (dashboard's manual Force-Exit button).
        # Sending `{"symbol": "all"}` was historically tolerated by some
        # custom callbacks (NS4DCA, AT-V11, S1-VD-*, S7) but produced
        # `"missing tradeid"` refusals on every strategy that uses the
        # default callback (S2, S3, S4, S5, S8) — see the 2026-06-03
        # incident report. The canonical form is now the only form.
        # Bug 2 fix (2026-06-21): route the autonomous close through the SAME
        # canonical force_exit lifecycle the dashboard uses (write_command
        # normalizes FORCE_EXIT→force_exit + stamps lifecycle_state/NOTIFY so the
        # strategy's Phase-15 bridge picks it up and actually closes — the old
        # path left the close un-executed). `ensure_reducible=True` moves a
        # paused/HALTED strategy to REDUCING first so the reduce-only close is
        # not denied (M-CL5). This is the trusted autonomous-safety call site —
        # the only place that may set the flag.
        force_exit = cw.write_command_all_strategies(
            "FORCE_EXIT", {"tradeid": "all"}, ensure_reducible=True,
        )
        return pause, force_exit

    try:
        loop = asyncio.get_running_loop()
        pause_count, force_exit_count = await loop.run_in_executor(
            None, _do_fan_out_sync,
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
        log.exception(
            "[kill_switch] Fan-out FAILED to write one or more "
            "commands to the strategy command queue. Some strategies "
            "may not pause or exit. See traceback below for the "
            "underlying error."
        )

    # R1 audit RT-F5 — Telegram notify path is independent of the
    # fan-out and the daemon must NOT crash on a notify-side failure
    # (Telegram API outage, relay's own internal raise from rate
    # limiter / formatter / mute_state, etc.). The safety mechanism
    # already fired; the operator's alert is best-effort.
    try:
        await relay.on_event("KILL_SWITCH_TRIGGERED", {
            "strategy_id": "system",
            "reason":      trigger_reason,
            "cooldown_s":  COOLDOWN_SECONDS,
        })
    except Exception:
        log.exception(
            "[kill_switch] Telegram notify FAILED after the kill-switch "
            "fired. The kill-switch state was set and PAUSE_ENTRIES + "
            "FORCE_EXIT have been enqueued for the fleet. The operator "
            "may not have received the Telegram alert; check PG "
            "`nui_commands` for the enqueued commands and container "
            "logs for the daemon's state."
        )


def _check_thresholds() -> str | None:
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
        try:
            pnl_today_usdt = q.get_realized_pnl_today_usdt()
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
        for sid, (total_usdt, n_non_null, n_total) in pnl_today_usdt.items():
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
            if frac < DAILY_LOSS_THRESHOLD:
                return f"daily_loss {frac:.2%} < {DAILY_LOSS_THRESHOLD:.0%} (strategy: {sid})"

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
            breaches, dq_warnings = q.find_consec_loss_breaches(CONSEC_LOSSES)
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

        for sid, recent_pnls in breaches:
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
                return (
                    f"consecutive_losses: last {CONSEC_LOSSES} closed "
                    f"trades all negative (strategy: {sid}{window})"
                )
            return (
                f"consecutive_losses: {n_eval} of last {CONSEC_LOSSES} "
                f"closed trades had negative pnl_usdt; {n_null} had "
                f"NULL pnl_usdt and were skipped (strategy: {sid}{window})"
            )

        # ── 3. Max drawdown ───────────────────────────────────────────────────
        # Peaks are authoritative in NUI DB (strategies.equity_peak column).
        # SDK.register() resets peak to NULL when the config-declared
        # initial_equity changes; SDK.report_equity() reseeds it atomically
        # and stamps peak_seeded_at so we can grant a grace window.
        # Capital-state query returns initial_equity as an additional truth
        # source — a large gap between initial_equity and peak suggests drift
        # that the daemon should not punish with a false fire.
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
