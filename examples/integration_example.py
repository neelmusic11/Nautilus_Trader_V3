"""
integration_example.py — how to plug a NautilusTrader strategy into NT-V3
==========================================================================

This file is a copy-paste-adapt template. Every line marked "# ADAPT" is
something you change for your strategy. Everything else is infrastructure
that should stay identical across strategies so the NT-V3 dashboard can
surface every strategy uniformly.

The template demonstrates *every* NautilusUI SDK call:

    register          — one-time identity declaration at strategy boot
    heartbeat         — liveness signal (call every poll cycle)
    set_config        — declare strategy params so the dashboard can display them
    set_metadata      — publish runtime state (regime, positions, risk)
    report_equity     — equity curve + PnL rollup
    report_open_trade — when you enter a position
    report_closed_trade — when you exit a position
    report_account_state — account balance + margin rollup (futures strategies)
    check_commands    — dashboard → strategy commands (pause, force_exit, etc.)
    handle_command    — the SDK auto-handles built-in commands; override for custom
    log               — structured log forwarding
    write_audit       — command audit trail
    report_data_seen  — data-layer freshness probe

------------------------------------------------------------------------------
Integration checklist
------------------------------------------------------------------------------
1. [ ] Copy this file next to your strategy module.
2. [ ] Edit every "# ADAPT" line.
3. [ ] Replace the `on_bar` / `on_start` / `on_stop` stubs with your real logic.
4. [ ] Wire the NT actor for kill-switch / uPnL streaming (see bottom).
5. [ ] Run a dry-run (paper trading mode) and verify:
       - Strategy appears in dashboard sidebar within 30s
       - Heartbeat ticks green
       - Equity line renders
       - Dashboard "Pause" button actually pauses entries
------------------------------------------------------------------------------
"""
# A3.T3: import-tolerance-allowlist:example-graceful-degrade

from __future__ import annotations

# ── Standard imports ─────────────────────────────────────────────────────────
import os
import sys
import time
import logging
from pathlib import Path
from typing import Any

# ── Ensure NT-V3 SDK is importable ───────────────────────────────────────────
# Add the NT-V3 repo root to sys.path so `from nui.sdk.client import ...` works.
# If you installed NT-V3 via `pip install -e .` you can remove this block.
_NT_V3_ROOT = Path(__file__).resolve().parent.parent  # adjust if your strategy lives elsewhere
if str(_NT_V3_ROOT) not in sys.path:
    sys.path.insert(0, str(_NT_V3_ROOT))

from nui.sdk.client import NautilusUIClient  # noqa: E402
# The actor is optional — only needed if your strategy publishes uPnL ticks
# or needs event-driven ingress from the NT MessageBus.
try:
    # NS canonical bridge — `Nautilus_Strategies` must be on sys.path
    # (e.g. PYTHONPATH=/home/neelesh/Nautilus_Strategies) for this import
    # to resolve. Reference: docs/STRATEGY_DEPLOYMENT.md.
    from strategies.shared.nui_bridge_actor import NUIBridgeActor, NUIBridgeConfig
    _ACTOR_AVAILABLE = True
except ImportError as _e:
    _ACTOR_AVAILABLE = False
    print(f"[NT-V3] NUIBridgeActor not available ({_e}); running without live uPnL stream")


# ─────────────────────────────────────────────────────────────────────────────
# 1. Configure the SDK client at strategy module load
# ─────────────────────────────────────────────────────────────────────────────
# Done ONCE per strategy process. Use module-level globals so import-time is
# cheap — don't create heavyweight state in the constructor.

# ADAPT: unique identifier matching your strategy. Conventions:
#   lowercase + underscores, no whitespace, stable across restarts.
STRATEGY_ID   = "my_strategy_v1"
# ADAPT: human-readable name shown in the dashboard header.
DISPLAY_NAME  = "My Strategy v1"
# ADAPT: semantic version. Bump on any param / logic change so the audit
# trail can tell runs apart.
VERSION       = "1.0.0"
# ADAPT: "live" | "dry" | "paper". The dashboard displays this chip next to
# the strategy name. Set to "live" only when you're actually placing real
# orders on a real venue.
MODE          = "live" if os.environ.get("MY_STRATEGY_LIVE_MODE") == "1" else "dry"

# Path to the shared SQLite DB the manager uses for notifications + command
# queue. If you're running everything via docker compose, the default path
# below is correct (bind-mounted into strategy containers). For local dev,
# override via the NAUTILUS_UI_DB env var.
_DB_PATH = os.environ.get(
    "NAUTILUS_UI_DB",
    "/data/nautilus_ui.sqlite",   # docker volume mount
)

# Poll interval for the strategy's main loop. The SDK's heartbeat/check_commands
# cadence ties to this — set it to your actual cycle time.
POLL_INTERVAL_S = 300     # ADAPT: e.g. 300s for 5-min bars, 1800s for 30-min

# Initialize the SDK client as a module-level singleton. `register()` is
# idempotent and safe to call once at startup; subsequent calls update the
# last-seen timestamp.
_UI = NautilusUIClient(
    strategy_id    = STRATEGY_ID,
    display_name   = DISPLAY_NAME,
    version        = VERSION,
    mode           = MODE,
    db_path        = _DB_PATH,
    poll_interval_s = POLL_INTERVAL_S,
)

try:
    _UI.register()
except Exception as exc:
    # Failing to register is fatal: the dashboard won't see us. Log + die.
    logging.getLogger(__name__).error("[NT-V3] SDK register() failed: %s", exc)
    raise


# ─────────────────────────────────────────────────────────────────────────────
# 2. Publish strategy config on startup
# ─────────────────────────────────────────────────────────────────────────────
# This populates the dashboard's "Config" tab. Values shown here are immutable
# for the life of the process — strategy restarts are required to change them.

def publish_config():
    """Call from on_start() — publishes static config to the dashboard."""
    _UI.set_config({
        # ADAPT: whatever params are meaningful for your strategy
        "strategy":        "MyMomentumBreakout",
        "venue":           "BINANCE",
        "account_type":    "futures",          # spot | margin | futures
        "timeframe":       "6h",
        "universe":        "top100",
        "max_long":        10,
        "max_short":       5,
        "stake_fraction":  0.1,                # 10% of equity per trade
        "halt_threshold":  -0.15,              # -15% drawdown halts the strategy
    })


# ─────────────────────────────────────────────────────────────────────────────
# 3. The main poll loop — call these every cycle
# ─────────────────────────────────────────────────────────────────────────────

def on_cycle(equity: float, open_pnl: float, open_positions: int,
             regime_state: str, atr_rank: float):
    """
    Call this once per bar / cycle from your NT strategy's on_bar handler.

    ADAPT: the arguments should come from your strategy's own state. This
    helper bundles all the per-cycle SDK calls in a single place so you can
    copy it verbatim.
    """

    # ── 3a. Heartbeat — SAFETY-CRITICAL — without this the dashboard marks
    # the strategy as OFFLINE after 2.5 * poll_interval_s. Call first thing.
    try:
        _UI.heartbeat("online")
    except Exception as exc:
        logging.getLogger(__name__).warning("heartbeat failed: %s", exc)
        # Heartbeat failure is NOT fatal — strategy continues, dashboard
        # just shows a stale indicator. Re-try next cycle.

    # ── 3b. Report live runtime state — surfaces on the dashboard's strategy
    # detail page. These are the most useful "at-a-glance" fields.
    _UI.set_metadata("regime_state", regime_state)
    _UI.set_metadata("atr_rank",     f"{atr_rank:.2f}")
    _UI.set_metadata("poll_ts",      str(int(time.time())))

    # ── 3c. Report equity — drives the equity chart + daily PnL card.
    _UI.report_equity(
        equity         = equity,
        open_pnl       = open_pnl,
        open_positions = open_positions,
    )

    # ── 3d. Pick up commands queued by the dashboard (pause / resume / stop / etc.)
    # Returns a list of {"command_id": int, "command": str, "payload": dict}.
    cmds = _UI.check_commands()
    for cmd in cmds:
        # The SDK auto-handles built-in commands (pause/resume/stop/reset_halt/
        # set_risk_state/start). `handle_command` returns True if it handled
        # the command itself, False if you need to.
        if _UI.handle_command(cmd):
            continue

        # Custom commands — handle here. See docs/SDK_INTEGRATION.md for the
        # full vocabulary.
        ctype = cmd.get("command")
        payload = cmd.get("payload", {})

        if ctype == "force_exit":
            # ADAPT: wire this to your actual position-close code path.
            trade_id = payload.get("tradeid", "all")
            _UI.log("WARN", f"force_exit received for trade={trade_id}")
            _your_force_exit_handler(trade_id)

        elif ctype == "reload_config":
            _your_reload_config_handler()

        elif ctype == "modify_stop":
            # Manager passes {"trade_id": int, "new_sl": float}
            _your_modify_stop_handler(
                trade_id = payload["trade_id"],
                new_sl   = payload["new_sl"],
            )

        elif ctype == "reduce_position":
            _your_reduce_position_handler(
                trade_id = payload["trade_id"],
                pct      = payload["pct"],
            )

        else:
            _UI.log("WARN", f"Unhandled command: {ctype} payload={payload}")


# ── Stub handlers — REPLACE with your real implementations ──────────────────
#
# IMPORTANT: for force_exit and reduce_position, the recommended pattern is to
# pass ``actor=self`` to ``_UI.register()`` in your Strategy.on_start, which
# auto-wires the SDK default handlers. They use ``NautilusUIClient.close_position``
# and ``close_all_positions`` internally — direction is routed via PG
# ``live_trades.pos_dir`` (the truth source — NT cache mis-models spot positions
# as SHORT). If you want pre-/post-logic, register a callback that delegates:
#
#   def _on_force_exit(self, payload):
#       log.info("operator force_exit: %s", payload)
#       _UI.close_position(payload["tradeid"], order_type=payload.get("ordertype","market"))
#
# Never query NT cache for direction yourself — that's how spot positions get
# closed in the wrong direction (Apr 27 2026 ns4dca incident).
def _your_force_exit_handler(trade_id: Any): raise NotImplementedError
def _your_reload_config_handler():           raise NotImplementedError
def _your_modify_stop_handler(trade_id: int, new_sl: float):   raise NotImplementedError
def _your_reduce_position_handler(trade_id: int, pct: float):  raise NotImplementedError


# ─────────────────────────────────────────────────────────────────────────────
# 4. On entry — report the new position
# ─────────────────────────────────────────────────────────────────────────────
def report_new_position(symbol: str, direction: str, entry_price: float,
                        entry_time_s: int, entry_tag: str,
                        stake_usd: float, qty: float,
                        nt_position_id: str):
    """
    Call immediately after you place the entry order + get a fill confirmation.

    `nt_position_id` is the canonical NT PositionId — NT-V3's reconciler uses
    this to correlate PG rows with live NT cache entries. Always pass it.
    """
    _UI.report_open_trade(
        symbol         = symbol,
        direction      = direction,              # "long" | "short"
        entry_price    = entry_price,
        entry_time     = entry_time_s,
        entry_tag      = entry_tag,              # ADAPT: your tag scheme
        stake_amount   = stake_usd,
        amount         = qty,
        nt_position_id = nt_position_id,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 5. On exit — report the closed trade
# ─────────────────────────────────────────────────────────────────────────────
def report_position_closed(symbol: str, direction: str, entry_price: float,
                           exit_price: float, entry_time_s: int, exit_time_s: int,
                           pnl_usd: float, pnl_pct: float, hold_bars: int,
                           reason: str, fee_usd: float, nt_position_id: str):
    """
    Call after the exit order is fully filled. `reason` is a short tag the
    dashboard uses to classify exits: "stop", "target", "regime_flip",
    "force_exit", "circuit_breaker", etc.
    """
    _UI.report_closed_trade(
        symbol         = symbol,
        direction      = direction,
        entry_price    = entry_price,
        exit_price     = exit_price,
        entry_time     = entry_time_s,
        exit_time      = exit_time_s,
        pnl_abs        = pnl_usd,
        pnl_pct        = pnl_pct,
        hold_bars      = hold_bars,
        reason         = reason,
        fee_abs        = fee_usd,
        nt_position_id = nt_position_id,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 6. For futures strategies — report margin/balance state periodically
# ─────────────────────────────────────────────────────────────────────────────
def report_account_snapshot(wallet_balance: float, used_margin: float,
                            free_margin: float, unrealised_pnl: float):
    """
    Call from on_cycle() ALONGSIDE report_equity. Drives the Account /
    Risk dashboard cards.
    """
    _UI.report_account_state(
        total_balance    = wallet_balance,
        used_margin      = used_margin,
        free_balance     = free_margin,
        unrealised_pnl   = unrealised_pnl,
        margin_ratio     = used_margin / wallet_balance if wallet_balance > 0 else 0.0,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 7. Custom notifications — fire off any event the dashboard should show
# ─────────────────────────────────────────────────────────────────────────────
def notify_regime_change(from_state: str, to_state: str, reason: str):
    """Fire from your regime-detection code path when state transitions."""
    _UI.queue_notification("regime_change", {
        "from":   from_state,
        "to":     to_state,
        "reason": reason,
    })


def notify_kill_switch_trigger(reason: str, drawdown_pct: float):
    """Fire when your strategy's own circuit breaker fires (dashboard shows red banner)."""
    _UI.queue_notification("kill_switch_triggered", {
        "strategy":    STRATEGY_ID,
        "reason":      reason,
        "drawdown":    drawdown_pct,
    })


# ─────────────────────────────────────────────────────────────────────────────
# 8. Optional — wire the NUIBridgeActor for event-driven dashboard updates
# ─────────────────────────────────────────────────────────────────────────────
# The SDK client (above) is SQLite-polling-based. Fine for < 10 strategies.
# For higher-frequency updates (uPnL every second, order events in real-time)
# add the NUIBridgeActor to your NT TradingNode so it publishes events to PG
# NOTIFY and reaches the dashboard via SSE with sub-second latency.

def build_nautilus_config():
    """Example TradingNodeConfig fragment that registers the NUI bridge actor."""
    if not _ACTOR_AVAILABLE:
        return {}
    from nautilus_trader.config import ImportableActorConfig

    return {
        "actors": [
            ImportableActorConfig(
                actor_path  = "strategies.shared.nui_bridge_actor:NUIBridgeActor",
                config_path = "strategies.shared.nui_bridge_actor:NUIBridgeConfig",
                config = {
                    "strategy_id":              STRATEGY_ID,
                    "component_id":             "NUI-BRIDGE",
                    "upnl_stream_enabled":      True,
                    "upnl_stream_interval_ms":  5000,
                    "stats_calc_interval_min":  15,
                    "recon_enabled":            True,
                    "recon_interval_secs":      60,
                    "heartbeat_timeout_secs":   90,
                    "heartbeat_startup_grace_secs": 300,  # P3-7: suppress false alerts at boot
                    "account_type":             "futures",
                },
            ),
        ],
    }


# ─────────────────────────────────────────────────────────────────────────────
# 9. Graceful shutdown
# ─────────────────────────────────────────────────────────────────────────────
def on_stop():
    """Call from your strategy's on_stop / __del__ / shutdown handler."""
    try:
        _UI.heartbeat("shutting_down")
    except Exception:
        pass
    # Audit trail entry — useful for post-mortem of clean shutdowns vs crashes.
    _UI.write_audit(
        source = "strategy",
        action = "strategy_stopped",
        detail = "clean shutdown",
    )


# ─────────────────────────────────────────────────────────────────────────────
# 10. Minimal self-test — run this file directly to verify wiring
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import json

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-5s %(message)s")
    log = logging.getLogger("integration_example")

    log.info("Registered as %s (%s) mode=%s", STRATEGY_ID, DISPLAY_NAME, MODE)
    publish_config()

    # Simulate 5 cycles with fake data; the dashboard should show the strategy
    # come online + an equity line + a regime state chip.
    log.info("Starting 5-cycle self-test (2s apart)…")
    for i in range(5):
        on_cycle(
            equity         = 100_000.0 + i * 250.0,
            open_pnl       = i * 25.0,
            open_positions = i,
            regime_state   = "A",
            atr_rank       = 0.28,
        )
        log.info("cycle %d: ok", i + 1)
        time.sleep(2)

    # Simulate a position open + close lifecycle
    log.info("Opening a test position…")
    report_new_position(
        symbol         = "BTC-USDT-PERP.BINANCE",
        direction      = "long",
        entry_price    = 68_120.0,
        entry_time_s   = int(time.time()),
        entry_tag      = "momentum",
        stake_usd      = 10_000.0,
        qty            = 0.147,
        nt_position_id = "P-TEST-0001",
    )
    time.sleep(3)
    log.info("Closing test position…")
    report_position_closed(
        symbol         = "BTC-USDT-PERP.BINANCE",
        direction      = "long",
        entry_price    = 68_120.0,
        exit_price     = 68_500.0,
        entry_time_s   = int(time.time()) - 3,
        exit_time_s    = int(time.time()),
        pnl_usd        = 55.86,
        pnl_pct        = 0.558,
        hold_bars      = 1,
        reason         = "target",
        fee_usd        = 2.50,
        nt_position_id = "P-TEST-0001",
    )

    on_stop()
    log.info("Self-test complete. Check the dashboard at http://localhost:8095")
