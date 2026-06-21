"""Purpose-built minimal Strategy for the parity-harness self-parity test.

BP-003: this is now the v2 (composed-service + forwarder) shape, mirroring the
live DemoStrategy_NT.py template, so the harness exercises the forwarder MRO +
composed-service contract of every real fleet strategy. It stubs all
production-side surfaces
(PG/NUI/force-exit callback/BTC-1h subscription/bnb-burn preflight/
b0_* boot-phase machinery/SQLite preload) so the strategy can run entirely
under a ``BacktestEngine`` with no external dependencies.

The strategy records three traces consumed by ``ParityRunner``:

  - ``gate_trace`` — one dict per processed bar capturing the gate state
                     (G1, G9, REG-V11, DailyPnLKill, SLGateMixin block).
  - ``entry_trace`` — every entry event ``(ts_ns, symbol, side)`` emitted.
  - ``exit_trace``  — every exit event ``(ts_ns, symbol, side)`` emitted.

The stub alpha (``_entry_signal`` / ``_exit_signal``) never emits orders
(locked decision D4), so entry/exit traces are empty for the self-parity
run — that is the legitimate baseline the harness must handle cleanly.

Forwarder MRO (DO NOT reorder — matches DemoStrategy_NT.py):

  PositionMetadataForwarder - metadata surface → self._pos_meta
  OrderEventLogForwarder    - 11 thin order-event handlers → self._order_log
  RiskGateForwarder         - SL-gate + daily-PnL-kill → self._sl_gate / self._daily_kill
  Strategy                  - NT base class
  (the behaviour lives in the four composed services built in __init__/on_start)

Cross-repo import: ``shared.*`` resolves via ``tests/conftest.py`` extending
``sys.path`` with the Nautilus_Strategies strategies directory.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar
from nautilus_trader.trading.strategy import Strategy

# BP-003: composed services + service-binding forwarder mixins (the v2 model).
# Mirrors the live DemoStrategy_NT.py template. This v2 fixture stays live and
# backs test_demo_strategy_parity.py (self-determinism) + the parity-harness
# failure-mode tests. (BP-004: the v1-vs-v2 demo gate test_demo_forwarder_parity
# + its v1 4-mixin frozen reference were retired to NT-V3/retired/.)
from shared.entry_metadata import BaseEntryMetadata  # BP-004: non-deprecated home
from shared.services import (
    DailyPnLKillService,
    OrderEventLogForwarder,
    OrderLogService,
    PositionMetadataForwarder,
    PositionMetadataService,
    RiskGateForwarder,
    SLGateService,
)


def _bars_per_day(timeframe: str) -> int:
    tf = timeframe.lower().strip()
    if tf.endswith("m"):
        return 1440 // int(tf[:-1])
    if tf.endswith("h"):
        return 24 // int(tf[:-1])
    if tf == "1d":
        return 1
    raise ValueError(f"Unrecognised timeframe: {timeframe!r}")


class DemoParityStrategyConfig(StrategyConfig, frozen=True):
    """Config for ``DemoParityStrategy``.

    Mirrors the gate-stack toggles from ``DemoStrategyConfig`` so the
    SLGateMixin / DailyPnLKillMixin / G1 / G9 paths are exercised, but
    production-side surfaces (``db_path``, ``pg_dsn``, NUI fields,
    ``preload_end_ts_ns``) are left at their no-op defaults.
    """

    # ── Universe ────────────────────────────────────────────────────────────
    universe: tuple[str, ...] = ()    # explicit symbol list e.g. ("BTCUSDT-PERP",)
    venue: str = "BINANCE"
    timeframe: str = "5m"
    # Bar spec passed to ``BarType.from_str(f"<inst>.<venue>-{bar_spec}")``.
    # MUST match what the harness's ParityRunner uses (default
    # ``5-MINUTE-LAST-EXTERNAL``). Plumbed through here so a future test
    # with a 1h catalog can't silently mismatch.
    bar_spec: str = "5-MINUTE-LAST-EXTERNAL"

    initial_equity: float = 400.0
    max_open_trades: int = 10
    fee: float = 0.0005

    # ── No-warmup so every catalog bar generates a trace row ───────────────
    startup_bars: int = 0

    # ── Gate stack (a subset of DemoStrategyConfig — D5 enabled gates) ────
    g1_enabled: bool = True
    btc_sma_bars: int = 4800
    g2_enabled: bool = False
    # NOTE: msgspec.Struct interprets ``field(default_factory=dict)`` as a
    # Field descriptor, not an empty dict — the bare ``{}`` literal is the
    # correct pattern here (matches DemoStrategyConfig). ``frozen=True``
    # on the Struct freezes attribute reassignment but NOT the contents
    # of mutable defaults like this dict; treat it as read-only by
    # convention — mutating it at runtime would corrupt the class-level
    # default and break parity determinism across runs.
    g2_thresholds: dict = {}
    g9_enabled: bool = True
    min_daily_notional_usdt: float = 0.0
    volume_lookback_days: int = 30
    g9_liq_enabled: bool = False
    g9_liq_mult: float = 10.0
    g7_volume_sort: bool = True
    rc1_enabled: bool = False
    min_history_months: int = 0
    reg_v11_enabled: bool = True
    s13_enabled: bool = False
    s14_enabled: bool = False
    vscore_enabled: bool = False
    gamma_enabled: bool = False
    g2_ho_enabled: bool = False
    gvwap_macro_enabled: bool = False
    gvwap_dev_enabled: bool = False
    gvwap_width_enabled: bool = False

    # ── Runtime — all no-op for the harness ────────────────────────────────
    db_path: str = ""
    preload_end_ts_ns: int = 0
    dry_run: bool = True
    daily_kill_threshold: float = 0.08
    hard_floor_pct: float = 0.12
    allow_bnb_discount: bool = False
    settlement_currency: str = "USDT"

    position_id_prefix: str = "PARITY-"


@dataclass
class _SymState:
    bar_count: int = 0
    vol_not: deque = field(default_factory=lambda: deque(maxlen=10_000))


class DemoParityStrategy(
    PositionMetadataForwarder,
    OrderEventLogForwarder,
    RiskGateForwarder,
    Strategy,
):
    """Minimal Strategy for the parity-harness self-parity test (BP-003 v2:
    composed services + forwarder mixins; mirrors DemoStrategy_NT.py)."""

    _NTV3_COMPOSED_SERVICES: tuple[str, ...] = (
        "OrderLogService",
        "PositionMetadataService",
        "SLGateService",
        "DailyPnLKillService",
    )

    def __init__(self, config: DemoParityStrategyConfig) -> None:
        super().__init__(config)
        self.cfg = config

        # BP-003: the four composed services (replace the v1 4-mixin chain). The
        # forwarder mixins above expose the method surface delegating to these.
        self._pos_meta = PositionMetadataService(self, BaseEntryMetadata)
        self._sl_gate = SLGateService(strategy=self, cfg=config)
        self._daily_kill = DailyPnLKillService(threshold=config.daily_kill_threshold)
        self._order_log = OrderLogService(strategy_id="")

        # Per-symbol state — pre-allocated so on_bar can fail-loud if it
        # sees a symbol that wasn't in the configured universe (a sign the
        # test catalog and strategy config drifted apart).
        self._st: dict[str, _SymState] = {sym: _SymState() for sym in config.universe}

        # SLGateService auto-detects this attribute name in _sl_gates_init().
        self._btc_sma_buf: deque = deque(maxlen=config.btc_sma_bars)
        self._btc_sma: Optional[float] = None

        # G7 signal queue — kept for parity with DemoStrategy_NT.py wiring;
        # the stub alpha never enqueues anything.
        self._signal_queue: dict[int, list[dict]] = {}

        # SLGateService reads this at top of each gate check (F-A14 anchor).
        self._sl_current_bar_ts_ns: int = 0

        # Harness-readable traces — populated by on_bar. Tuples are
        # constructed by the runner after engine.dispose() so on_bar can
        # append cheaply.
        self.gate_trace: list[dict] = []
        self.entry_trace: list[dict] = []
        self.exit_trace: list[dict] = []

        self._bars_per_day: int = _bars_per_day(config.timeframe)

    # ── Lifecycle (subset of canonical sequence; production-side stubbed) ──

    def on_start(self) -> None:
        super().on_start()

        # BP-003 composed-service init: rebuild OrderLogService with the real id
        # (PositionMetadataService/SLGateService/DailyPnLKillService were built in
        # __init__); reset the daily-PnL-kill baseline (runtime call via the
        # RiskGateForwarder surface).
        self._order_log = OrderLogService(strategy_id=str(self.id))
        self._daily_pnl_kill_reset_baseline(self.cfg.initial_equity)

        # Skipped production-side wiring (documented in module docstring):
        #   assert_bnb_burn_disabled / init_nui_and_pg / register_force_exit_callback
        #   b0_enter_phase1 / b0_install_phase_promote_timer / b0_mark_*
        #   BTC 1h subscription / preload_from_db / dynamic universe discovery

        # Subscribe to the explicit universe at the configured bar spec.
        # The spec is plumbed through the config so it can't silently
        # diverge from the harness's BarType.from_str(...) call.
        from nautilus_trader.model.data import BarType  # local import keeps
        # the module's top-level import surface minimal in case NT-core
        # changes the BarType import path in a future point release.
        for sym in self.cfg.universe:
            bt = BarType.from_str(
                f"{sym}.{self.cfg.venue}-{self.cfg.bar_spec}",
            )
            self.subscribe_bars(bt)

        # Gate init must come last (after BTC buffer allocation in __init__).
        self._sl_gates_init()

    def on_stop(self) -> None:
        self._signal_queue.clear()

    # ── Bar routing ────────────────────────────────────────────────────────

    def on_bar(self, bar: Bar) -> None:
        # F-A14 anchor — SLGateService reads this at the top of each gate
        # check. This is the CURRENT bar ts_event (not the previous bar's);
        # the SL gates evaluate the bar that just arrived.
        self._sl_current_bar_ts_ns = bar.ts_event

        # Daily-PnL kill baseline reset — pass the BAR'S timestamp instead
        # of wall-clock ``datetime.now()`` so the rolling baseline depends
        # on the catalog clock, not the host clock. Without this, a
        # self-parity run that straddles UTC midnight on a slow CI machine
        # would see one run flip its baseline mid-stream and the other
        # not, producing spurious gate-trace drift. Integer division
        # preserves second-resolution boundaries (1e9 float division
        # would lose ns precision for ts_event > 2**53 — far outside the
        # 2024 catalog window but cheap defense).
        bar_dt = datetime.fromtimestamp(bar.ts_event // 1_000_000_000, tz=timezone.utc)
        self._daily_pnl_kill_check_reset(
            now_utc=bar_dt,
            current_equity=self.cfg.initial_equity,
        )

        # G7 housekeeping — flush any stale queued signals.
        if self.cfg.g7_volume_sort:
            self._flush_signal_queue(bar.ts_event)

        sym = bar.bar_type.instrument_id.symbol.value
        if sym not in self._st:
            # Intentional silent skip: bars for symbols not in the
            # configured universe (e.g. a BTC 1h subscription a real
            # strategy adds but the parity strategy doesn't). The harness's
            # universe/catalog symbol-set check in ParityRunner.__init__
            # prevents the more dangerous mis-configuration of "catalog
            # has data the strategy will never see".
            return
        self._process_bar(sym, bar)

    def _process_bar(self, canon: str, bar: Bar) -> None:
        st = self._st[canon]
        close = float(bar.close)
        volume = float(bar.volume)

        st.vol_not.append(close * volume)
        st.bar_count += 1

        # Evaluate the recorded gates each bar (D5 enabled gates).
        g1_ok = self._g1_ok()
        g9_ok = self._g9_ok(st)
        reg_v11_active = self._btc_sma is not None and self.cfg.reg_v11_enabled
        sl_blocked, sl_reason = self._sl_entry_blocked(canon)
        daily_kill_blocks = self._daily_pnl_kill_blocks_entry(self.cfg.initial_equity)

        self.gate_trace.append({
            "bar_ts_ns": int(bar.ts_event),
            "symbol": canon,
            "bar_count": st.bar_count,
            "g1_ok": bool(g1_ok),
            "g9_ok": bool(g9_ok),
            "reg_v11_active": bool(reg_v11_active),
            "sl_blocked": bool(sl_blocked),
            "sl_reason": str(sl_reason or ""),
            "daily_pnl_kill_blocks": bool(daily_kill_blocks),
        })

        # Stub alpha — D4 contract: harness must handle 0 trades cleanly.
        # _entry_signal / _exit_signal exist for API parity with the
        # canonical template; they always return False here so the entry/
        # exit traces stay empty for the self-parity run.

    # ── Stub alpha — never emits orders (D4) ───────────────────────────────

    def _entry_signal(self, st: _SymState, close: float) -> bool:
        return False

    def _exit_signal(self, st: _SymState, close: float) -> bool:
        return False

    # ── Gate helpers (1:1 with DemoStrategy_NT.py — for self-parity, the
    #    decisions don't matter as long as they're deterministic) ──────────

    def _g1_ok(self) -> bool:
        if self._btc_sma is None or not self._btc_sma_buf:
            return True
        return float(self._btc_sma_buf[-1]) > self._btc_sma

    def _g9_ok(self, st: _SymState) -> bool:
        lookback = self.cfg.volume_lookback_days * self._bars_per_day
        n = min(len(st.vol_not), lookback)
        if n < self._bars_per_day:
            return True
        avg_daily = (sum(list(st.vol_not)[-n:]) / n) * self._bars_per_day
        return avg_daily >= self.cfg.min_daily_notional_usdt

    def _flush_signal_queue(self, current_ts_ns: int) -> None:
        stale = [ts for ts in self._signal_queue if ts < current_ts_ns]
        for ts in stale:
            self._signal_queue.pop(ts, None)
