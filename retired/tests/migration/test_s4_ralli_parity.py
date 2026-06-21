"""B-007 (S4, 6th + final fleet deletion) — RalliV1 golden-parity gate (LD-22).

Proves the composed-service migration of S4 is behavior-preserving: the
pre-migration class (4-mixin inheritance — and LIKE S5, UNLIKE S6/S1V1C/S11/S1V12,
S4 ACTIVELY used SLGateMixin + DailyPnLKillMixin — frozen verbatim in
``strategies/S4/.../_ralli_v1_v1_frozen.py`` as ``RalliV1_NTStrategyV1``) and the
post-migration class (mixins removed; OrderLogService + PositionMetadataService +
SLGateService + DailyPnLKillService held by composition; ``RalliV1_NTStrategy`` in
``RalliV1_NT.py``) produce IDENTICAL traces under LD-22 strict equality.

Why ``dry_run=False``.  S4's ``dry_run``/``paper_mode`` path simulates the open
inline in per-symbol shadow state and NEVER submits an NT order — so it does not
touch the order-event handlers, the metadata service, or the fill path, i.e.
NONE of the code the migration changes. We therefore run dry_run=False +
paper_mode=False so real ``submit_order`` -> engine fill -> ``on_order_filled``
-> the composed services path is exercised on every entry and exit.

S4 is a PURE 5m signal (no aggregation) — _process_5m_bar runs the RalliV1
entry/exit decision per completed 5m bar.

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * ``_run_pg6_bootstrap`` -> no-op (HI-5 BNB preflight + NUI/PG SDK bootstrap);
    also sets self._pg = None / self._nui_client = None so the recon/health path
    + shared fill path degrade gracefully instead of AttributeError.
  * ``_run_cold_start_preload`` -> not triggered (db_path + pg_marketdata_dsn
    both empty), so no stub needed.
  * ``_nui_heartbeat`` -> no-op (NUI dashboard poll + recon recompute + health).
  * ``_write_health`` -> no-op (RC-005 heartbeat file write; on_bar calls it).
  * shared ``record_open`` / ``submit_hard_floor_stop`` / ``cancel_hard_floor_stop``
    / ``check_commission_currency_on_first_fill`` / ``notify_rejection`` -> no-op.
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces (gate_trace / entry_trace / exit_trace) are populated by
monkeypatched WRAPPERS around the UNCHANGED methods ``_process_5m_bar`` /
``_open_position`` / ``_close_position`` — identical wrappers for both versions
— and snapshot the SERVICE-DRIVEN state (SLGate regime + size-mult + entry-block,
daily-kill baseline/block + block count, metadata-store size) so a v1-vs-v2
service drift is caught.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s4_ralli_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S4.S4_RalliV1_Binance._ralli_v1_v1_frozen import (  # noqa: E501
    RalliV1_NTStrategyV1 as STRATEGY_V1,
)
from strategies.S4.S4_RalliV1_Binance import RalliV1_NT as _v2mod
from strategies.S4.S4_RalliV1_Binance._ralli_v1_v1_frozen import (  # noqa: E501
    RalliV1_NTConfig as _CfgV1,
)

STRATEGY_V2 = _v2mod.RalliV1_NTStrategy
_CfgV2 = _v2mod.RalliV1_NTConfig

CATALOG_PATH = str(Path(__file__).parent / "data" / "s4_ralli")

# S4's universe is LOGICAL symbols ("ETH" -> instrument ETHUSDT-PERP.BINANCE).
# BTC drives the SLGate observe path; ETH is the trading pair.
SYMBOLS = ("BTC", "ETH")
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_perp_binance,
    "ETH": TestInstrumentProvider.ethusdt_perp_binance,
}
# S4 subscribes 5m signal bars per pair + BTC 1h (SLGate). The harness loads
# <symbol>_5m.csv and feeds them as the bar_spec we name here; S4 dispatches on
# bar_type so the per-pair 5m signal path drives entries/exits.
BAR_SPEC = "5-MINUTE-LAST-EXTERNAL"
STARTING_BALANCE = 100_000.0


def _build_config(cfg_cls):
    return cfg_cls(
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
        # Entry thresholds left at RalliV1 defaults — the committed catalog is
        # tuned to fire a real Group-B (B1) entry + ROI exit against them
        # (generate_s4_catalog.py asserts >=1 entry + >=1 exit at build time).
        hard_floor_pct=0.0,
        nui_db_path="",
        db_path="",
        pg_marketdata_dsn="",
        preload_end_ts_ns=0,
        risk_state_persistence_enabled=False,
    )


def _install_stubs(monkeypatch, strategy_cls, module):
    """Patch the live deps + trace capture for ONE version. Applied identically
    to v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. PG-6 SDK bootstrap (BNB preflight + NUI + PG writer) -> no-op. The real
    #    bootstrap sets self._pg / self._nui_client via init_nui_and_pg; with it
    #    stubbed we set them to None so the shared finalize_entry / fill path and
    #    the recon/health path degrade gracefully instead of AttributeError.
    def _stub_pg6(self):
        self._pg = None
        self._nui_client = None
    monkeypatch.setattr(strategy_cls, "_run_pg6_bootstrap", _stub_pg6,
                        raising=True)
    # 2. NUI heartbeat -> no-op (recon recompute + health + _nui_client poll).
    monkeypatch.setattr(strategy_cls, "_nui_heartbeat",
                        lambda self, *_a, **_k: None, raising=True)
    # 2b. RC-005 health write -> no-op. on_bar calls _write_health(recompute=False)
    #     which touches the heartbeat file + cached recon; not part of the
    #     migrated surface, identical for both versions, so silence it.
    monkeypatch.setattr(strategy_cls, "_write_health",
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

    orig_process = strategy_cls._process_5m_bar
    orig_open = strategy_cls._open_position
    orig_close = strategy_cls._close_position

    def _wrapped_process(self, canon, st, o, h, l, c, v, *, bar_ts_ns=0):
        _ensure_traces(self)
        orig_process(self, canon, st, o, h, l, c, v, bar_ts_ns=bar_ts_ns)
        # One gate-decision row per completed 5m bar. Snapshots the internal
        # state DRIVEN BY THE MIGRATED SERVICES so v1 (mixin) vs v2 (composed
        # service) drift is caught:
        #   - open_metadata_count (PositionMetadataService store size)
        #   - SLGate regime size-mult + entry-block decision (SLGateService)
        #   - daily-kill block decision at the strategy's daily-kill equity
        #     (DailyPnLKillService)
        try:
            dk_eq = self._daily_kill_equity()
        except Exception:
            dk_eq = float(self.cfg.initial_equity)
        self.gate_trace.append({
            "canon": str(canon),
            "bar_count_5m": int(st.bar_count_5m),
            "close": round(float(c), 8),
            "has_position": st.entry_price is not None,
            "entry_price": (round(float(st.entry_price), 8)
                            if st.entry_price is not None else None),
            "open_metadata_count": int(self.open_metadata_count),
            "open_positions": int(self._count_open_positions()),
            # SLGate size-mult drives the entry-block path (SLGateService);
            # with reg_v11 OFF this is 1.0 but it still exercises the service.
            "sl_size_mult": round(float(self._sl_size_mult(canon)), 8),
            "sl_entry_blocked": bool(self._sl_entry_blocked(canon)[0]),
            "daily_kill_blocks": bool(self._daily_pnl_kill_blocks_entry(dk_eq)),
            # DailyPnLKillService baseline (read via the _today_baseline_equity
            # shim on v2 / the mixin attr on v1) — proves the service holds the
            # same anchor as the mixin did.
            "daily_baseline": (round(float(self._today_baseline_equity), 6)
                               if self._today_baseline_equity is not None
                               else None),
        })

    def _wrapped_open(self, canon, st, *, entry_tag, entry_price):
        _ensure_traces(self)
        orig_open(self, canon, st, entry_tag=entry_tag, entry_price=entry_price)
        self.entry_trace.append({
            "ts_ns": int(self.clock.timestamp_ns()),
            "symbol": str(canon),
            "side": "BUY",   # S4 is long-only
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

    monkeypatch.setattr(strategy_cls, "_process_5m_bar", _wrapped_process,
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


def test_s4_ralli_parity(monkeypatch) -> None:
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
        "\n[S4 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S4 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S4 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S4 PARITY] exits   v1={trace_v1.exit_events}"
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
    import strategies.S4.S4_RalliV1_Binance._ralli_v1_v1_frozen as m  # noqa: E501
    return m
