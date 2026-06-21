"""B-007 (S8, 8th fleet deletion) — ElliotV5HO_5m golden-parity gate (LD-22).

Proves the composed-service migration of S8 is behavior-preserving: the
pre-migration class (4-mixin inheritance — and LIKE S5/S3, UNLIKE S6/S1V1C/S11,
S8 ACTIVELY used SLGateMixin + DailyPnLKillMixin — frozen verbatim in
``strategies/S8/.../_elliotv5ho_5m_v1_frozen.py`` as ``ElliotV5HO_NTV1``) and the
post-migration class (mixins removed; OrderLogService + PositionMetadataService
+ SLGateService + DailyPnLKillService held by composition; ``ElliotV5HO_NT`` in
``ElliotV5HO_5m_NT.py``) produce IDENTICAL traces under LD-22 strict equality.

S8 is a PURE 5m strategy (like S4/S5's single bar stream, unlike S3's two
timeframes): on_bar dispatches straight to ``_process_5m`` per completed 5m bar.
The BTC-1h branch is subscribed ONLY when g1/reg_v11 are enabled — both OFF in
this parity config — so a single ``<symbol>_5m.csv`` stream at 5-MINUTE drives
the whole path and the base ParityRunner is used unchanged.

Why no dry_run flag.  S8 has NO dry_run/paper inline-open path — every entry
goes through ``_open_position`` -> ``submit_order`` -> engine fill ->
``on_order_filled`` -> the composed services. So a plain run already exercises
the migrated path; we only stub the live deps below.

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * strategy-module ``assert_bnb_burn_disabled`` / ``init_nui_and_pg`` /
    ``register_force_exit_callback`` -> no-op (on_start calls them directly).
    init stub sets self._pg = None / self._nui_client = None so the shared
    fill path + heartbeat degrade gracefully instead of AttributeError.
  * ``_nui_heartbeat`` -> no-op (NUI dashboard poll).
  * shared ``record_open`` / ``submit_hard_floor_stop`` / ``cancel_hard_floor_stop``
    / ``check_commission_currency_on_first_fill`` / ``notify_rejection`` -> no-op.
  * ``db_path`` + ``preload_end_ts_ns`` are empty/0 in the config so neither the
    first-bar-ts load nor the DB preload runs (no stub needed).
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces (gate_trace / entry_trace / exit_trace) are populated by monkeypatched
WRAPPERS around the UNCHANGED methods ``_process_5m`` / ``_open_position`` /
``_close_position`` — identical wrappers for both versions — and snapshot the
SERVICE-DRIVEN state (SLGate size-mult + entry-block (SLGateService), daily-kill
block (DailyPnLKillService), metadata-store size (PositionMetadataService),
open-position count) so a v1-vs-v2 service drift is caught.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s8_elliot_5m_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S8.S8_ElliotV5HO_5m_Binance._elliotv5ho_5m_v1_frozen import (  # noqa: E501
    ElliotV5HO_NTV1 as STRATEGY_V1,
)
from strategies.S8.S8_ElliotV5HO_5m_Binance import ElliotV5HO_5m_NT as _v2mod
from strategies.S8.S8_ElliotV5HO_5m_Binance._elliotv5ho_5m_v1_frozen import (  # noqa: E501
    ElliotV5HOConfig as _CfgV1,
)

STRATEGY_V2 = _v2mod.ElliotV5HO_NT
_CfgV2 = _v2mod.ElliotV5HOConfig

CATALOG_PATH = str(Path(__file__).parent / "data" / "s8_elliot")

# S8's universe is LOGICAL symbols ("ETH" -> instrument ETHUSDT-PERP.BINANCE).
# BTC is loaded for symmetry but only consumed when g1/reg_v11 are on (OFF here).
SYMBOLS = ("BTC", "ETH")
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_perp_binance,
    "ETH": TestInstrumentProvider.ethusdt_perp_binance,
}
# S8 subscribes 5m signal bars per pair. The harness loads <symbol>_5m.csv and
# feeds them as this bar_spec, driving the 5m signal path with 5-MINUTE bars.
BAR_SPEC = "5-MINUTE-LAST-EXTERNAL"
STARTING_BALANCE = 100_000.0


def _build_config(cfg_cls):
    return cfg_cls(
        universe=SYMBOLS,
        venue="BINANCE",
        dry_run=False,
        initial_equity=STARTING_BALANCE,
        max_open_trades=10,
        # Low startup gate so an entry can fire within the catalog window.
        startup_bars=79,
        # Every SLGate / port-level gate OFF (default) so on_bar is deterministic
        # and the SLGate path returns size_mult=1.0 (not blocked). reg_v11 OFF.
        g1_enabled=False,
        g9_enabled=False,
        g7_volume_sort=False,
        rc1_enabled=False,
        g2_enabled=False,
        g9_liq_enabled=False,
        reg_v11_enabled=False,
        g2_ho_enabled=False,
        s13_enabled=False,
        s14_enabled=False,
        vscore_enabled=False,
        gamma_enabled=False,
        daily_kill_threshold=0.08,
        # Entry sig1: close < ema_buy*low_offset AND ewo > ewo_high AND rsi < rsi_buy.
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
    """Patch live deps + trace capture for ONE version. Applied identically to
    v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. on_start live-dep calls (bound into the strategy module namespace by
    #    `from ... import`). init_nui_and_pg must set self._pg / self._nui_client
    #    so the shared fill path reads them as None instead of AttributeError.
    monkeypatch.setattr(module, "assert_bnb_burn_disabled",
                        lambda *a, **k: None, raising=True)

    def _stub_init_nui(strategy, *a, **k):
        strategy._pg = None
        strategy._nui_client = None
    monkeypatch.setattr(module, "init_nui_and_pg", _stub_init_nui, raising=True)
    monkeypatch.setattr(module, "register_force_exit_callback",
                        lambda *a, **k: None, raising=True)
    # 2. NUI heartbeat -> no-op.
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
    monkeypatch.setattr("strategies._binance_error_classifier.notify_rejection",
                        lambda *a, **k: None, raising=True)

    # 4. Trace capture — wrap UNCHANGED methods, identical for both versions.
    def _ensure_traces(self):
        if not hasattr(self, "gate_trace"):
            self.gate_trace = []
            self.entry_trace = []
            self.exit_trace = []

    orig_process = strategy_cls._process_5m
    orig_open = strategy_cls._open_position
    orig_close = strategy_cls._close_position

    def _wrapped_process(self, canon, bar):
        _ensure_traces(self)
        orig_process(self, canon, bar)
        # One gate-decision row per processed 5m bar. Snapshots state DRIVEN BY
        # THE MIGRATED SERVICES so v1 (mixin) vs v2 (composed service) drift is
        # caught.
        st = self._st.get(canon)
        eq = getattr(self, "_equity_snap", float(self.cfg.initial_equity))
        self.gate_trace.append({
            "canon": str(canon),
            "bar_count": int(st.bar_count) if st is not None else -1,
            "close": round(float(bar.close), 8),
            "has_position": canon in self._positions,
            "entry_price": (round(float(self._positions[canon]), 8)
                            if canon in self._positions else None),
            "open_metadata_count": int(self.open_metadata_count),
            "open_positions": int(self._count_open_positions()),
            # SLGate size-mult + entry-block drive the entry path (SLGateService);
            # with the gates OFF this is 1.0 / False but still exercises it.
            "sl_size_mult": round(float(self._sl_size_mult(canon)), 8),
            "sl_entry_blocked": bool(self._sl_entry_blocked(canon)[0]),
            "daily_kill_blocks": bool(self._daily_pnl_kill_blocks_entry(eq)),
        })

    def _wrapped_open(self, canon, bar):
        _ensure_traces(self)
        before = canon in self._positions
        orig_open(self, canon, bar)
        # Record one entry only when this call actually registered a new local
        # position (mirrors S8's own _positions bookkeeping).
        if not before and canon in self._positions:
            self.entry_trace.append({
                "ts_ns": int(self.clock.timestamp_ns()),
                "symbol": str(canon),
                "side": "BUY",   # S8 is long-only
            })

    def _wrapped_close(self, canon, bar, reason=""):
        _ensure_traces(self)
        had_position = canon in self._positions
        orig_close(self, canon, bar, reason)
        if had_position:
            self.exit_trace.append({
                "ts_ns": int(self.clock.timestamp_ns()),
                "symbol": str(canon),
                "side": "SELL",   # exit of a long
            })

    monkeypatch.setattr(strategy_cls, "_process_5m", _wrapped_process,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_open_position", _wrapped_open,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_close_position", _wrapped_close,
                        raising=True)


def _run_capture(monkeypatch, strategy_cls, cfg_cls, module):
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


def _v1_module():
    import strategies.S8.S8_ElliotV5HO_5m_Binance._elliotv5ho_5m_v1_frozen as m
    return m


def test_s8_elliot_5m_parity(monkeypatch) -> None:
    """v1 (4-mixin) vs v2 (composed-service) LD-22 strict parity."""
    import _pytest.monkeypatch as _mp

    mp_v1 = _mp.MonkeyPatch()
    try:
        trace_v1 = _run_capture(mp_v1, STRATEGY_V1, _CfgV1, _v1_module())
    finally:
        mp_v1.undo()

    mp_v2 = _mp.MonkeyPatch()
    try:
        trace_v2 = _run_capture(mp_v2, STRATEGY_V2, _CfgV2, _v2mod)
    finally:
        mp_v2.undo()

    print(
        "\n[S8 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S8 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S8 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S8 PARITY] exits   v1={trace_v1.exit_events}"
    )

    # Sanity: the run must be NON-TRIVIAL — at least one entry + one exit, so the
    # metadata service + order handlers + SLGate/daily-kill path are exercised.
    assert len(trace_v1.entry_events) >= 1, (
        f"expected >=1 entry; got {trace_v1.entry_events!r}")
    assert len(trace_v1.exit_events) >= 1, (
        f"expected >=1 exit; got {trace_v1.exit_events!r}")
    assert len(trace_v1.gate_decisions) > 0

    assert_ld22_equality(trace_v1, trace_v2)


def test_s8_daily_kill_threshold_ld_rd2_intentional_divergence() -> None:
    """LD-RD-2 'fix + record'.

    The S8 migration INTENTIONALLY changes the daily-kill threshold SOURCE.
    v1 (frozen, 4-mixin) NEVER assigned ``self.daily_kill_threshold`` from config,
    so its daily-loss kill switch hard-used the ``DailyPnLKillMixin`` class default
    0.08 — ``config.daily_kill_threshold`` was DEAD in v1 (identical to the S3
    HIGH-1 finding). v2 constructs
    ``DailyPnLKillService(threshold=config.daily_kill_threshold)`` and RESPECTS the
    config (corrects the latent bug). The trace-parity test above runs at the
    deployed 0.08, where v1 == v2 (so the structural rebase is proven faithful at
    the deployed config). This test RECORDS the divergence at a NON-default
    threshold so it is asserted intentionally, not masked by the 0.08 coincidence.
    """
    import datetime as _dt
    import inspect

    from strategies.shared.daily_pnl_kill_mixin import DailyPnLKillMixin
    from strategies.shared.services.daily_pnl_kill_service import DailyPnLKillService

    NON_DEFAULT = 0.15

    # v1 IGNORES config: inherits the mixin class default 0.08 and never wires config.
    assert DailyPnLKillMixin.daily_kill_threshold == 0.08
    assert "self.daily_kill_threshold =" not in inspect.getsource(STRATEGY_V1), (
        "v1 (frozen) must NOT assign the threshold from config — that is the "
        "pre-migration behavior this test pins."
    )
    # v2 RESPECTS config: constructs the service from config.daily_kill_threshold.
    assert (
        "DailyPnLKillService(threshold=config.daily_kill_threshold)"
        in inspect.getsource(STRATEGY_V2)
    ), "v2 must wire the daily-kill threshold from config (LD-RD-2 intentional fix)."

    # Behavioral proof of the divergence at a NON-default threshold: at a -12%
    # drawdown, v1's effective 0.08 threshold blocks entries while v2's 0.15 does
    # not. (At the deployed 0.08 they coincide — that is the trace-parity case.)
    now = _dt.datetime(2026, 1, 1, tzinfo=_dt.timezone.utc)
    v1_kill = DailyPnLKillService(threshold=0.08)        # v1's effective (config-ignored) value
    v2_kill = DailyPnLKillService(threshold=NON_DEFAULT)  # v2's effective (config) value
    for k in (v1_kill, v2_kill):
        k.reset_baseline(100_000.0, now)
    equity_at_minus_12pct = 88_000.0
    assert v1_kill.blocks_entry(equity_at_minus_12pct) is True   # v1 (0.08) blocks
    assert v2_kill.blocks_entry(equity_at_minus_12pct) is False  # v2 (0.15) does not
