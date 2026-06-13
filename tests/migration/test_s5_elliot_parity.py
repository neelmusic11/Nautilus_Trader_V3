"""B-007 (S5, 4th fleet deletion) — ElliotV5HO_30m golden-parity gate (LD-22).

Proves the composed-service migration of S5 is behavior-preserving: the
pre-migration class (4-mixin inheritance — and UNLIKE S6/S1V1C/S11, S5 ACTIVELY
used SLGateMixin + DailyPnLKillMixin — frozen verbatim in
``strategies/S5/.../_elliotv5ho_30m_v1_frozen.py`` as
``ElliotV5HO_30m_NTStrategyV1``) and the post-migration class (mixins removed;
OrderLogService + PositionMetadataService + SLGateService + DailyPnLKillService
held by composition; ``ElliotV5HO_30m_NTStrategy`` in ``ElliotV5HO_30m_NT.py``)
produce IDENTICAL traces under LD-22 strict equality.

Why ``dry_run=False``.  S5's ``dry_run``/``paper_mode`` path simulates the open
inline in per-symbol shadow state and NEVER submits an NT order — so it does not
touch the order-event handlers, the metadata service, or the fill path, i.e.
NONE of the code the migration changes. We therefore run dry_run=False +
paper_mode=False so real ``submit_order`` -> engine fill -> ``on_order_filled``
-> the composed services path is exercised on every entry and exit.

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * ``_run_pg6_bootstrap`` -> no-op (HI-5 BNB preflight + NUI/PG SDK bootstrap).
  * ``_run_cold_start_preload`` -> not triggered (db_path + pg_marketdata_dsn
    both empty in the config), so no stub needed.
  * ``_nui_heartbeat`` -> no-op (NUI dashboard poll).
  * shared ``record_open`` / ``submit_hard_floor_stop`` / ``cancel_hard_floor_stop``
    / ``check_commission_currency_on_first_fill`` / ``notify_rejection`` -> no-op.
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces (gate_trace / entry_trace / exit_trace) are populated by
monkeypatched WRAPPERS around the UNCHANGED methods ``_process_30m_bar`` /
``_open_position`` / ``_close_position`` — identical wrappers for both versions
— and snapshot the SERVICE-DRIVEN state (SLGate regime + size-mult, daily-kill
baseline/block, metadata-store size) so a v1-vs-v2 service drift is caught.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s5_elliot_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S5.S5_ElliotV5HO_30m_Binance._elliotv5ho_30m_v1_frozen import (  # noqa: E501
    ElliotV5HO_30m_NTStrategyV1 as STRATEGY_V1,
)
from strategies.S5.S5_ElliotV5HO_30m_Binance import ElliotV5HO_30m_NT as _v2mod
from strategies.S5.S5_ElliotV5HO_30m_Binance._elliotv5ho_30m_v1_frozen import (  # noqa: E501
    ElliotV5HO_30m_NTConfig as _CfgV1,
)

STRATEGY_V2 = _v2mod.ElliotV5HO_30m_NTStrategy
_CfgV2 = _v2mod.ElliotV5HO_30m_NTConfig

CATALOG_PATH = str(Path(__file__).parent / "data" / "s5_elliot")

# S5's universe is LOGICAL symbols ("ETH" -> instrument ETHUSDT-PERP.BINANCE).
# BTC drives the SLGate observe path + macro EMAs; ETH is the trading pair.
SYMBOLS = ("BTC", "ETH")
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_perp_binance,
    "ETH": TestInstrumentProvider.ethusdt_perp_binance,
}
# S5 subscribes 5m signal bars per pair (aggregated 6->1 into 30m) + 1h bars
# (BTC macro + pair informative). The harness loads <symbol>_5m.csv and feeds
# them as the bar_spec we name here; S5 dispatches on bar_type so we drive the
# 5m signal path with 5-MINUTE bars.
BAR_SPEC = "5-MINUTE-LAST-EXTERNAL"
STARTING_BALANCE = 100_000.0


def _build_config(cfg_cls):
    return cfg_cls(
        strategy_id="S5-PARITY-001",
        order_id_tag="S5PARITY",
        universe=SYMBOLS,
        venue="BINANCE",
        dry_run=False,            # exercise the live order path (see module doc)
        paper_mode=False,
        initial_equity=STARTING_BALANCE,
        max_open_trades=10,
        # Low startup gate so an entry can fire within the catalog window.
        startup_bars=5,
        # Every SLGate / port-level gate OFF (default) so on_bar is deterministic
        # and the SLGate path returns size_mult=1.0 (not blocked). reg_v11 OFF.
        g1_enabled=False,
        g9_enabled=False,
        rc1_enabled=False,
        g2_enabled=False,
        g9_liq_enabled=False,
        reg_v11_enabled=False,
        g2_ho_enabled=False,
        s13_enabled=False,
        s14_enabled=False,
        vscore_enabled=False,
        gamma_enabled=False,
        # Health filter wide-open so health_ok is True for the synthetic series.
        min_quote_vol_24h=0.0,
        max_atr_pct=10.0,
        max_candle_range_pct=10.0,
        # Entry-1: close < ema_buy*dyn_offset AND ewo > ewo_high AND rsi < rsi_buy.
        # Make ewo_high easy (negative) and rsi_buy permissive so the dip fires.
        ewo_high=-100.0,
        rsi_buy=100,
        hard_floor_pct=0.0,
        nui_db_path="",
        db_path="",
        pg_marketdata_dsn="",
        preload_end_ts_ns=0,
    )


def _install_stubs(monkeypatch, strategy_cls, module):
    """Patch the live deps + trace capture for ONE version. Applied identically
    to v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. PG-6 SDK bootstrap (BNB preflight + NUI + PG writer) -> no-op. The real
    #    bootstrap sets self._pg / self._nui_client via init_nui_and_pg; with it
    #    stubbed we set them to None so the shared finalize_entry / fill path
    #    (which reads strategy._pg) degrades gracefully instead of AttributeError.
    def _stub_pg6(self):
        self._pg = None
        self._nui_client = None
    monkeypatch.setattr(strategy_cls, "_run_pg6_bootstrap", _stub_pg6,
                        raising=True)
    # 2. NUI heartbeat -> no-op (avoids _nui_client poll on a None client).
    monkeypatch.setattr(strategy_cls, "_nui_heartbeat",
                        lambda self, *_a, **_k: None, raising=True)

    # 3. Shared side-effect deps reachable from the live fill path -> no-op.
    monkeypatch.setattr("strategies.shared.entry_finalize.record_open",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.entry_finalize.submit_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.fill_handlers.check_commission_currency_on_first_fill",  # noqa: E501
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.fill_handlers.cancel_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    # cancel_hard_floor_stop is also bound into the strategy module namespace
    # (direct `from ... import`).
    monkeypatch.setattr(module, "cancel_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    # notify_rejection is lazily imported by fill_handlers; stub at source.
    monkeypatch.setattr("strategies._binance_error_classifier.notify_rejection",
                        lambda *a, **k: None, raising=True)

    # 4. Trace capture — wrap UNCHANGED methods, identical for both versions.
    def _ensure_traces(self):
        if not hasattr(self, "gate_trace"):
            self.gate_trace = []
            self.entry_trace = []
            self.exit_trace = []

    orig_process = strategy_cls._process_30m_bar
    orig_open = strategy_cls._open_position
    orig_close = strategy_cls._close_position

    def _wrapped_process(self, canon, st, o, h, l, c, v, *, bar_ts_ns=0):
        _ensure_traces(self)
        orig_process(self, canon, st, o, h, l, c, v, bar_ts_ns=bar_ts_ns)
        # One gate-decision row per completed 30m bar. Snapshots the internal
        # state DRIVEN BY THE MIGRATED SERVICES so v1 (mixin) vs v2 (composed
        # service) drift is caught:
        #   - open_metadata_count (PositionMetadataService store size)
        #   - SLGate regime state + long-size-mult (SLGateService)
        #   - daily-kill block decision at the strategy's daily-kill equity
        #     (DailyPnLKillService)
        try:
            dk_eq = self._daily_kill_equity()
        except Exception:
            dk_eq = float(self.cfg.initial_equity)
        self.gate_trace.append({
            "canon": str(canon),
            "bar_count_30m": int(st.bar_count_30m),
            "close": round(float(c), 8),
            "has_position": st.entry_price is not None,
            "entry_price": (round(float(st.entry_price), 8)
                            if st.entry_price is not None else None),
            "peak_price": (round(float(st.peak_price), 8)
                           if st.peak_price is not None else None),
            "open_metadata_count": int(self.open_metadata_count),
            "open_positions": int(self._count_open_positions()),
            # SLGate size-mult drives the entry-block path (SLGateService);
            # with reg_v11 OFF this is 1.0 but it still exercises the service.
            "sl_size_mult": round(float(self._sl_size_mult(canon)), 8),
            "sl_entry_blocked": bool(self._sl_entry_blocked(canon)[0]),
            "daily_kill_blocks": bool(self._daily_pnl_kill_blocks_entry(dk_eq)),
        })

    def _wrapped_open(self, canon, st, *, entry_tag, entry_price):
        _ensure_traces(self)
        orig_open(self, canon, st, entry_tag=entry_tag, entry_price=entry_price)
        self.entry_trace.append({
            "ts_ns": int(self.clock.timestamp_ns()),
            "symbol": str(canon),
            "side": "BUY",   # S5 is long-only
        })

    def _wrapped_close(self, canon, st, *, reason, exit_price):
        _ensure_traces(self)
        had_position = st.entry_price is not None
        orig_close(self, canon, st, reason=reason, exit_price=exit_price)
        if had_position:
            self.exit_trace.append({
                "ts_ns": int(self.clock.timestamp_ns()),
                "symbol": str(canon),
                "side": "SELL",   # exit of a long
            })

    monkeypatch.setattr(strategy_cls, "_process_30m_bar", _wrapped_process,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_open_position", _wrapped_open,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_close_position", _wrapped_close,
                        raising=True)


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
        dangling_policy="include",  # ETH may settle flat or open; fold uPnL
    )
    return runner.run()


def test_s5_elliot_parity(monkeypatch) -> None:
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
        "\n[S5 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S5 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S5 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S5 PARITY] exits   v1={trace_v1.exit_events}"
    )

    # Sanity: the run must be NON-TRIVIAL — at least one entry + one exit, so the
    # metadata service + order handlers + SLGate/daily-kill path are exercised.
    assert len(trace_v1.entry_events) >= 1, (
        f"expected >=1 entry; got {trace_v1.entry_events!r}")
    assert len(trace_v1.exit_events) >= 1, (
        f"expected >=1 exit; got {trace_v1.exit_events!r}")
    assert len(trace_v1.gate_decisions) > 0

    assert_ld22_equality(trace_v1, trace_v2)


def _v1_module():
    import strategies.S5.S5_ElliotV5HO_30m_Binance._elliotv5ho_30m_v1_frozen as m  # noqa: E501
    return m
