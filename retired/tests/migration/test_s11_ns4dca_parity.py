"""B-007 (M6, 3rd deletion) — S11 ns4dca CTL golden-parity gate (LD-22).

Proves the composed-service migration of S11 is behavior-preserving: the
pre-migration class (4-mixin inheritance, frozen verbatim in
``strategies/S11/.../_newstrategy4dca_ctl_v1_frozen.py`` as
``Newstrategy4dcaCTL_NTStrategyV1``) and the post-migration class (mixins
removed; OrderLogService + PositionMetadataService held by composition;
``Newstrategy4dcaCTL_NTStrategy`` in ``Newstrategy4dcaCTL_NT.py``) produce
IDENTICAL traces under LD-22 strict equality:

  * per-bar gate decisions match 100%
  * every entry / exit (ts, symbol, side) matches
  * realised + unrealised PnL + equity within 1 bp

Why ``dry_run=False``.  S11's ``dry_run=True`` path simulates fills inline in a
private ``_open_positions`` dict and NEVER submits an NT order — so it does not
touch the metadata service, the order-event handlers, or on_save/on_load
metadata, i.e. NONE of the code the migration changes.  A dry-run parity test
would be vacuous.  We therefore run ``dry_run=False`` so real ``submit_order``
-> engine fill -> ``on_event`` OrderFilled -> ``_fill_handlers.handle_entry_fill``
-> ``finalize_entry`` -> the composed ``PositionMetadataService.attach_metadata``
(and the exit fill -> ``detach_metadata``) + the 16 composed OrderLogService
order-event handlers are exercised on every entry and exit.

S11-SPECIFIC vs S6 / S1V1C — why the entry/exit is FORCED, not signal-driven.
S11 has a 220-bar warmup gate (``WARMUP_BARS = 220``) and a heavy NFI signal
stack (``core/signals.compute_entry_signals`` over 700-bar indicator arrays).
Deterministically firing a *real* NFI entry from synthetic OHLCV is
impractical — and, critically, the signal/indicator math is UNCHANGED by the
B-007 migration (it touches only order-event logging + position metadata).
So this test stubs ``_check_entry`` / ``_check_exit`` to call the strategy's
UNCHANGED ``_open_position`` / ``_close_position`` (the real live order path)
at chosen post-warmup bars — applied IDENTICALLY to v1 and v2. The forced
entry/exit still drives the entire migrated surface end-to-end; what it skips
(signal evaluation) is byte-identical between the two classes and outside the
migration's blast radius. The catalog only has to clear the 220-bar warmup
and give the trade a few bars of climb so the forced exit realises PnL.

S11-SPECIFIC exit gate. S11's live exit path resolves the NT position via
``_get_sym_position_and_metadata`` which applies the WS-2.1 log-truth filter
(``_admit_cache_position`` against ``_fetch_log_truth_keys``). With ``_pg=None``
the log-truth key set is empty (fail-closed) and the BacktestEngine's HEDGING
PositionId carries none of S11's prefix tokens, so admission would reject every
cache position and NO exit could ever fire. We therefore stub the module-level
``_admit_cache_position`` -> True (the live "admitted" branch) and
``_fetch_log_truth_keys`` -> empty set, applied EQUALLY to v1 and v2 — exactly
S1V1C's pattern of emulating the admitted live exit branch in-harness.

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * ``_init_nui`` / ``_init_pg`` -> no-op (NUI dashboard / PG trade writer).
  * ``_load_historical_data`` -> no-op (PG/`/app/sdk` market data).
  * module ``_admit_cache_position`` -> True / ``_fetch_log_truth_keys`` -> set()
    (emulate the admitted log-truth exit branch — see above).
  * module ``warn_on_currently_open_drift`` -> no-op (on_start PG drift WARN).
  * module ``record_open`` / ``cancel_hard_floor_stop`` -> no-op (PG INSERT /
    venue stop cancel).
  * shared ``entry_finalize.record_open`` / ``submit_hard_floor_stop`` and
    ``fill_handlers.check_commission_currency_on_first_fill`` -> no-op (the
    finalize-entry side-effects: PG INSERT / venue stop submit / ccy check).
  * ``strategies._binance_error_classifier.notify_rejection`` -> no-op.
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces themselves (gate_trace / entry_trace / exit_trace) are populated by
monkeypatched WRAPPERS around the (here-forced) ``_check_entry`` / ``_check_exit``
plus a wrapper around the UNCHANGED ``on_bar`` — identical for both versions —
so the harness's ``ParityRunner`` can read them without editing the strategy.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work \
    -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s11_ns4dca_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S11.S11_ns4dca_Binance._newstrategy4dca_ctl_v1_frozen import (  # noqa: E501
    Newstrategy4dcaCTL_NTStrategyV1 as STRATEGY_V1,
    Newstrategy4dcaCTL_NTConfig as _CfgV1,
)
from strategies.S11.S11_ns4dca_Binance import Newstrategy4dcaCTL_NT as _v2mod

STRATEGY_V2 = _v2mod.Newstrategy4dcaCTL_NTStrategy
_CfgV2 = _v2mod.Newstrategy4dcaCTL_NTConfig

CATALOG_PATH = str(Path(__file__).parent / "data" / "s11_ns4dca")

# S11's universe is LOGICAL symbols ("BTC" -> instrument BTCUSDT-PERP.BINANCE).
# Register the harness symbol keys under those logical names so the CSV
# filenames (BTC_5m.csv / ETH_5m.csv), the instrument factories, and
# config.universe all agree (the ParityRunner universe-consistency check
# requires symbols == config.universe). NB S11 force-inserts "BTC" into the
# universe if absent (gate buffers), so we include it explicitly.
SYMBOLS = ("BTC", "ETH")
# S11 is SPOT — it builds instrument IDs "BTCUSDT.BINANCE" (no -PERP) in
# on_start. We must register SPOT instruments so the strategy's bar
# subscriptions match the engine's bar_type and so the cache lookup in
# on_start (cache.instrument("BTCUSDT.BINANCE")) succeeds. The *-perp factories
# used by the S6 / S1V1C futures gates would mint "BTCUSDT-PERP.BINANCE" and
# the strategy would skip every symbol (no instrument in cache).
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_binance,
    "ETH": TestInstrumentProvider.ethusdt_binance,
}
BAR_SPEC = "5-MINUTE-LAST-EXTERNAL"
STARTING_BALANCE = 4097.0

# The traded symbol + the post-warmup bar-count thresholds at which the test
# forces the entry (once) and the exit (once). WARMUP_BARS=220 and the
# warmup gate increments _bars_processed per 5m bar across BOTH symbols, so
# by the time ETH bars are flowing post-warmup _bars_processed is well past
# 220. We force the entry on the first ETH bar seen at/after ENTRY_AT and
# the exit on the first ETH bar seen at/after EXIT_AT.
_TRADE_SYM = "ETH"
_ENTRY_AT_BARS = 228
_EXIT_AT_BARS = 236


def _build_config(cfg_cls):
    return cfg_cls(
        strategy_id="S11-PARITY-001",
        order_id_tag="S11PAR",
        universe=SYMBOLS,
        venue="binance",
        timeframe="5m",
        dry_run=False,            # exercise the live order path (see module doc)
        initial_equity=STARTING_BALANCE,
        max_open_trades=15,
        # Turn off every live-side knob so on_start/on_bar stay deterministic.
        g1_enabled=False,
        g9_enabled=False,
        quote_tick_enabled=False,     # no @bookTicker stream in the backtest
        risk_state_persistence_enabled=False,
        # S11's on_start asserts STOPLOSS_FLOOR == -hard_floor_pct (a config
        # sync guard), so hard_floor_pct must stay 0.12. The hard-floor stop
        # SUBMIT is neutralised by stubbing submit_hard_floor_stop (the venue
        # round-trip) — equally for v1 and v2 — so the floor_pct value has no
        # effect on the traced behavior.
        hard_floor_pct=0.12,
        nui_db_path="",
    )


def _install_stubs(monkeypatch, strategy_cls, module):
    """Patch the live deps + trace capture for ONE version. Applied identically
    to v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. NUI / PG / SDK history loaders -> no-op.
    monkeypatch.setattr(strategy_cls, "_init_nui", lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_init_pg", lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_load_historical_data",
                        lambda self: None, raising=True)

    # 2. Log-truth admitted-branch emulation (see module doc). Patched at the
    #    strategy module's import alias so the exit path's
    #    _get_sym_position_and_metadata admits the BacktestEngine position.
    monkeypatch.setattr(module, "_fetch_log_truth_keys",
                        lambda *a, **k: set(), raising=True)
    monkeypatch.setattr(module, "_admit_cache_position",
                        lambda *a, **k: True, raising=True)

    # 3. on_start PG drift WARN -> no-op (reads PG/cache).
    monkeypatch.setattr(module, "warn_on_currently_open_drift",
                        lambda *a, **k: None, raising=True)

    # 4. Module-level + shared finalize side-effects reachable from the live
    #    fill path -> no-op (PG INSERT / venue stop submit/cancel / ccy check /
    #    rejection classifier).
    monkeypatch.setattr(module, "record_open", lambda *a, **k: None, raising=True)
    monkeypatch.setattr(module, "cancel_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.entry_finalize.record_open",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.entry_finalize.submit_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr(
        "strategies.shared.fill_handlers.check_commission_currency_on_first_fill",
        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies._binance_error_classifier.notify_rejection",
                        lambda *a, **k: None, raising=True)

    # 5. Trace capture + deterministic FORCED entry/exit. Identical for both
    #    versions. _check_entry/_check_exit are replaced with deterministic
    #    drivers that call the UNCHANGED _open_position / _close_position (the
    #    real live order path) once each at the chosen post-warmup bars.
    def _ensure_traces(self):
        if not hasattr(self, "gate_trace"):
            self.gate_trace = []
            self.entry_trace = []
            self.exit_trace = []
            self._parity_entered = False
            self._parity_exited = False

    def _forced_check_entry(self, sym):
        # Drive a single real entry on the traded symbol once warmup is well
        # clear. Calls the UNCHANGED _open_position so submit_order -> fill ->
        # finalize_entry -> attach_metadata (the migrated path) all run.
        if sym != _TRADE_SYM or self._parity_entered:
            return
        if self._bars_processed < _ENTRY_AT_BARS:
            return
        close_buf = self._close_buffers.get(sym)
        if not close_buf:
            return
        price = float(close_buf[-1])
        self._parity_entered = True
        ts_ns = int(self.clock.timestamp_ns())
        self._open_position(sym, price, "parity")
        self.entry_trace.append({
            "ts_ns": ts_ns,
            "symbol": str(sym),
            "side": "BUY",   # S11 is long-only spot
        })

    def _forced_check_exit(self, sym, current_close):
        # Drive a single real exit on the traded symbol a few bars after the
        # entry. Calls the UNCHANGED _close_position so submit_order -> exit
        # fill -> detach_metadata (the migrated path) all run.
        if sym != _TRADE_SYM or self._parity_exited:
            return
        if self._bars_processed < _EXIT_AT_BARS:
            return
        self._parity_exited = True
        ts_ns = int(self.clock.timestamp_ns())
        result = self._close_position(sym, float(current_close), "parity_exit")
        if result:
            self.exit_trace.append({
                "ts_ns": ts_ns,
                "symbol": str(sym),
                "side": "SELL",  # exit of a long is a SELL
            })

    orig_on_bar = strategy_cls.on_bar

    def _wrapped_on_bar(self, bar):
        _ensure_traces(self)
        orig_on_bar(self, bar)
        # One deterministic gate-decision row per processed bar. Beyond the
        # gate-visible state, this snapshots the internal state DRIVEN BY THE
        # MIGRATED SERVICES so v1 (mixin) vs v2 (composed service) drift is
        # caught: open_metadata_count (PositionMetadataService store size) and
        # the live metadata fields of every open position read via the
        # service's iter_open_positions() (exercises get_metadata's live-ref
        # contract, H2). A regression in attach/detach/get/iter on the v2
        # service path makes one of these fields diverge from v1.
        sym = self._bar_type_to_symbol(bar.bar_type)
        meta_rows = []
        try:
            for pos, meta in self.iter_open_positions():
                key = str(pos.instrument_id.symbol.value)
                if meta is None:
                    meta_rows.append((key, None))
                else:
                    meta_rows.append((
                        key,
                        (str(meta.entry_tag),
                         round(float(meta.peak_price), 6),
                         round(float(meta.size_usdt), 6)),
                    ))
        except Exception as exc:  # pragma: no cover - surfaced as drift
            meta_rows = [("__iter_error__", str(exc))]
        meta_rows.sort(key=lambda r: r[0])
        self.gate_trace.append({
            "bar_ts_ns": int(bar.ts_event),
            "symbol": str(sym or ""),
            "bars_processed": int(self._bars_processed),
            "btc_bull": bool(self._btc_ema200_bull),
            "btc_slope_pos": bool(self._btc_ema200_slope_pos),
            "open_count": int(self._get_open_count()),
            "open_metadata_count": int(self.open_metadata_count),
            "equity": round(float(self._current_equity()), 6),
            "open_meta": tuple(meta_rows),
        })

    monkeypatch.setattr(strategy_cls, "_check_entry", _forced_check_entry,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_check_exit", _forced_check_exit,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "on_bar", _wrapped_on_bar, raising=True)


def _run(monkeypatch, strategy_cls, cfg_cls, module):
    _install_stubs(monkeypatch, strategy_cls, module)
    runner = ParityRunner(
        strategy_cls,
        strategy_config=_build_config(cfg_cls),
        catalog_dir=CATALOG_PATH,
        symbols=SYMBOLS,
        instrument_factories=INSTRUMENT_FACTORIES,
        bar_spec=BAR_SPEC,
        starting_balance_usdt=STARTING_BALANCE,
        dangling_policy="include",  # fold uPnL if a position settles open
    )
    return runner.run()


def _v1_module():
    import strategies.S11.S11_ns4dca_Binance._newstrategy4dca_ctl_v1_frozen as m  # noqa: E501
    return m


def test_s11_ns4dca_parity(monkeypatch) -> None:
    """v1 (4-mixin) vs v2 (composed-service) LD-22 strict parity."""
    import _pytest.monkeypatch as _mp

    mp_v1 = _mp.MonkeyPatch()
    try:
        trace_v1 = _run(mp_v1, STRATEGY_V1, _CfgV1, _v1_module())
    finally:
        mp_v1.undo()

    mp_v2 = _mp.MonkeyPatch()
    try:
        trace_v2 = _run(mp_v2, STRATEGY_V2, _CfgV2, _v2mod)
    finally:
        mp_v2.undo()

    print(
        "\n[S11 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S11 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S11 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S11 PARITY] exits   v1={trace_v1.exit_events}"
    )

    # Sanity: the run must be NON-TRIVIAL — at least one entry + one exit, so the
    # metadata service + order handlers are genuinely exercised.
    assert len(trace_v1.entry_events) >= 1, (
        f"expected >=1 entry; got {trace_v1.entry_events!r}")
    assert len(trace_v1.exit_events) >= 1, (
        f"expected >=1 exit; got {trace_v1.exit_events!r}")
    assert len(trace_v1.gate_decisions) > 0

    assert_ld22_equality(trace_v1, trace_v2)
