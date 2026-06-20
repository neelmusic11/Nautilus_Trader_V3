"""B-007 (5th deletion) — S1V12 VisionDonchianV1_2 golden-parity gate (LD-22).

Proves the composed-service migration of S1V12 (the bidirectional sibling of
S1V1C, alias ``s1-vd-v12-bidir``) is behavior-preserving: the pre-migration
class (4-mixin inheritance, frozen verbatim in
``strategies/S1/.../_visiondonchian_v1_2_v1_frozen.py`` as
``VisionDonchianV1_2_NTStrategyV1``) and the post-migration class (mixins
removed; OrderLogService + PositionMetadataService held by composition;
``VisionDonchianV1_2_NTStrategy`` in ``VisionDonchianV1_2_NT.py``) produce
IDENTICAL traces under LD-22 strict equality:

  * per-bar gate decisions match 100%
  * every entry / exit (ts, symbol, side) matches
  * realised + unrealised PnL + equity within 1 bp

Why ``dry_run=False``.  S1V12's ``dry_run=True`` path simulates fills inline in a
private ``_open_positions`` dict and NEVER submits an NT order — so it does not
touch the metadata service, the order-event handlers, or on_save/on_load
metadata, i.e. NONE of the code the migration changes.  A dry-run parity test
would be vacuous.  We therefore run ``dry_run=False`` so real ``submit_order``
-> engine fill -> ``on_order_filled`` / ``on_position_opened`` -> the composed
services path is exercised on every entry and exit.

S1V12-SPECIFIC: S1V12 is bidirectional (long in bull regimes A/B; short in bear
regimes C/D). The migrated surface — OrderLogService, PositionMetadataService,
and the 16 order-event handlers (the H1 thin re-adds + the H5 ``on_order_denied``
no-super asymmetry) — is DIRECTION-AGNOSTIC: both the long and the short entry
paths funnel through the same ``submit_order`` -> fill -> ``on_position_opened`` /
``_exit_position`` machinery the migration touched. This gate forces a fixed BULL
regime (``fixed_regime_state="A"``, ``fixed_regime_leverage=3.0``) so the run is
deterministic and exercises the long leg end-to-end; the short overlay (cold
pair-EMA mute, missing native stops, funding counter) is PRESERVED byte-identical
by the migration and is left to the dedicated short-leg backtests, not
re-validated here. The shared order/metadata machinery proven on the long leg is
the same code the short leg uses.

Like S1V1C, S1V12's LIVE exit path routes the close through
``self._nui_client.close_position(pos_id, ...)`` (the WS-2.1 log-truth gate).
With ``_nui_client=None`` the gate would reject every exit (``close_ok=False``)
and no exit order would ever fire. We therefore install a SMALL stub NUI client
(applied EQUALLY to v1 and v2) whose ``close_position`` looks up the NT position
by id and calls ``strategy.close_position(position)`` (the NT-core reduce helper
that fires ``on_position_closed``). This faithfully preserves the live exit
semantics WITHOUT any scaffolding in the strategy files.

LIVE-DEP STUBS (applied EQUALLY to v1 and v2 — the comparison stays fair):
  * ``_init_nui`` -> installs the close-submitting stub client (above).
  * ``_init_pg`` -> no-op (PG trade writer).
  * ``_load_historical_data`` / ``_load_funding_rates`` -> no-op (PG marketdata).
  * ``_discover_universe_from_db`` -> returns the catalog universe.
  * ``_filter_universe_by_history`` -> identity (RC1 PG query).
  * ``_apply_regime_leverage_all`` -> no-op (Binance REST leverage).
  * module ``_read_binance_credentials`` -> ("","","") so leverage config skips.
  * shared ``record_open`` -> no-op (PG INSERT).
  * ``_binance_error_classifier.notify_rejection`` -> no-op (classifier).
None of the strategy source files carry any test scaffolding (spec rule); all
stubbing + trace capture is done here by monkeypatch.

The traces themselves are populated by monkeypatched WRAPPERS around the
UNCHANGED methods ``on_bar`` / ``_enter_long`` / ``_enter_short`` /
``_exit_position`` — identical wrappers for both versions — so the harness's
``ParityRunner`` can read them without editing the strategy.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work \
    -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_s1_vd_v12_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from nautilus_trader.test_kit.providers import TestInstrumentProvider

from tests.migration._parity_harness import ParityRunner, assert_ld22_equality

# ── v1 (frozen, 4-mixin) and v2 (composed-service) under test ───────────────
from strategies.S1.S1_VisionDonchian_Binance._visiondonchian_v1_2_v1_frozen import (  # noqa: E501
    VisionDonchianV1_2_NTStrategyV1 as STRATEGY_V1,
)
from strategies.S1.S1_VisionDonchian_Binance import VisionDonchianV1_2_NT as _v2mod
from strategies.S1.S1_VisionDonchian_Binance._visiondonchian_v1_2_v1_frozen import (  # noqa: E501
    VisionDonchianV1_2_NTConfig as _CfgV1,
)

STRATEGY_V2 = _v2mod.VisionDonchianV1_2_NTStrategy
_CfgV2 = _v2mod.VisionDonchianV1_2_NTConfig

CATALOG_PATH = str(Path(__file__).parent / "data" / "s1_vd_v12")

# S1V12's universe is LOGICAL symbols ("BTC" -> instrument BTCUSDT-PERP.BINANCE).
SYMBOLS = ("BTC", "ETH")
INSTRUMENT_FACTORIES = {
    "BTC": TestInstrumentProvider.btcusdt_perp_binance,
    "ETH": TestInstrumentProvider.ethusdt_perp_binance,
}
BAR_SPEC = "1-HOUR-LAST-EXTERNAL"
STARTING_BALANCE = 1000.0


def _build_config(cfg_cls):
    return cfg_cls(
        strategy_id="S1V12-PARITY-001",
        order_id_tag="S1V12PAR",
        universe=SYMBOLS,
        venue="binance",
        timeframe="1h",
        dry_run=False,            # exercise the live order path (see module doc)
        initial_equity=STARTING_BALANCE,
        # Shrink the Donchian + ATR windows so the small catalog fires a real
        # entry + exit. Same signal math, smaller windows. NOTE: S1V12's
        # _compute_donchian_full sizes its window as max(donchian_n,
        # short_donchian_n), so short_donchian_n MUST also be shrunk or dc_high
        # is None forever (1200-bar window) and no long entry can fire.
        donchian_n=5,
        short_donchian_n=5,
        atr_len=3,
        stoploss=0.20,
        atr_mult=3.5,
        # Force a deterministic BULL regime so the long leg fires without an
        # SMA-window warmup race (and without the short overlay engaging).
        fixed_regime_state="A",
        fixed_regime_leverage=3.0,
        min_history_months=0,     # disable RC1 history filter (PG query)
        g9_mode="none",           # disable G9 volume universe gate
        g7_volume_sort=False,     # immediate entry (no deferred buffer)
        # Turn off every live-side knob so on_start/on_bar stay deterministic.
        mark_price_enabled=False,
        leverage_enabled=False,
        risk_state_persistence_enabled=False,
        pg_nt_position_id_enabled=False,
        nui_db_path="",
        max_open_trades=10,
    )


class _CloseSubmittingNUIClient:
    """Minimal stand-in for the NautilusUIClient used ONLY in this parity test.

    S1V12's live ``_exit_position`` routes the close through
    ``self._nui_client.close_position(str(nt_position.id), ...)`` (the WS-2.1
    log-truth gate). Here we emulate the *admitted* path: find the open NT
    position by id in the strategy's cache and call
    ``strategy.close_position(position)`` (NT-core's reduce helper) so the
    BacktestEngine fires ``on_position_closed`` synchronously — exactly the live
    control flow, minus the PG/venue round-trip. Returns True (gate admitted).
    Applied identically to v1 and v2.
    """

    def __init__(self, strategy) -> None:
        self._s = strategy

    def close_position(self, position_id_str, order_type="market",
                       limit_price=None, reduce_only=True) -> bool:
        for pos in self._s.cache.positions_open(strategy_id=self._s.id):
            if str(pos.id) == str(position_id_str):
                self._s.close_position(pos)
                return True
        return False

    def close_all_positions(self, *a, **k) -> int:
        n = 0
        for pos in list(self._s.cache.positions_open(strategy_id=self._s.id)):
            self._s.close_position(pos)
            n += 1
        return n

    # No-op surface for the rest of the client API touched during on_start /
    # heartbeat / reporting.
    def register(self, *a, **k) -> None:
        return None

    def unregister(self, *a, **k) -> None:
        return None

    def log(self, *a, **k) -> None:
        return None

    def poll(self, *a, **k) -> None:
        return None

    def queue_notification(self, *a, **k) -> None:
        return None

    def report_open_trade(self, *a, **k) -> None:
        return None

    def report_closed_trade(self, *a, **k) -> None:
        return None

    def set_config(self, *a, **k) -> None:
        return None

    def set_metadata(self, *a, **k) -> None:
        return None

    def set_command_callback(self, *a, **k) -> None:
        return None


def _install_stubs(monkeypatch, strategy_cls, module):
    """Patch the live deps + trace capture for ONE version. Applied identically
    to v1 and v2 (same wrapper bodies, only the bound module/class differ)."""

    # 1. NUI -> the close-submitting stub.
    def _stub_init_nui(self):
        self._nui_client = _CloseSubmittingNUIClient(self)

    monkeypatch.setattr(strategy_cls, "_init_nui", _stub_init_nui, raising=True)

    # 2. PG / SDK history + funding + universe discovery + leverage REST -> no-op.
    monkeypatch.setattr(strategy_cls, "_init_pg", lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_load_historical_data",
                        lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_load_funding_rates",
                        lambda self: None, raising=True)
    monkeypatch.setattr(strategy_cls, "_discover_universe_from_db",
                        lambda self: list(SYMBOLS), raising=True)
    monkeypatch.setattr(strategy_cls, "_filter_universe_by_history",
                        lambda self, universe: universe, raising=True)
    monkeypatch.setattr(strategy_cls, "_apply_regime_leverage_all",
                        lambda self: None, raising=True)

    # 3. Module-level + shared side-effect deps reachable from the live path.
    monkeypatch.setattr(module, "_read_binance_credentials",
                        lambda: ("", "", ""), raising=True)
    monkeypatch.setattr(module, "record_open", lambda *a, **k: None, raising=True)
    # WS-2.1 log-truth gate. S1V12's _current_open_position_symbols() runs every
    # open cache position through ``_admit_cache_position(pos, log_keys, ...)``.
    # Rule (b) needs PG log_keys (stubbed empty here); rule (a) admits by id
    # prefix token, but S1V12's _STRATEGY_PREFIX_TOKENS ({"S1-","S1V12-",
    # "VISION","-EXTERNAL"}) does NOT contain its own "V12-" hedging-id prefix —
    # a PRESERVED S1V12 defect (its own positions are admitted ONLY via PG rule
    # b). In production with PG UP the strategy's own logged positions ARE
    # admitted; we emulate that PG-up admission by stubbing the module-level
    # ``_admit_cache_position`` -> True (applied EQUALLY to v1 and v2 — the
    # comparison stays fair, and this is the same class of PG live-dep stub as
    # _init_pg). Without it, no exit can ever fire (the bull-exit branch is
    # gated on _current_open_position_symbols) and entries duplicate every bar.
    monkeypatch.setattr(module, "_admit_cache_position",
                        lambda *a, **k: True, raising=True)
    # notify_rejection is imported lazily inside the rejected/denied handlers;
    # patch it at its source module so both import sites resolve to the no-op.
    monkeypatch.setattr("strategies._binance_error_classifier.notify_rejection",
                        lambda *a, **k: None, raising=True)

    # 4. Trace capture — wrap UNCHANGED methods, identical for both versions.
    def _ensure_traces(self):
        if not hasattr(self, "gate_trace"):
            self.gate_trace = []
            self.entry_trace = []
            self.exit_trace = []

    orig_on_bar = strategy_cls.on_bar
    orig_enter_long = strategy_cls._enter_long
    orig_enter_short = strategy_cls._enter_short
    orig_exit = strategy_cls._exit_position

    def _wrapped_on_bar(self, bar):
        _ensure_traces(self)
        orig_on_bar(self, bar)
        # One deterministic gate-decision row per processed bar. Beyond the
        # gate-visible state, this snapshots the internal state DRIVEN BY THE
        # MIGRATED SERVICES so v1 (mixin) vs v2 (composed service) drift is
        # caught: open_metadata_count (PositionMetadataService store size) and
        # the live metadata fields of every open position read via the
        # service's iter_open_positions() (exercises the v2 service path).
        # NOTE: S1V12 does not attach metadata to the service in production, so
        # the per-position meta is expected to be None on both v1 and v2 — what
        # matters for parity is that v1 and v2 AGREE bar-for-bar.
        sym = self._sym_from_bar(bar)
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
                         round(float(meta.size_usdt), 6),
                         int(meta.entry_time_ns)),
                    ))
        except Exception as exc:  # pragma: no cover - surfaced as drift
            meta_rows = [("__iter_error__", str(exc))]
        meta_rows.sort(key=lambda r: r[0])
        self.gate_trace.append({
            "bar_ts_ns": int(bar.ts_event),
            "symbol": str(sym or ""),
            "btc_is_bull": bool(self._btc_is_bull),
            "regime_state": str(self._regime_state),
            "regime_leverage": round(float(self._regime_leverage), 6),
            "short_leverage": round(float(self._short_leverage), 6),
            "open_count": int(self._current_open_position_count()),
            "open_metadata_count": int(self.open_metadata_count),
            "equity": round(float(self._current_equity()), 6),
            "open_symbols": sorted(self._current_open_position_symbols()),
            "open_meta": tuple(meta_rows),
        })

    def _wrapped_enter_long(self, sym, price, ts, stop_frac):
        _ensure_traces(self)
        before = set(self._current_open_position_symbols())
        orig_enter_long(self, sym, price, ts, stop_frac)
        after = set(self._current_open_position_symbols())
        if sym in self._pending_entry_context or sym in after - before:
            self.entry_trace.append({
                "ts_ns": int(ts.value),
                "symbol": str(sym),
                "side": "BUY",   # long entry
            })

    def _wrapped_enter_short(self, sym, price, ts, stop_frac):
        _ensure_traces(self)
        before = set(self._current_open_position_symbols())
        orig_enter_short(self, sym, price, ts, stop_frac)
        after = set(self._current_open_position_symbols())
        if sym in self._pending_entry_context or sym in after - before:
            self.entry_trace.append({
                "ts_ns": int(ts.value),
                "symbol": str(sym),
                "side": "SELL",  # short entry
            })

    def _wrapped_exit(self, sym, reason, exit_price=None):
        _ensure_traces(self)
        # Resolve the open direction BEFORE the exit pops the position, so the
        # exit side is recorded correctly for both long (SELL) and short (BUY).
        pos = self._open_positions.get(sym)
        direction = pos.direction if pos is not None else "long"
        result = orig_exit(self, sym, reason, exit_price=exit_price)
        if result:
            self.exit_trace.append({
                "ts_ns": int(self.clock.timestamp_ns()),
                "symbol": str(sym),
                "side": "SELL" if direction == "long" else "BUY",
            })
        return result

    monkeypatch.setattr(strategy_cls, "on_bar", _wrapped_on_bar, raising=True)
    monkeypatch.setattr(strategy_cls, "_enter_long", _wrapped_enter_long,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_enter_short", _wrapped_enter_short,
                        raising=True)
    monkeypatch.setattr(strategy_cls, "_exit_position", _wrapped_exit,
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
        dangling_policy="include",  # ETH may settle flat; fold uPnL if open
    )
    return runner.run()


def _v1_module():
    import strategies.S1.S1_VisionDonchian_Binance._visiondonchian_v1_2_v1_frozen as m  # noqa: E501
    return m


def test_s1_vd_v12_parity(monkeypatch) -> None:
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
        "\n[S1V12 PARITY] v1: "
        f"gates={len(trace_v1.gate_decisions)} entries={len(trace_v1.entry_events)} "
        f"exits={len(trace_v1.exit_events)} realised={trace_v1.realised_pnl:.6f} "
        f"unrealised={trace_v1.unrealised_pnl:.6f} equity={trace_v1.final_equity:.6f}\n"
        "[S1V12 PARITY] v2: "
        f"gates={len(trace_v2.gate_decisions)} entries={len(trace_v2.entry_events)} "
        f"exits={len(trace_v2.exit_events)} realised={trace_v2.realised_pnl:.6f} "
        f"unrealised={trace_v2.unrealised_pnl:.6f} equity={trace_v2.final_equity:.6f}\n"
        f"[S1V12 PARITY] entries v1={trace_v1.entry_events}\n"
        f"[S1V12 PARITY] exits   v1={trace_v1.exit_events}"
    )

    # Sanity: the run must be NON-TRIVIAL — at least one entry + one exit, so the
    # metadata service + order handlers are genuinely exercised.
    assert len(trace_v1.entry_events) >= 1, (
        f"expected >=1 entry; got {trace_v1.entry_events!r}")
    assert len(trace_v1.exit_events) >= 1, (
        f"expected >=1 exit; got {trace_v1.exit_events!r}")
    assert len(trace_v1.gate_decisions) > 0

    assert_ld22_equality(trace_v1, trace_v2)
