"""Parity harness library — Phase B.1.T4.

Drives a strategy class through NT-core's ``BacktestEngine`` against a CSV
catalog and records a ``ParityTrace`` (per-bar gate decisions + entry/exit
events + final realised + unrealised PnL + final equity).

LD-22 strict equality (``assert_ld22_equality``):

  - per-bar gate decisions match 100%
  - every entry/exit ``(timestamp, symbol, side)`` matches
  - PnL drift (realised + unrealised) within 1 bp of the larger starting balance

Locked architecture (see project_b1_t4_handover.md):

  D2  Backtest driver           — NT-core BacktestEngine
  D3  Catalog data              — 2 symbols × 3 days × 5m bars CSV (committed)
  D6  PnL granularity           — Realised + unrealised at end-of-run + final equity
  D8  First-run equality scope  — Per-bar gates equal; PnL drift = 0.0;
                                  entry/exit lists empty (stub alpha)
  D10 Un-populated template     — Loud AssertionError listing missing placeholders

# Per-strategy trace contract

The harness reads three trace lists from the strategy after ``engine.run()``:

  * ``strategy.gate_trace``  — one dict per processed bar; the strategy's
    own gate-evaluation record.
  * ``strategy.entry_trace`` — one dict per submitted entry order; each
    dict MUST include ``ts_ns: int``, ``symbol: str``, ``side: str``.
  * ``strategy.exit_trace``  — one dict per submitted exit order; same
    shape.

Per-strategy migration files MUST ensure both v1 and v2 strategies
populate all three lists deterministically. The harness's
``_check_trace_consistency`` post-run check raises when realised+unrealised
PnL is non-zero but either entry or exit list is empty — the dominant
"forgot to wire the trace from on_order_filled" failure mode.

# Environment overrides

  * ``NT_V3_PARITY_LOG_LEVEL`` — defaults to ``ERROR``. Set to ``DEBUG`` /
    ``INFO`` when debugging a strategy that crashes during ``on_start``
    and the harness otherwise reports the symptom as "gate_decisions is
    empty" with no traceback.
  * ``NT_V3_NS_STRATEGIES_DIR`` — points at the
    ``Nautilus_Strategies/strategies/`` directory if the default sibling
    path doesn't apply (e.g. CI checkout layout). See
    ``tests/conftest.py``.

# Caveat — NT-core init_logging singleton

NT-core's ``logger.init_logging`` is process-wide: the first
``BacktestEngine`` in a pytest process fixes the log level + instance UUID
contributors; subsequent engines silently inherit. Self-parity within one
process is unaffected (both runs see the same singleton state). Tests
that need a different log level should use ``--forked`` or run in a
separate process.

# API stability note

The following kwargs are EXPERIMENTAL — they're shaped for B.2 / B.3 /
D.0.2 use cases that don't exist yet. Expect possible signature
adjustments after the first 1-2 real migration PRs consume them:

  * ``dangling_policy="warn"`` / ``"include"`` — only ``"raise"`` is
    exercised by the self-parity test.
  * ``instrument_factories=`` collision warning — only the default
    factories are exercised by the self-parity test.
  * The split ``ParityTrace.realised_pnl`` / ``unrealised_pnl`` —
    only the zero-trade case is exercised by the self-parity test.

The core ``ParityRunner(strategy_cls, strategy_config=..., catalog_dir=...,
symbols=...)`` + ``assert_ld22_equality(trace_a, trace_b)`` surfaces ARE
stable; per-strategy migration files should target those without taking
hard dependencies on the experimental surfaces.
"""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Callable, Literal, Optional

import pandas as pd

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import BarType
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import TraderId, Venue
from nautilus_trader.model.objects import Money
from nautilus_trader.persistence.wranglers import BarDataWrangler
from nautilus_trader.test_kit.providers import TestInstrumentProvider

# B-004: the LD-22 trace contract + strict-equality assertion + artifact emitter
# live in a nautilus-free module so they are testable offline. This harness owns
# only the nautilus-dependent ParityRunner that PRODUCES traces.
from tests.migration._parity_trace import (  # noqa: E402,F401
    _PNL_DRIFT_TOLERANCE_BP,
    DanglingPolicy,
    ParityTrace,
    _check_trace_consistency,
    _first_difference,
    _format_drift_message,
    assert_ld22_equality,
    build_parity_artifact,
    write_parity_artifact,
)

# Re-export contract: existing parity tests import these names FROM this module
# (e.g. `from tests.migration._parity_harness import ParityTrace,
# assert_ld22_equality`). __all__ pins the contract so an unused-import autofixer
# can't strip the re-exported-but-locally-unused names and silently break them.
__all__ = [
    "ParityRunner",
    "ParityTrace",
    "DanglingPolicy",
    "assert_ld22_equality",
    "build_parity_artifact",
    "write_parity_artifact",
    "_check_trace_consistency",
    "_first_difference",
    "_format_drift_message",
    "_PNL_DRIFT_TOLERANCE_BP",
]

log = logging.getLogger(__name__)

# LD-22 tolerance, the DanglingPolicy type, and the ParityTrace contract are
# imported from _parity_trace (the nautilus-free core). Harness-only defaults:
_DEFAULT_STARTING_BALANCE_USDT = 400.0
_DEFAULT_VENUE = "BINANCE"
_DEFAULT_BAR_SPEC = "5-MINUTE-LAST-EXTERNAL"
_DEFAULT_LEVERAGE = Decimal("1")
_LOG_LEVEL_ENV = "NT_V3_PARITY_LOG_LEVEL"


# Default factories — small + explicit. Per-strategy parity tests can pass
# extra factories via ``ParityRunner(instrument_factories={...})`` without
# editing this file.
_DEFAULT_INSTRUMENT_FACTORIES: dict[str, Callable] = {
    "BTCUSDT-PERP": TestInstrumentProvider.btcusdt_perp_binance,
    "ETHUSDT-PERP": TestInstrumentProvider.ethusdt_perp_binance,
}


class ParityRunner:
    """Run a strategy through a fresh ``BacktestEngine`` and return a ``ParityTrace``."""

    def __init__(
        self,
        strategy_cls,
        *,
        strategy_config,
        catalog_dir: Path | str,
        symbols: tuple[str, ...] = ("BTCUSDT-PERP", "ETHUSDT-PERP"),
        starting_balance_usdt: float = _DEFAULT_STARTING_BALANCE_USDT,
        venue_name: str = _DEFAULT_VENUE,
        instrument_factories: Optional[dict[str, Callable]] = None,
        bar_spec: str = _DEFAULT_BAR_SPEC,
        default_leverage: Decimal | str = _DEFAULT_LEVERAGE,
        dangling_policy: DanglingPolicy = "raise",
    ) -> None:
        missing = [
            name for name, value in (
                ("strategy_cls", strategy_cls),
                ("strategy_config", strategy_config),
                ("catalog_dir", catalog_dir),
            ) if value is None
        ]
        if missing:
            raise AssertionError(
                "Per-strategy parity test is missing required ParityRunner "
                f"arguments: {', '.join(missing)}. Fill in the four "
                "placeholders in your per-strategy parity test file "
                "(strategy v1 class, strategy v2 class, strategy config, "
                "and catalog directory path). Do not use pytest.skip / "
                "xfail — see feedback_skip_in_acceptance_gates_is_silent_failure.md.",
            )

        if dangling_policy not in ("raise", "warn", "include"):
            raise AssertionError(
                f"Unknown dangling_policy {dangling_policy!r}. "
                "Choose one of: 'raise' (default — kill the run if the "
                "strategy left positions open at end-of-run), 'warn' (log "
                "and proceed), 'include' (fold unrealised PnL into the "
                "parity comparison silently).",
            )

        self.strategy_cls = strategy_cls
        self.strategy_config = strategy_config
        self.catalog_dir = Path(catalog_dir)
        self.symbols = tuple(symbols)
        self.starting_balance_usdt = float(starting_balance_usdt)
        self.venue_name = venue_name
        self.bar_spec = bar_spec
        self.default_leverage = (
            default_leverage if isinstance(default_leverage, Decimal)
            else Decimal(str(default_leverage))
        )
        self.dangling_policy: DanglingPolicy = dangling_policy

        # Snapshot the log level at construction time so two run() calls
        # in the same process can't be perturbed by env mutation between
        # them.
        self._log_level = os.environ.get(_LOG_LEVEL_ENV, "ERROR")

        # Merge caller-supplied factories on top of the defaults. Warn on
        # collisions so cross-test drift is auditable.
        factories = dict(_DEFAULT_INSTRUMENT_FACTORIES)
        if instrument_factories:
            for sym, factory in instrument_factories.items():
                if sym in factories:
                    log.warning(
                        "ParityRunner: instrument_factories override "
                        "replaces default factory for %s; cross-strategy "
                        "parity may diverge if other tests use the default.",
                        sym,
                    )
                factories[sym] = factory
        self._factories = factories

        if not self.catalog_dir.is_dir():
            raise AssertionError(
                f"Catalog directory does not exist: {self.catalog_dir}. "
                "Generate the synthetic catalog via "
                "`python tests/migration/data/generate_synthetic_catalog.py`, "
                "or point catalog_dir at the directory holding the strategy's "
                "real catalog CSVs.",
            )

        # Duplicate-symbol detection — set() collapses duplicates silently
        # and the runner would happily accept a config with a typo'd dup.
        seen: dict[str, int] = {}
        for sym in self.symbols:
            seen[sym] = seen.get(sym, 0) + 1
        duplicates = sorted(s for s, n in seen.items() if n > 1)
        if duplicates:
            raise AssertionError(
                f"ParityRunner symbols contain duplicates: {duplicates}. "
                "Each symbol may appear at most once.",
            )

        # Fail-fast: validate every symbol has both a factory AND a CSV
        # BEFORE constructing any engine resources.
        self._instruments: dict = {}
        for symbol in self.symbols:
            factory = self._factories.get(symbol)
            if factory is None:
                registered = ", ".join(sorted(self._factories.keys())) or "<none>"
                raise AssertionError(
                    f"No instrument factory registered for symbol {symbol!r}. "
                    f"Pass instrument_factories={{{symbol!r}: <callable>, ...}} "
                    "to ParityRunner for this strategy, or add a default to "
                    "_DEFAULT_INSTRUMENT_FACTORIES if every migration will need it. "
                    f"Currently registered factories: {registered}.",
                )
            csv_path = self.catalog_dir / f"{symbol}_5m.csv"
            if not csv_path.exists():
                raise AssertionError(
                    f"Catalog CSV not found: {csv_path}. Run "
                    "`python tests/migration/data/generate_synthetic_catalog.py` "
                    "to (re)generate the synthetic catalog, or check that "
                    "catalog_dir points at the right directory for this strategy.",
                )
            self._instruments[symbol] = factory()

        # Universe consistency check — duplicate-aware. Real strategies
        # may carry their universe as a tuple of canonical names; this
        # catches the most common copy-paste footgun.
        cfg_universe = getattr(strategy_config, "universe", None)
        if cfg_universe is not None and isinstance(
            cfg_universe, (tuple, list, set, frozenset),
        ):
            cfg_sorted = sorted(cfg_universe)
            runner_sorted = sorted(self.symbols)
            if cfg_sorted and cfg_sorted != runner_sorted:
                raise AssertionError(
                    "ParityRunner symbols disagree with strategy_config.universe. "
                    f"runner symbols = {sorted(set(self.symbols))}; "
                    f"config universe = {cfg_sorted}. "
                    "These must match (including multiplicity) for the per-bar "
                    "trace to record the same symbol set across runs.",
                )

    def run(self) -> ParityTrace:
        engine = self._build_engine()
        try:
            venue = Venue(self.venue_name)
            self._configure_venue(engine, venue)
            self._load_data(engine)

            strategy = self.strategy_cls(config=self.strategy_config)
            engine.add_strategy(strategy)
            engine.run()

            gate_decisions = tuple(getattr(strategy, "gate_trace", ()))
            entry_events = tuple(getattr(strategy, "entry_trace", ()))
            exit_events = tuple(getattr(strategy, "exit_trace", ()))
            realised, unrealised = self._collect_pnl(engine)
            final_equity = self._collect_final_equity(engine, venue)

            # Trace-consistency check runs FIRST so a half-wired strategy
            # surfaces "you forgot to wire entry/exit traces" before
            # "and also left positions open" — the former is the more
            # diagnostic finding for the migration author.
            _check_trace_consistency(
                gate_decisions=gate_decisions,
                entry_events=entry_events,
                exit_events=exit_events,
                final_pnl=realised + unrealised,
                strategy_name=type(strategy).__name__,
                dangling_policy=self.dangling_policy,
            )

            self._handle_dangling_positions(
                engine,
                entry_events=entry_events,
                exit_events=exit_events,
            )

            return ParityTrace(
                gate_decisions=gate_decisions,
                entry_events=entry_events,
                exit_events=exit_events,
                realised_pnl=realised,
                unrealised_pnl=unrealised,
                final_equity=final_equity,
                starting_balance_usdt=self.starting_balance_usdt,
            )
        finally:
            # Dispose may itself raise on a half-built engine. If a
            # primary exception is already propagating, suppress the
            # dispose error so the original surfaces; otherwise let it
            # raise so we don't silently leak engine state.
            try:
                engine.dispose()
            except Exception as dispose_exc:
                if sys.exc_info()[1] is None:
                    raise
                log.warning(
                    "BacktestEngine.dispose() raised while another exception "
                    "was propagating; suppressing: %s",
                    dispose_exc,
                )

    # ── Engine bring-up ────────────────────────────────────────────────────

    def _build_engine(self) -> BacktestEngine:
        # Fresh UUID4 per engine — NT-core's component registry uses
        # instance_id as a uniqueness key; sharing a constant across
        # engines in the same process risks collision on internal
        # singleton bookkeeping. The trace doesn't capture instance_id
        # today, so freshness has no LD-22 cost.
        return BacktestEngine(
            config=BacktestEngineConfig(
                trader_id=TraderId("PARITY-001"),
                instance_id=UUID4(),
                logging=LoggingConfig(log_level=self._log_level),
            ),
        )

    def _configure_venue(self, engine: BacktestEngine, venue: Venue) -> None:
        engine.add_venue(
            venue=venue,
            oms_type=OmsType.HEDGING,
            account_type=AccountType.MARGIN,
            starting_balances=[Money(self.starting_balance_usdt, USDT)],
            base_currency=USDT,
            default_leverage=self.default_leverage,
        )

    def _load_data(self, engine: BacktestEngine) -> None:
        for symbol in self.symbols:
            instrument = self._instruments[symbol]
            engine.add_instrument(instrument)
            df = self._load_csv(symbol)
            bar_type = BarType.from_str(f"{instrument.id}-{self.bar_spec}")
            wrangler = BarDataWrangler(bar_type, instrument)
            bars = wrangler.process(df)
            engine.add_data(bars)

    def _load_csv(self, symbol: str) -> pd.DataFrame:
        """Load + validate a single CSV. Validation covers existence,
        non-emptiness, NaN-freeness on OHLCV, and timestamp monotonicity.

        Inter-bar gap detection (the catalog has consecutive 5m bars
        with no missing intervals) is OUT OF SCOPE here — for the
        committed synthetic catalog the
        ``test_catalog_matches_generator`` CI gate catches drift; for
        real per-strategy 30d catalogs, the migration author is
        responsible for the upstream data quality (and a self-parity
        run with the same gapped catalog still passes).
        """
        path = self.catalog_dir / f"{symbol}_5m.csv"
        df = pd.read_csv(
            path,
            dtype={
                "open": "float64",
                "high": "float64",
                "low": "float64",
                "close": "float64",
                "volume": "float64",
            },
        )
        if len(df) == 0:
            raise AssertionError(
                f"Catalog CSV is empty: {path}. The synthetic generator "
                "should produce at least 1 bar; check that the file isn't "
                "truncated and that generate_synthetic_catalog.py ran to "
                "completion.",
            )
        ohlcv = df[["open", "high", "low", "close", "volume"]]
        if ohlcv.isna().any().any():
            bad_cols = sorted(ohlcv.columns[ohlcv.isna().any()].tolist())
            raise AssertionError(
                f"Catalog CSV has NaN values in columns {bad_cols}: {path}. "
                "Parity testing requires fully populated OHLCV; regenerate "
                "the catalog or fix the upstream source.",
            )
        # utc=True so the resulting DatetimeIndex is timezone-aware UTC —
        # NT-core's BarDataWrangler treats this unambiguously regardless
        # of host TZ or pandas version interpretation drift.
        df["timestamp"] = pd.to_datetime(
            df["timestamp"], format="%Y-%m-%d %H:%M:%S", utc=True,
        )
        if not df["timestamp"].is_monotonic_increasing:
            raise AssertionError(
                f"Catalog CSV timestamps are not monotonically increasing: {path}. "
                "BarDataWrangler requires sorted input.",
            )
        df = df.set_index("timestamp")
        return df[["open", "high", "low", "close", "volume"]]

    # ── Result collection ──────────────────────────────────────────────────

    def _collect_pnl(self, engine: BacktestEngine) -> tuple[float, float]:
        """Returns (realised, unrealised) PnL summed across all instruments.

        Iterates ``engine.cache.instruments()`` so a strategy that opens
        positions on instruments other than the catalog symbols still
        contributes. Sorting by instrument id makes the iteration order
        deterministic against any future NT-core change that touches
        insertion order.
        """
        realised_total = 0.0
        unrealised_total = 0.0
        for instrument in sorted(
            engine.cache.instruments(), key=lambda i: str(i.id),
        ):
            try:
                realised = engine.portfolio.realized_pnl(instrument.id)
            except (KeyError, AttributeError, ValueError):
                realised = None
            if realised is not None:
                realised_total += float(realised.as_double())
            try:
                unrealised = engine.portfolio.unrealized_pnl(instrument.id)
            except (KeyError, AttributeError, ValueError):
                unrealised = None
            if unrealised is not None:
                unrealised_total += float(unrealised.as_double())
        return realised_total, unrealised_total

    def _collect_final_equity(self, engine: BacktestEngine, venue: Venue) -> float:
        account = engine.portfolio.account(venue)
        if account is None:
            raise AssertionError(
                f"BacktestEngine has no account for venue {venue!r} at "
                "end-of-run. This usually means the venue was never "
                "configured (check ParityRunner._configure_venue).",
            )
        balance = account.balance_total(USDT)
        if balance is None:
            return self.starting_balance_usdt
        return float(balance.as_double())

    def _handle_dangling_positions(
        self,
        engine: BacktestEngine,
        entry_events: tuple,
        exit_events: tuple,
    ) -> None:
        open_positions = engine.cache.positions_open()
        if not open_positions:
            return

        details = sorted(
            f"{p.instrument_id} {p.side.name} qty={p.quantity}"
            for p in open_positions
        )
        n_entries = len(entry_events)
        n_exits = len(exit_events)
        diagnostic = (
            f"Strategy left {len(open_positions)} open positions at end-of-run: "
            f"{', '.join(details)}. Captured {n_entries} entries and {n_exits} "
            "exits in the trace — if exits is much less than entries the exit "
            "logic likely never fired for the final positions. Either extend "
            "the catalog so the strategy has time to exit, fix the strategy's "
            "exit conditions, or pass dangling_policy='warn'/'include' to "
            "ParityRunner if open positions at end-of-run are expected."
        )
        if self.dangling_policy == "raise":
            # Name both the kwarg + the per-strategy template variable
            # so a migration author copying the template (where the
            # variable is uppercase ``DANGLING_POLICY``) can grep the
            # right name in their file.
            raise AssertionError(
                f"{diagnostic} In your per-strategy parity test file, "
                "this is controlled by the `DANGLING_POLICY` module "
                "constant; set it to 'include' to fold unrealised PnL "
                "into the comparison or 'warn' to log + proceed.",
            )
        if self.dangling_policy == "warn":
            log.warning("ParityRunner: %s", diagnostic)


# ── Trace consistency + equality assertion ─────────────────────────────────


# _check_trace_consistency, _first_difference, _format_drift_message, and
# assert_ld22_equality now live in _parity_trace (imported above) so the LD-22
# comparison logic is shared with — and testable without — this nautilus harness.
