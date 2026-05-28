"""
minimal_strategy.py — the smallest possible NT-V3 strategy you can run
=======================================================================

What this is
------------
A runnable NautilusTrader `Strategy` subclass that:
  1. Subscribes to Binance 1-minute bars for BTC-USDT-PERP
  2. Computes a simple 20-period SMA
  3. Goes long when price crosses above SMA
  4. Exits when price crosses below SMA
  5. Reports everything to the NT-V3 dashboard via the SDK

Purpose of this file
--------------------
This is NOT production strategy code. The alpha is deliberately trivial
(and unprofitable) because the goal is to show the *integration* clearly.
Use it as:

  • A smoke test: `python examples/minimal_strategy.py` should register the
    strategy in the dashboard within 30s and stream mock equity updates
  • A template: copy it, replace the signal logic in `_compute_signal()`
    with your real alpha, and you have a working strategy
  • A reference: every NT-V3 SDK call is used at least once here

Run modes
---------
  A) Dashboard-only (default — no network required):
       python examples/minimal_strategy.py
     Stubs the NT engine; publishes fake equity + one fake trade per minute.
     Good for verifying the dashboard works end-to-end.

  B) Paper-trading mode (requires the bundled PG + manager running):
       NT_V3_STRATEGY_MODE=paper python examples/minimal_strategy.py
     Connects to Binance demo (testnet) via vendored NT core, places real
     orders with demo credentials, reports all events to the dashboard.

  C) Live mode:
       NT_V3_STRATEGY_MODE=live python examples/minimal_strategy.py
     Requires secrets/binance_demo_api_key.secret + _secret.secret to be
     populated. Places real orders on Binance. Use a small account first.

File structure
--------------
  § 1  Imports + configuration
  § 2  SDK client initialization
  § 3  Strategy class definition
  § 4  Signal logic (edit this for your alpha)
  § 5  Dashboard event publishing
  § 6  Engine wiring + entry point
"""
# A3.T3: import-tolerance-allowlist:example-graceful-degrade — NT-core dep optional in standalone-doc context

from __future__ import annotations

# ── § 1. IMPORTS ────────────────────────────────────────────────────────────
import os
import sys
import time
import logging
from pathlib import Path
from collections import deque
from decimal import Decimal
from typing import Deque, Optional

# Ensure repo root is on sys.path so the SDK + vendored NT core imports work.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from nui.sdk.client import NautilusUIClient  # noqa: E402
from nui.sdk.order_sizing import quantize_qty_to_step  # noqa: E402

log = logging.getLogger("minimal_strategy")

MODE = os.environ.get("NT_V3_STRATEGY_MODE", "dashboard-only")
assert MODE in ("dashboard-only", "paper", "live"), f"invalid NT_V3_STRATEGY_MODE={MODE}"


# ── § 2. SDK CLIENT ─────────────────────────────────────────────────────────
# One client per strategy process. Construction is cheap; register() writes
# a row to the manager's SQLite strategies table.
_UI = NautilusUIClient(
    strategy_id     = "minimal_sma_v1",
    display_name    = "Minimal SMA v1",
    version         = "1.0.0",
    mode            = {"dashboard-only": "dry", "paper": "dry", "live": "live"}[MODE],
    db_path         = os.environ.get("NAUTILUS_UI_DB", "/data/nautilus_ui.sqlite"),
    poll_interval_s = 60,   # 1-min bars → poll every 60s
)


# ── § 3. STRATEGY CLASS ─────────────────────────────────────────────────────
#
# For paper/live mode we subclass NT's Strategy. For dashboard-only mode we
# run a fake loop without NT so this file is always runnable.

def _real_ntv_strategy_class():
    """Lazily import NT so the file runs in dashboard-only mode without NT."""
    from nautilus_trader.trading.strategy import Strategy
    from nautilus_trader.model.identifiers import InstrumentId
    from nautilus_trader.model.data import Bar, BarSpecification, BarType
    from nautilus_trader.model.enums import (
        BarAggregation, PriceType, OrderSide, TimeInForce,
    )
    from nautilus_trader.model.orders import MarketOrder
    from nautilus_trader.model.objects import Quantity

    class MinimalSmaStrategy(Strategy):
        """20-period SMA crossover on 1-minute bars."""

        # ── § 3a. Config + state ──────────────────────────────────────────
        def __init__(self, config: "MinimalSmaStrategyConfig"):
            super().__init__(config=config)
            self.instrument_id = InstrumentId.from_str(config.instrument_id)
            self.bar_type      = BarType.from_str(config.bar_type)
            self.sma_period    = config.sma_period
            self.trade_size    = Decimal(str(config.trade_size))

            # Rolling window of closes — bounded to SMA period to keep memory flat.
            self._closes: Deque[float] = deque(maxlen=self.sma_period)
            self._in_position: bool     = False
            self._entry_price: float    = 0.0
            self._entry_ts_s:  int      = 0
            self._last_equity: float    = 100_000.0   # seed for first emit
            self._cycle_count: int      = 0

        # ── § 3b. Lifecycle hooks (NT framework calls these) ───────────────
        def on_start(self) -> None:
            """Called once when the TradingNode starts this strategy."""
            log.info("MinimalSmaStrategy.on_start — subscribing to %s", self.bar_type)
            self.subscribe_bars(self.bar_type)

            # Register with the dashboard and pass `actor=self` so the SDK
            # auto-wires default V3 command handlers (force_exit / reduce_position
            # / resubmit_order). Direction routing is handled centrally via PG
            # live_trades.pos_dir — strategies don't need their own close logic.
            _UI.register(actor=self)

            # ── Operator command callbacks (optional) ────────────────────
            # The default SDK handlers cover the common cases. Strategies that
            # want pre-/post-logic register a custom callback that delegates
            # to the central helpers — never roll your own direction logic.
            #
            # Example: log every operator force-exit and delegate to
            # NautilusUIClient.close_position() / close_all_positions()
            # which route direction via PG (correct for both spot and futures).
            _UI.set_command_callback("force_exit", self._on_operator_force_exit)

            # Publish strategy config to the dashboard
            _UI.set_config({
                "strategy":      "MinimalSmaStrategy",
                "instrument":    str(self.instrument_id),
                "bar":           str(self.bar_type),
                "sma_period":    self.sma_period,
                "trade_size":    str(self.trade_size),
            })

        # ── § 3b-bis. Operator command callbacks ───────────────────────────
        def _on_operator_force_exit(self, payload: dict) -> None:
            """Custom force-exit handler that delegates to the central
            ``NautilusUIClient.close_position`` / ``close_all_positions``
            helpers.

            This is the recommended pattern for strategies that want
            additional logging, audit hooks, or pre-/post-flatten logic
            but DO NOT want to reimplement direction routing themselves.
            The central helpers read ``live_trades.pos_dir`` from PG so
            spot LONGs are correctly closed with a SELL and futures
            SHORTs are correctly closed with a BUY — your strategy code
            never has to query NT cache for position side.

            Payload (from the manager.py forceexit endpoint):
              * ``tradeid``   — ``"all"`` or a specific NT PositionId
              * ``ordertype`` — ``"market"`` or ``"limit"``
              * ``price``     — limit price (when ordertype=limit)
            """
            log.info("[OPERATOR] force_exit received: %s", payload)
            _UI.write_audit(
                source="operator", action="force_exit_received",
                payload=payload, result="pending",
            )

            tradeid = str(payload.get("tradeid", "all")).strip()
            order_type = str(payload.get("ordertype") or "market")
            limit_price = payload.get("price") or payload.get("limit_price")

            if tradeid.lower() == "all":
                # Flatten everything — close_all_positions iterates open
                # PG live_trades rows and closes each via close_position.
                n = _UI.close_all_positions(order_type=order_type)
                log.info("[OPERATOR] force_exit ALL submitted=%d", n)
            else:
                # Single position — close_position resolves direction from
                # PG and submits a market or limit order in the right side.
                ok = _UI.close_position(
                    tradeid,
                    order_type=order_type,
                    limit_price=float(limit_price) if limit_price else None,
                    fraction=1.0,
                )
                log.info("[OPERATOR] force_exit %s submitted=%s", tradeid, ok)

            # Reset our local "in_position" flag — the actual fill arrives
            # via on_position_event (NT framework callback). We optimistically
            # mark it here so the next on_bar doesn't try to re-enter while
            # the close is in flight; on_position_event will re-confirm.
            self._in_position = False

        def on_stop(self) -> None:
            log.info("MinimalSmaStrategy.on_stop")
            _UI.heartbeat("shutting_down")
            _UI.write_audit(source="strategy", action="strategy_stopped",
                            detail="on_stop called cleanly")

        # ── § 3c. Bar handler — where the alpha lives ──────────────────────
        def on_bar(self, bar: Bar) -> None:
            """
            Called by NT framework on every new bar for the subscribed bar type.

            Critical responsibilities, in order:
              1. Heartbeat — tell the dashboard we're alive
              2. Update signal state (SMA buffer)
              3. Check for entry / exit
              4. Report dashboard state

            The SDK calls here never raise on network failure — they fail-open
            (strategy continues, dashboard goes stale). So sprinkling them is safe.
            """
            self._cycle_count += 1
            close_px = float(bar.close)

            # (1) Heartbeat every bar
            try:
                _UI.heartbeat("online")
            except Exception as exc:
                log.warning("heartbeat failed: %s", exc)

            # (2) Update SMA window
            self._closes.append(close_px)
            if len(self._closes) < self.sma_period:
                # Warming up — not enough data for a signal yet. Report that state.
                _UI.set_metadata("status", f"warmup {len(self._closes)}/{self.sma_period}")
                return
            sma = sum(self._closes) / self.sma_period

            # (3) Signal: above-SMA → long, below-SMA → flat
            signal = "long" if close_px > sma else "flat"
            _UI.set_metadata("sma",         f"{sma:.2f}")
            _UI.set_metadata("last_close",  f"{close_px:.2f}")
            _UI.set_metadata("signal",      signal)

            if signal == "long" and not self._in_position:
                self._enter_long(bar, close_px)
            elif signal == "flat" and self._in_position:
                self._exit_position(bar, close_px)

            # (4) Report equity — rough estimate for demo purposes. A real
            # strategy would pull this from self.portfolio.
            unreal = (close_px - self._entry_price) * float(self.trade_size) \
                     if self._in_position else 0.0
            _UI.report_equity(
                equity         = self._last_equity + unreal,
                open_pnl       = unreal,
                open_positions = 1 if self._in_position else 0,
            )

            # (5) Drain dashboard commands (pause / resume / force_exit / etc.)
            for cmd in _UI.check_commands():
                if _UI.handle_command(cmd):
                    continue  # SDK handled it (pause/resume/stop)
                ctype = cmd.get("command")
                if ctype == "force_exit" and self._in_position:
                    _UI.log("WARN", f"force_exit via dashboard (cmd_id={cmd['command_id']})")
                    self._exit_position(bar, close_px, reason="force_exit")

        # ── § 3d. Entry / exit helpers ─────────────────────────────────────
        def _enter_long(self, bar: Bar, close_px: float) -> None:
            log.info("ENTRY long @ %.2f (sma=%.2f)", close_px, sum(self._closes)/len(self._closes))

            # Place real market order if in paper/live mode
            if MODE in ("paper", "live"):
                # Step-aware order sizing — see nui/sdk/order_sizing.py.
                #
                # NT-core's `Quantity(value, precision)` only enforces decimal
                # places. Binance enforces a stricter LOT_SIZE filter on
                # `size_increment` (the step). For low-priced or coarse-step
                # instruments (e.g. BABYUSDT step=1.0, BTCUSDT-PERP step=0.001)
                # the raw `Quantity(self.trade_size, precision=3)` call may
                # emit a value that violates LOT_SIZE and gets rejected with
                # `-1013 Filter failure: LOT_SIZE`.
                #
                # `quantize_qty_to_step` floors to size_increment, then
                # enforces min_quantity + min_notional, then calls make_qty.
                # ALWAYS rounds DOWN — never crosses the caller's intent.
                #
                # If the helper returns None, no valid order fits the
                # filters at this size — skip the entry rather than submit
                # an order Binance will reject.
                instrument = self.cache.instrument(self.instrument_id)
                qty = quantize_qty_to_step(
                    float(self.trade_size),
                    instrument,
                    price=close_px,
                )
                if qty is None or float(qty) <= 0:
                    log.warning(
                        "ENTRY skipped: trade_size=%s does not satisfy "
                        "LOT_SIZE/min_quantity/min_notional for %s",
                        self.trade_size, self.instrument_id,
                    )
                    return
                order = MarketOrder(
                    trader_id    = self.trader_id,
                    strategy_id  = self.id,
                    instrument_id = self.instrument_id,
                    order_side   = OrderSide.BUY,
                    quantity     = qty,
                    init_id      = self.clock.timestamp_ns(),
                    ts_init      = self.clock.timestamp_ns(),
                    time_in_force = TimeInForce.GTC,
                )
                self.submit_order(order)

            self._in_position = True
            self._entry_price = close_px
            self._entry_ts_s  = int(bar.ts_event / 1e9)

            # Publish the open trade to the dashboard
            _UI.report_open_trade(
                symbol         = str(self.instrument_id),
                direction      = "long",
                entry_price    = close_px,
                entry_time     = self._entry_ts_s,
                entry_tag      = "sma_cross_up",
                stake_amount   = close_px * float(self.trade_size),
                amount         = float(self.trade_size),
                nt_position_id = f"P-{self.id}-{self._entry_ts_s}",
            )

        def _exit_position(self, bar: Bar, close_px: float, reason: str = "sma_cross_down") -> None:
            pnl_abs = (close_px - self._entry_price) * float(self.trade_size)
            pnl_pct = (close_px - self._entry_price) / self._entry_price * 100.0
            hold_s  = int(bar.ts_event / 1e9) - self._entry_ts_s
            log.info("EXIT long @ %.2f  pnl=%.2f (%.2f%%)  held=%ds",
                     close_px, pnl_abs, pnl_pct, hold_s)

            if MODE in ("paper", "live"):
                # Exit via the SDK's central close_all_positions API. As of
                # 3.1.15+ the SDK's _submit_close_via_pg + close_all_positions
                # paths apply quantize_qty_to_step internally — they floor
                # the close quantity to size_increment before submitting,
                # so a stuck-fractional residual position (LOT_SIZE bug class)
                # can never block an exit. If you bypass the SDK and submit
                # a close order yourself, call quantize_qty_to_step
                # explicitly on the close quantity — same as for entries.
                self.close_all_positions(self.instrument_id)

            _UI.report_closed_trade(
                symbol         = str(self.instrument_id),
                direction      = "long",
                entry_price    = self._entry_price,
                exit_price     = close_px,
                entry_time     = self._entry_ts_s,
                exit_time      = int(bar.ts_event / 1e9),
                pnl_abs        = pnl_abs,
                pnl_pct        = pnl_pct,
                hold_bars      = max(1, hold_s // 60),
                reason         = reason,
                fee_abs        = 0.0,
                nt_position_id = f"P-{self.id}-{self._entry_ts_s}",
            )

            # Update banking
            self._last_equity += pnl_abs
            self._in_position  = False
            self._entry_price  = 0.0
            self._entry_ts_s   = 0

    # Config dataclass — NT requires one that pairs with the strategy class
    from nautilus_trader.config import StrategyConfig

    class MinimalSmaStrategyConfig(StrategyConfig, frozen=True):
        instrument_id: str = "BTCUSDT-PERP.BINANCE"
        bar_type:      str = "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"
        sma_period:    int = 20
        trade_size:    float = 0.01

    return MinimalSmaStrategy, MinimalSmaStrategyConfig


# ── § 4. DASHBOARD-ONLY FAKE LOOP ───────────────────────────────────────────
#
# When NT_V3_STRATEGY_MODE=dashboard-only, we skip the entire NT engine and
# just emit synthetic dashboard events. This verifies the manager + SDK wiring
# without needing Binance connectivity or a running TradingNode.

def run_dashboard_only_loop():
    """Fake strategy loop that pushes synthetic events every 10s."""
    import random
    log.info("Running in dashboard-only mode (no NT engine, synthetic data)")

    _UI.register()
    _UI.set_config({
        "strategy":   "MinimalSmaStrategy",
        "mode":       "dashboard-only-synthetic",
        "instrument": "BTCUSDT-PERP.BINANCE",
        "sma_period": 20,
    })

    price = 68_000.0
    equity = 100_000.0
    in_position = False
    entry_price = 0.0
    entry_ts    = 0
    cycle = 0

    while True:
        cycle += 1
        _UI.heartbeat("online")

        # Random walk the price
        price *= (1.0 + random.gauss(0, 0.001))
        signal = "long" if price > 68_000 else "flat"
        _UI.set_metadata("last_close",   f"{price:.2f}")
        _UI.set_metadata("signal",       signal)
        _UI.set_metadata("cycle",        str(cycle))

        if signal == "long" and not in_position:
            in_position, entry_price = True, price
            entry_ts = int(time.time())
            _UI.report_open_trade(
                symbol="BTCUSDT-PERP.BINANCE", direction="long", entry_price=price,
                entry_time=entry_ts, entry_tag="synthetic",
                stake_amount=price*0.01, amount=0.01,
                nt_position_id=f"P-SYN-{entry_ts}",
            )
        elif signal == "flat" and in_position:
            pnl = (price - entry_price) * 0.01
            _UI.report_closed_trade(
                symbol="BTCUSDT-PERP.BINANCE", direction="long",
                entry_price=entry_price, exit_price=price,
                entry_time=entry_ts, exit_time=int(time.time()),
                pnl_abs=pnl, pnl_pct=(price-entry_price)/entry_price*100,
                hold_bars=max(1, (int(time.time())-entry_ts)//60),
                reason="synthetic_exit", fee_abs=0.0,
                nt_position_id=f"P-SYN-{entry_ts}",
            )
            equity += pnl
            in_position = False

        _UI.report_equity(
            equity=equity + ((price-entry_price)*0.01 if in_position else 0.0),
            open_pnl=((price-entry_price)*0.01 if in_position else 0.0),
            open_positions=1 if in_position else 0,
        )

        # Drain any commands the dashboard sent
        for cmd in _UI.check_commands():
            if not _UI.handle_command(cmd):
                _UI.log("INFO", f"Unhandled synthetic command: {cmd.get('command')}")

        time.sleep(10)


# ── § 5. LIVE/PAPER MODE — NT TradingNode wiring ────────────────────────────

def run_nt_mode():
    """Paper or live mode: start a real NT TradingNode."""
    from nautilus_trader.live.node import TradingNode
    from nautilus_trader.config import (
        TradingNodeConfig,
        ImportableStrategyConfig,
        LiveExecEngineConfig,
    )
    from nautilus_trader.model.identifiers import InstrumentId

    StrategyCls, StrategyConfigCls = _real_ntv_strategy_class()

    # The set of instruments this strategy trades or holds. In production
    # this should be derived from the strategy's universe + any cold-start
    # adopted positions (live PG ownership ledger). For the minimal demo
    # we hardcode the single instrument we trade.
    MANAGED_INSTRUMENTS = [InstrumentId.from_str("BTCUSDT-PERP.BINANCE")]

    # Actor wiring (optional — enables uPnL streaming via PG NOTIFY)
    actors = []
    try:
        from nautilus_trader.config import ImportableActorConfig
        actors.append(ImportableActorConfig(
            actor_path  = "strategy_actor.shared.nui_bridge_actor:NUIBridgeActor",
            config_path = "strategy_actor.shared.nui_bridge_actor:NUIBridgeActorConfig",
            config = {
                "strategy_id":            "minimal_sma_v1",
                "component_id":           "NUI-BRIDGE",
                "upnl_stream_enabled":    True,
                "heartbeat_timeout_secs": 90,
                "heartbeat_startup_grace_secs": 300,
                "account_type":           "futures",
            },
        ))
    except ImportError:
        log.warning("NUIBridgeActor not available; strategy will use SDK polling only")

    # On accounts shared by multiple strategy processes, NT-core's
    # continuous position-check loop (LiveExecutionEngine) walks every
    # venue position every position_check_interval_secs. For instruments
    # this strategy doesn't manage (sibling-strategy holdings on the same
    # account), Path B (_process_venue_reported_positions) bypasses the
    # tolerance check and produces "Position discrepancy unresolved",
    # "Order overfill rejected", and "rounded to zero" error storms on
    # commission-net cache vs step-rounded venue dust deltas.
    #
    # Setting reconciliation_instrument_ids to the strategy's managed set
    # scopes both startup and continuous reconciliation to instruments we
    # actually own — the documented NT-core mechanism for multi-strategy
    # single-account setups (live/config.py:91, docs/concepts/live.md).
    #
    # external_order_claims complements this on the strategy side: it tells
    # NT-core which strategy_id should own venue position reports for each
    # instrument (otherwise they default to StrategyId("EXTERNAL") and
    # become permanent orphans).
    exec_engine_cfg = LiveExecEngineConfig(
        reconciliation = True,
        reconciliation_instrument_ids = MANAGED_INSTRUMENTS,
        open_check_interval_secs = 10.0,
        position_check_interval_secs = 30.0,
        reconciliation_lookback_mins = 120,
    )

    config = TradingNodeConfig(
        trader_id = "MINIMAL-SMA",
        exec_engine = exec_engine_cfg,
        strategies = [
            ImportableStrategyConfig(
                strategy_path = "examples.minimal_strategy:MinimalSmaStrategy",
                config_path   = "examples.minimal_strategy:MinimalSmaStrategyConfig",
                config = {
                    "instrument_id":        "BTCUSDT-PERP.BINANCE",
                    "bar_type":             "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
                    "sma_period":           20,
                    "trade_size":           0.01,
                    # Tells NT-core to attribute venue position reports for
                    # this instrument to this strategy on cold start.
                    "external_order_claims": [str(iid) for iid in MANAGED_INSTRUMENTS],
                },
            ),
        ],
        actors = actors,
        # ADAPT: venue + credentials config — see docs/SDK_INTEGRATION.md for full details
    )

    node = TradingNode(config=config)
    node.build()
    try:
        node.run()
    except KeyboardInterrupt:
        log.info("Interrupted — shutting down")
    finally:
        node.dispose()


# ── § 6. ENTRY POINT ────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s")

    if MODE == "dashboard-only":
        run_dashboard_only_loop()
    else:
        run_nt_mode()
