"""
daily_summary.py — Daily 09:00 UTC push summary task (Sprint 3, F31).

Fires once per day at approximately 09:00 UTC. The task sleeps until the
next 09:00 UTC boundary, sends the summary, then sleeps 24h.

Summary content:
  - All monitored containers: status, open positions, today's PnL, uptime, restarts
  - DB sizes and data freshness
  - Equity snapshots
"""
from __future__ import annotations

import asyncio
import datetime
import html
import logging
import os
import time

log = logging.getLogger(__name__)

_SUMMARY_HOUR_UTC = int(os.environ.get("DAILY_SUMMARY_HOUR_UTC", "9"))


def _seconds_until_next_summary() -> float:
    """Return seconds until the next 09:00 UTC."""
    now = datetime.datetime.utcnow()
    target = now.replace(hour=_SUMMARY_HOUR_UTC, minute=0, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return (target - now).total_seconds()


def _build_daily_summary(relay) -> str:
    """Build the daily summary HTML message — business-level with display names."""
    import html as _html

    import queries  # local import (same container)
    from formatter import mode_badge
    from kill_switch_daemon import (
        CONSEC_LOSSES,
        DAILY_LOSS_THRESHOLD,
        MAX_DRAWDOWN_THRESHOLD,
    )

    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    lines = [f"<b>Portfolio Summary — {today}</b>\n"]

    # ── Strategy status ──────────────────────────────────────────────────────
    try:
        strategies = queries.get_all_strategies()
    except Exception:
        strategies = []

    open_pos_all = []
    try:
        open_pos_all = queries.get_open_positions()
    except Exception:
        pass

    pnl_stmt = {}
    try:
        pnl_stmt = queries.get_pnl_statement(1)
    except Exception:
        pass

    pnl_today_frac = {}
    try:
        pnl_today_frac = queries.get_pnl_today()
    except Exception:
        pass

    upnl_open = {}
    try:
        upnl_open = queries.get_unrealized_pnl_open()
    except Exception:
        pass

    equity_map = {}
    try:
        equity_map = queries.get_nui_equity()
    except Exception:
        pass

    equity_with_peak = {}
    try:
        equity_with_peak = queries.get_nui_equity_with_peak()
    except Exception:
        pass

    total_pos = 0
    total_equity = 0.0

    # Build display-name lookup once for reuse in risk section
    _display: dict[str, str] = {s["id"]: s["display_name"] for s in strategies}

    if strategies:
        lines.append("<b>Strategies</b>")
        for s in strategies:
            sid     = s["id"]
            display = _html.escape(s["display_name"])
            mode    = s["mode"]

            badge = mode_badge(mode)
            n_pos = sum(1 for p in open_pos_all if p["strategy_id"] == sid)
            pnl_row = queries.get_strategy_pnl_statement_row(pnl_stmt, sid)
            pnl_unavailable = bool(
                pnl_row.get("strategy_accounting_ambiguous")
            )
            pnl   = float(pnl_row.get("realized_pnl", pnl_row.get("realized_pnl_usdt")) or 0.0)
            upnl  = float(pnl_row.get("open_unrealized_pnl", pnl_row.get("open_upnl_usdt")) or upnl_open.get(sid, 0.0))
            net   = float(pnl_row.get("known_net_pnl", pnl_row.get("known_net_pnl_usdt")) or (pnl + upnl))
            unknown_open = int(pnl_row.get("open_unpriced_count") or 0)
            unknown_closed = int(pnl_row.get("closed_unknown_count") or 0)
            eq    = equity_map.get(sid, 0.0)
            upnl_str = f"${upnl:+,.2f}"
            net_str = f"${net:+,.2f}"
            eq_str  = f"${eq:,.0f}" if eq > 0 else "—"
            gap = ""
            if unknown_open or unknown_closed:
                gap = f"  · Unknown: {unknown_open} open/{unknown_closed} closed"

            pnl_text = (
                "PnL: unavailable — multiple accounting pools"
                if pnl_unavailable else
                f"Realized: ${pnl:+,.2f}  · uPnL: {upnl_str}  "
                f"· Known net: {net_str}"
            )

            total_pos += n_pos
            total_equity += eq

            lines.append(
                f"  {badge} <b>{display}</b>\n"
                f"     Pos: {n_pos}  · {pnl_text}  · Eq: {eq_str}{gap}"
            )
    else:
        # Fallback to container names if no strategies registered
        try:
            containers = queries.list_monitored_containers()
        except Exception:
            containers = []
        if containers:
            lines.append("<b>Containers</b>")
            for c in containers:
                cname = _html.escape(c["name"])
                status = c["status"]
                icon = "[OK]" if status == "running" else "[WARN]"
                lines.append(f"  {icon} <code>{cname}</code>  {status}")
        else:
            lines.append("  No strategies or containers found.")

    # Portfolio totals
    total_pnl = sum(float(r.get("realized_pnl", r.get("realized_pnl_usdt")) or 0.0) for r in pnl_stmt.values())
    total_upnl = sum(float(r.get("open_unrealized_pnl", r.get("open_upnl_usdt")) or 0.0) for r in pnl_stmt.values())
    total_net = sum(float(r.get("known_net_pnl", r.get("known_net_pnl_usdt")) or 0.0) for r in pnl_stmt.values())
    total_unknown_open = sum(int(r.get("open_unpriced_count") or 0) for r in pnl_stmt.values())
    total_unknown_closed = sum(int(r.get("closed_unknown_count") or 0) for r in pnl_stmt.values())
    gap = ""
    if total_unknown_open or total_unknown_closed:
        gap = f"  · Unknown: {total_unknown_open} open/{total_unknown_closed} closed"
    lines.append(
        f"\n<b>Portfolio</b>: {total_pos} positions ·  "
        f"Realized: ${total_pnl:+,.2f}  · uPnL: ${total_upnl:+,.2f}  "
        f"· Known net: ${total_net:+,.2f}  · Equity: ${total_equity:,.0f}{gap}"
    )

    # ── Data freshness ────────────────────────────────────────────────────────
    lines.append("")
    try:
        fresh = queries.get_data_freshness()
        c_age = fresh.get("candles_age_h", 999)
        f_age = fresh.get("funding_age_h", 999)
        c_icon = "[OK]" if fresh.get("candles_ok") else "[WARN]"
        f_icon = "[OK]" if fresh.get("funding_ok")  else "[WARN]"
        lines.append("<b>Data</b>")
        lines.append(f"  {c_icon} OHLCV: {c_age:.1f}h ago  {f_icon} Funding: {f_age:.1f}h ago")
    except Exception as exc:
        lines.append(f"  [WARN] Data freshness check failed: {exc}")

    # ── Risk Guards (NTI-075) ─────────────────────────────────────────────────
    lines.append("")
    lines.append("<b>Risk Guards</b>")

    # Kill-switch cooldown status
    ks = getattr(relay, "_kill_switch_state", None)
    if ks is not None and ks.in_cooldown:
        remaining_m = max(0, int((ks.cooldown_until - time.time()) / 60))
        lines.append(
            f"  [OFF] Kill switch ACTIVE — {remaining_m}m remaining\n"
            f"     Trigger: {html.escape(ks.last_trigger)}\n"
            f"     Use /resume <name> or confirmed /resume_all after review"
        )
    else:
        triggered_note = f" (fired {ks.triggered_count}x)" if ks and ks.triggered_count else ""
        lines.append(f"  [OK] Kill switch: armed{triggered_note}")

    # Per-strategy drawdown + daily loss vs thresholds
    # Warn at 70% of threshold so operator can act before the guard fires
    _dd_warn  = MAX_DRAWDOWN_THRESHOLD * 0.70
    _pnl_warn = DAILY_LOSS_THRESHOLD   * 0.70
    for sid, (current_eq, peak) in equity_with_peak.items():
        display = _html.escape(_display.get(sid, sid))
        pnl     = float(pnl_today_frac.get(sid, 0.0) or 0.0)

        # Drawdown
        if peak and peak > 0 and current_eq > 0:
            dd = (current_eq - peak) / peak
            dd_str  = f"{dd:+.1%}"
            dd_icon = "[OFF]" if dd < MAX_DRAWDOWN_THRESHOLD else ("[WARN]" if dd < _dd_warn else "[OK]")
        else:
            dd_str  = "—"
            dd_icon = "[?]"

        # Daily loss
        pnl_icon = "[OFF]" if pnl < DAILY_LOSS_THRESHOLD else ("[WARN]" if pnl < _pnl_warn else "[OK]")

        lines.append(
            f"  <b>{display}</b>\n"
            f"     DD: {dd_icon} {dd_str} (limit {MAX_DRAWDOWN_THRESHOLD:.0%})"
            f"  · Daily: {pnl_icon} {pnl:+.1%} (limit {DAILY_LOSS_THRESHOLD:.0%})"
        )

    if not equity_with_peak:
        lines.append(f"  [?] No equity data (thresholds: DD {MAX_DRAWDOWN_THRESHOLD:.0%}, "
                     f"daily {DAILY_LOSS_THRESHOLD:.0%}, consec {CONSEC_LOSSES})")

    return "\n".join(lines)


async def run_daily_summary_task(relay) -> None:
    """
    Async coroutine — fires daily at 09:00 UTC, never returns unless cancelled.
    Calls relay.on_event("DAILY_SUMMARY", ...) to route through rate-limiter + sender.
    """
    while True:
        try:
            wait_s = _seconds_until_next_summary()
            log.info(f"[daily] Next summary in {wait_s/3600:.1f}h")
            await asyncio.sleep(wait_s)
        except asyncio.CancelledError:
            raise

        try:
            loop = asyncio.get_running_loop()
            msg  = await loop.run_in_executor(None, _build_daily_summary, relay)
            # Bypass the formatter/event system for daily summary — send directly
            import sender as _sender
            store = relay._store
            chat_id = store.load()
            if chat_id:
                await loop.run_in_executor(
                    relay._executor,
                    _sender.send_message, relay._token, chat_id, msg,
                )
                log.info("[daily] Daily summary sent")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning(f"[daily] Summary build/send error: {exc}")

        # Sleep ~24h (minus any drift from build time)
        await asyncio.sleep(86400 - 60)
