"""B-006 (M5 first deletion) — S6 AdaptiveTrendV11 golden-parity gate (LD-22).

Proves the composed-service migration of S6 is behavior-preserving: the
pre-migration class (4-mixin inheritance, frozen verbatim in
``strategies/S6/.../_adaptive_trend_v11_v1_frozen.py`` as
``AdaptiveTrendV11_NTStrategyV1``) and the post-migration class (mixins removed;
OrderLogService + PositionMetadataService held by composition;
``AdaptiveTrendV11_NTStrategy`` in ``AdaptiveTrendV11_NT.py``) produce
IDENTICAL traces under LD-22 strict equality:

  * per-bar gate decisions match 100%
  * every entry / exit (ts, symbol, side) matches
  * realised + unrealised PnL + equity within 1 bp

Why ``dry_run=False``.  S6's ``dry_run=True`` path simulates fills inline in a
private ``_open_positions`` dict and NEVER submits an NT order — so it does not
touch the metadata service, the order-event handlers, or on_save/on_load
metadata, i.e. NONE of the code the migration changes.  A dry-run parity test
would be vacuous.  We therefore run ``dry_run=False`` so real ``submit_order``
-> engine fill -> ``on_order_filled`` -> the composed services path is exercised
on every entry and exit.  (The spec's "dry_run=True" instruction conflicts with
its "exercise the metadata service / non-trivial traces" instruction for S6;
exercising the migrated code is the binding intent of an LD-22 migration gate.)

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * ``_calibrate`` -> inject a fixed MonthPlan (PG-backed in production).
  * ``_load_historical_data`` / ``_load_all_history_for_calibration`` /
    ``_load_mcap`` -> no-op (PG/`/app/sdk`).
  * ``_init_nui`` / ``_init_pg`` -> no-op (NUI dashboard / PG trade writer).
  * shared ``record_open`` / ``submit_hard_floor_stop`` /
    ``cancel_hard_floor_stop`` / ``check_commission_currency_on_first_fill`` /
    ``notify_rejection`` -> no-op (PG INSERT / venue stop order / classifier).
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces themselves (gate_trace / entry_trace / exit_trace) are populated by
monkeypatched WRAPPERS around the UNCHANGED methods ``on_bar`` / ``_submit_entry``
/ ``_submit_exit`` — identical wrappers for both versions — so the harness's
``ParityRunner`` can read them without editing the strategy.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s6_at_v11_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S6.S6_AdaptiveTrend_V11_HO_Binance._adaptive_trend_v11_v1_frozen import (  # noqa: E501
    AdaptiveTrendV11_NTStrategyV1 as STRATEGY_V1,
)
from strategies.S6.S6_AdaptiveTrend_V11_HO_Binance import AdaptiveTrendV11_NT as _v2mod
from strategies.S6.S6_AdaptiveTrend_V11_HO_Binance._adaptive_trend_v11_v1_frozen import (  # noqa: E501
    AdaptiveTrendV11_NTConfig as _CfgV1,
    MonthPlan as _MonthPlanV1,
)

STRATEGY_V2 = _v2mod.AdaptiveTrendV11_NTStrategy
_CfgV2 = _v2mod.AdaptiveTrendV11_NTConfig
_MonthPlanV2 = _v2mod.MonthPlan

CATALOG_PATH = str(Path(__file__).parent / "data" / "s6_at_v11")

# S6's universe is LOGICAL symbols ("BTC" -> instrument BTCUSDT-PERP.BINANCE).
# Register the harness symbol keys under those logical names so the CSV
# filenames (BTC_5m.csv / ETH_5m.csv), the instrument factories, and
# config.universe all agree (the ParityRunner universe-consistency check
# requires symbols == config.universe).
SYMBOLS = ("BTC", "ETH")
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_perp_binance,
    "ETH": TestInstrumentProvider.ethusdt_perp_binance,
}
BAR_SPEC = "6-HOUR-LAST-EXTERNAL"
STARTING_BALANCE = 400.0

# Injected deterministic plan: ETH long, regime State A (long_mult 1.0). theta
# low + L=5 so the catalog's ~1.5%/bar climb fires the momentum gate; alpha=2.5
# ATR trailing stop -> the crash fires the exit. (sym, theta, alpha, L, is_sharpe)
_LONG_PLAN_ENTRY = ("ETH", 0.02, 2.5, 5, 2.0)
_PLAN_MONTH = "2024-01"


def _build_config(cfg_cls):
    return cfg_cls(
        strategy_id="S6-PARITY-001",
        order_id_tag="S6PARITY",
        universe=SYMBOLS,
        venue="binance",
        timeframe="6h",
        dry_run=False,            # exercise the live order path (see module doc)
        initial_equity=STARTING_BALANCE,
        # Turn off every live-side knob so on_start/on_bar stay deterministic.
        mark_price_enabled=False,
        leverage_enabled=False,
        margin_buffer_pct=0.0,
        risk_state_persistence_enabled=False,
        pg_nt_position_id_enabled=False,
        hard_floor_pct=0.0,       # belt + suspenders (stop submit is also stubbed)
        nui_db_path="",
        max_long_trades=10,
        max_short_trades=5,
    )


def _make_plan(month_plan_cls):
    return month_plan_cls(
        long_plan=[_LONG_PLAN_ENTRY],
        short_plan=[],
        w_long=0.70,
        w_short=0.0,
        regime_state="A",
        long_mult=1.0,
        short_mult=1.0,
    )


def _install_stubs(monkeypatch, strategy_cls, module, month_plan_cls):
    """Patch the live deps + trace capture for ONE version. Applied identically
    to v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. Calibration -> fixed plan (idempotent: set the month once, never reset
    #    _entered_this_month on a repeat BTC-bar recalibration trigger).
    def _stub_calibrate(self, bar_ts):
        if getattr(self, "_current_month", "") != _PLAN_MONTH:
            self._current_month = _PLAN_MONTH
            self._entered_this_month = set()
        self._current_plan = _make_plan(month_plan_cls)

    monkeypatch.setattr(strategy_cls, "_calibrate", _stub_calibrate, raising=True)

    # 2. PG / SDK history loaders + dashboard + PG writer -> no-op.
    monkeypatch.setattr(strategy_cls, "_load_historical_data",
                        lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_load_all_history_for_calibration",
                        lambda self, bar_ts: {}, raising=True)
    monkeypatch.setattr(strategy_cls, "_load_mcap",
                        lambda self, bar_ts: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_init_nui", lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_init_pg", lambda self: None, raising=True)

    # 3. Shared side-effect deps reachable from the live fill path -> no-op.
    monkeypatch.setattr("strategies.shared.entry_finalize.record_open",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.entry_finalize.submit_hard_floor_stop",
                        lambda *a, **k: None, raising=True)
    monkeypatch.setattr("strategies.shared.fill_handlers.check_commission_currency_on_first_fill",  # noqa: E501
                        lambda *a, **k: None, raising=True)
    # record_open / cancel_hard_floor_stop are also bound into the strategy
    # module's own namespace (direct `from ... import`).
    monkeypatch.setattr(module, "record_open", lambda *a, **k: None, raising=True)
    monkeypatch.setattr(module, "cancel_hard_floor_stop",
                        lambda *a, **k: None, raising=True)

    # 4. Trace capture — wrap UNCHANGED methods, identical for both versions.
    #    Init the three trace lists lazily on first use.
    def _ensure_traces(self):
        if not hasattr(self, "gate_trace"):
            self.gate_trace = []
            self.entry_trace = []
            self.exit_trace = []

    orig_on_bar = strategy_cls.on_bar
    orig_submit_entry = strategy_cls._submit_entry
    orig_submit_exit = strategy_cls._submit_exit

    def _wrapped_on_bar(self, bar):
        _ensure_traces(self)
        orig_on_bar(self, bar)
        # One deterministic gate-decision row per processed bar. Beyond the
        # gate-visible state, this snapshots the internal state DRIVEN BY THE
        # MIGRATED SERVICES so v1 (mixin) vs v2 (composed service) drift is
        # caught: open_metadata_count (PositionMetadataService store size),
        # _equity (updated on the exit path via detach_metadata + _calc_pnl),
        # and the live metadata fields of every open position read via the
        # service's iter_open_positions() (exercises get_metadata's live-ref
        # contract, H2). A regression in attach/detach/get/iter on the v2
        # service path makes one of these fields diverge from v1.
        sym = self._sym_from_bar(bar)
        plan = self._current_plan
        # Snapshot open-position metadata via the service surface (sorted for
        # determinism). Round floats so float repr noise can't cause spurious
        # drift between two legitimately-equal runs.
        # NOTE: deliberately EXCLUDE pos.id.value — the HEDGING PositionId is
        # minted from wall-clock (_next_hedging_position_id uses time.time_ns())
        # so it legitimately differs between the two runs and is NOT behavioral.
        # We key by the position's instrument symbol instead and compare only
        # the metadata VALUES the service is responsible for preserving.
        meta_rows = []
        try:
            for pos, meta in self.iter_open_positions():
                key = str(pos.instrument_id.symbol.value)
                if meta is None:
                    meta_rows.append((key, None))
                else:
                    meta_rows.append((
                        key,
                        (str(meta.direction),
                         round(float(meta.entry_price), 6),
                         round(float(meta.entry_qty), 6),
                         round(float(meta.stop_level), 6),
                         int(meta.bars_held)),
                    ))
        except Exception as exc:  # pragma: no cover - surfaced as drift
            meta_rows = [("__iter_error__", str(exc))]
        meta_rows.sort(key=lambda r: r[0])
        self.gate_trace.append({
            "bar_ts_ns": int(bar.ts_event),
            "symbol": str(sym or ""),
            "has_plan": plan is not None,
            "regime_state": (plan.regime_state if plan is not None else ""),
            "long_mult": (float(plan.long_mult) if plan is not None else 0.0),
            "halted": bool(self._halted),
            "open_count": int(self._get_open_count()),
            "open_metadata_count": int(self.open_metadata_count),
            "equity": round(float(self._equity), 6),
            "last_exit_syms": sorted(self._last_exit.keys()),
            "entered_this_month": sorted(self._entered_this_month),
            "open_meta": tuple(meta_rows),
        })

    def _wrapped_submit_entry(self, sym, direction, entry_price, initial_stop,
                              weight, plan_entry, bar_ts):
        _ensure_traces(self)
        before = set(self._instrument_ids)  # noqa: F841 (kept for symmetry)
        orig_submit_entry(self, sym, direction, entry_price, initial_stop,
                          weight, plan_entry, bar_ts)
        self.entry_trace.append({
            "ts_ns": int(bar_ts.value),
            "symbol": str(sym),
            "side": "BUY" if direction == "long" else "SELL",
        })

    def _wrapped_submit_exit(self, sym, exit_price, bar_ts, reason,
                             qty_override=None):
        _ensure_traces(self)
        result = orig_submit_exit(self, sym, exit_price, bar_ts, reason,
                                  qty_override=qty_override)
        if result:
            # Resolve the side from metadata/open-position direction at exit.
            meta = self._get_sym_metadata(sym)
            direction = getattr(meta, "direction", "long") if meta is not None else "long"
            self.exit_trace.append({
                "ts_ns": int(bar_ts.value),
                "symbol": str(sym),
                # exit order side is the opposite of the position side
                "side": "SELL" if direction == "long" else "BUY",
            })
        return result

    monkeypatch.setattr(strategy_cls, "on_bar", _wrapped_on_bar, raising=True)
    monkeypatch.setattr(strategy_cls, "_submit_entry", _wrapped_submit_entry,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_submit_exit", _wrapped_submit_exit,
                        raising=True)


def _run(monkeypatch, strategy_cls, cfg_cls, module, month_plan_cls):
    _install_stubs(monkeypatch, strategy_cls, module, month_plan_cls)
    runner = ParityRunner(
        strategy_cls,
        strategy_config=_build_config(cfg_cls),
        catalog_dir=CATALOG_PATH,
        symbols=SYMBOLS,
        instrument_factories=INSTRUMENT_FACTORIES,
        bar_spec=BAR_SPEC,
        starting_balance_usdt=STARTING_BALANCE,
        dangling_policy="include",  # ETH may settle flat; fold uPnL if open
    )
    return runner.run()


def test_s6_at_v11_parity(monkeypatch) -> None:
    """v1 (4-mixin) vs v2 (composed-service) LD-22 strict parity."""
    import _pytest.monkeypatch as _mp

    mp_v1 = _mp.MonkeyPatch()
    try:
        trace_v1 = _run(mp_v1, STRATEGY_V1, _CfgV1,
                        _v1_module(), _MonthPlanV1)
    finally:
        mp_v1.undo()

    mp_v2 = _mp.MonkeyPatch()
    try:
        trace_v2 = _run(mp_v2, STRATEGY_V2, _CfgV2, _v2mod, _MonthPlanV2)
    finally:
        mp_v2.undo()

    print(
        "\n[S6 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S6 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S6 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S6 PARITY] exits   v1={trace_v1.exit_events}"
    )

    # Sanity: the run must be NON-TRIVIAL — at least one entry + one exit, so the
    # metadata service + order handlers are genuinely exercised.
    assert len(trace_v1.entry_events) >= 1, (
        f"expected >=1 entry; got {trace_v1.entry_events!r}")
    assert len(trace_v1.exit_events) >= 1, (
        f"expected >=1 exit; got {trace_v1.exit_events!r}")
    assert len(trace_v1.gate_decisions) > 0

    assert_ld22_equality(trace_v1, trace_v2)


def _v1_module():
    import strategies.S6.S6_AdaptiveTrend_V11_HO_Binance._adaptive_trend_v11_v1_frozen as m  # noqa: E501
    return m
