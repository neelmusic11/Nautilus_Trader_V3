"""Offline ``BacktestEngine`` driver for ``ntv3 dev`` (Phase B+ BP-005).

Runs a strategy against the synthetic ``stub_feed`` — no Postgres, no NUI/
manager, no parquet catalog. Mirrors the NT ordering used by the research
backtest runner (``add_venue`` → ``add_instrument`` → ``add_data`` →
``add_strategy`` → ``run``), but with an in-memory instrument + bar stream.

Console output is the engine's own ``LoggingConfig`` at INFO: the strategy's
``self.log.info(...)`` gate / entry / exit lines stream to stdout bar-by-bar.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Sequence

from nui.sdk.strategy_checks import NS_REPO_DEFAULT, import_class

from ntv3.dev import stub_feed


@dataclass(frozen=True)
class StrategySpec:
    """Dotted import specs for a dev-runnable strategy + its config class."""

    strategy_path: str   # "module.path:StrategyClass"
    config_path: str     # "module.path:ConfigClass"


# NT's Rust logging core panics (SIGABRT) on an unknown level when
# bypass_logging is off; the runner pre-validates --log-level against this set.
# This is NT's full accepted LogLevel vocabulary (both WARN and its WARNING
# spelling, plus OFF to silence the engine for quiet hot-reload output).
_VALID_LOG_LEVELS = {"OFF", "TRACE", "DEBUG", "INFO", "WARN", "WARNING", "ERROR"}

# Built-in dev aliases. Arbitrary offline-safe strategies can be run with
# explicit --strategy-path / --config-path instead.
DEV_ALIASES: dict[str, StrategySpec] = {
    "s99-demo": StrategySpec(
        strategy_path="strategies.s99_demo.S99Demo_NT:S99Demo_NT",
        config_path="strategies.s99_demo.S99Demo_NT:S99DemoConfig",
    ),
}


@dataclass
class DevRunConfig:
    """Resolved inputs for one dev run."""

    spec: StrategySpec
    symbols: List[str]
    venue: str
    timeframe: str
    n_bars: int
    initial_equity: float
    ns_repo: Path
    log_level: str = "INFO"


class DevRunError(RuntimeError):
    """Operator-facing error (bad alias, unimportable strategy, etc.)."""


def resolve_spec(
    alias: Optional[str],
    strategy_path: Optional[str],
    config_path: Optional[str],
) -> StrategySpec:
    """Resolve an alias OR an explicit (strategy_path, config_path) pair."""
    if strategy_path or config_path:
        if not (strategy_path and config_path):
            raise DevRunError(
                "Pass BOTH --strategy-path and --config-path (module:Class), "
                "or neither (use a built-in alias)."
            )
        return StrategySpec(strategy_path=strategy_path, config_path=config_path)
    if not alias:
        raise DevRunError("No strategy given. Try: ntv3 dev s99-demo")
    spec = DEV_ALIASES.get(alias)
    if spec is None:
        known = ", ".join(sorted(DEV_ALIASES)) or "(none)"
        raise DevRunError(
            f"Unknown dev strategy '{alias}'. Built-in aliases: {known}. "
            f"For another strategy pass --strategy-path module:Class "
            f"--config-path module:ConfigClass."
        )
    return spec


def build_run_config(
    *,
    alias: Optional[str],
    strategy_path: Optional[str] = None,
    config_path: Optional[str] = None,
    symbols: Optional[Sequence[str]] = None,
    timeframe: Optional[str] = None,
    n_bars: int = 120,
    ns_repo: Path = NS_REPO_DEFAULT,
    log_level: str = "INFO",
) -> DevRunConfig:
    """Resolve the strategy + derive the synthetic-feed shape from its config.

    Defaults for symbols / venue / timeframe / initial_equity come from the
    strategy's own Config class (instantiated with no overrides); CLI flags
    override symbols and timeframe.
    """
    spec = resolve_spec(alias, strategy_path, config_path)
    config_cls = _import_or_raise(spec.config_path, ns_repo)
    try:
        defaults = config_cls()
    except Exception as exc:  # noqa: BLE001 — surfaced to operator
        raise DevRunError(
            f"Could not instantiate {spec.config_path} with defaults: {exc}. "
            f"A dev strategy's Config must construct with zero arguments."
        ) from exc

    cfg_symbols = list(symbols) if symbols else list(getattr(defaults, "universe", ()))
    if not cfg_symbols:
        raise DevRunError(
            "No symbols to run. The strategy config has an empty `universe` and "
            "no --symbols was given."
        )
    cfg_tf = timeframe or getattr(defaults, "timeframe", "5m")
    venue = getattr(defaults, "venue", "BINANCE")
    equity = float(getattr(defaults, "initial_equity", 10_000.0))
    # Fail fast on an unsupported timeframe before the engine spins up.
    try:
        stub_feed.timeframe_step_ns(cfg_tf)
    except ValueError as exc:
        raise DevRunError(str(exc)) from exc
    if n_bars <= 0:
        raise DevRunError(f"--bars must be positive, got {n_bars}")
    # Validate log_level HERE: an invalid level handed to the NT Rust logging
    # core (bypass_logging=False) is a `panic!` → SIGABRT (exit 134), which is
    # NOT a catchable Python exception and would kill the watch loop. Reject it
    # up front with a clean message.
    if log_level.upper() not in _VALID_LOG_LEVELS:
        raise DevRunError(
            f"Invalid --log-level {log_level!r}. "
            f"Choose one of: {', '.join(sorted(_VALID_LOG_LEVELS))} (case-insensitive)."
        )
    return DevRunConfig(
        spec=spec,
        symbols=cfg_symbols,
        venue=venue,
        timeframe=cfg_tf,
        n_bars=n_bars,
        initial_equity=equity,
        ns_repo=ns_repo,
        log_level=log_level,
    )


def run_once(rc: DevRunConfig) -> dict:
    """Build a fresh BacktestEngine, feed the synthetic stream, run to completion.

    Returns a small summary dict (counts) for tests / the CLI footer. The bar-by-
    bar gate/entry/exit output is emitted by the engine logger as a side effect.
    """
    # Validate the strategy imports BEFORE building the engine (clear error).
    _import_or_raise(rc.spec.strategy_path, rc.ns_repo)

    from nautilus_trader.backtest.engine import BacktestEngine
    from nautilus_trader.config import (
        BacktestEngineConfig,
        ImportableStrategyConfig,
        LoggingConfig,
    )
    from nautilus_trader.model.currencies import USDT
    from nautilus_trader.model.data import BarType
    from nautilus_trader.model.enums import AccountType, OmsType
    from nautilus_trader.model.identifiers import Venue
    from nautilus_trader.model.objects import Money
    from nautilus_trader.trading.config import StrategyFactory

    nt_tf = _timeframe_to_nt(rc.timeframe)
    step_ns = stub_feed.timeframe_step_ns(rc.timeframe)

    # NOTE (deliberate duplication): the venue/instrument/engine wiring below
    # mirrors research/strategy_league/scripts/sl_backtest_run.py
    # (run_backtest_engine). It is NOT shared because that runner is parquet/
    # catalog-driven and lives in a different repo subtree; extracting a common
    # offline factory is out of BP-005 scope. The fields that MUST stay in step
    # (OMS=HEDGING, MARGIN/USDT, the CryptoPerpetual margins/fees in stub_feed)
    # are pinned by tests so drift fails loudly.
    engine = BacktestEngine(
        config=BacktestEngineConfig(
            logging=LoggingConfig(log_level=rc.log_level, bypass_logging=False),
        )
    )
    try:
        engine.add_venue(
            venue=Venue(rc.venue),
            oms_type=OmsType.HEDGING,
            account_type=AccountType.MARGIN,
            base_currency=USDT,
            starting_balances=[Money(rc.initial_equity, USDT)],
            default_leverage=Decimal("1"),
        )

        n_bars_total = 0
        n_syms = len(rc.symbols)
        for idx, canon in enumerate(rc.symbols):
            instrument = stub_feed.make_instrument(canon, venue=rc.venue)
            engine.add_instrument(instrument)
            bar_type = BarType.from_str(
                f"{canon}USDT-PERP.{rc.venue}-{nt_tf}-LAST-EXTERNAL"
            )
            # De-correlate symbols with a non-wrapping phase offset so they don't
            # all trade on the same bar. Evenly spaced over a full period and
            # bounded by π, so even many symbols stay distinct (a plain idx*k
            # wraps mod 2π and re-aligns the ~9th symbol with the 1st).
            phase = (math.pi * idx / n_syms) if n_syms > 1 else 0.0
            bars = stub_feed.make_bars(
                bar_type,
                n_bars=rc.n_bars,
                price_precision=instrument.price_precision,
                size_precision=instrument.size_precision,
                step_ns=step_ns,
                phase=phase,
            )
            engine.add_data(bars)
            n_bars_total += len(bars)

        importable_cfg = ImportableStrategyConfig(
            strategy_path=rc.spec.strategy_path,
            config_path=rc.spec.config_path,
            config={"universe": tuple(rc.symbols), "timeframe": rc.timeframe},
        )
        engine.add_strategy(StrategyFactory.create(importable_cfg))

        engine.run()

        return {
            "symbols": list(rc.symbols),
            "bars": n_bars_total,
            "positions_total": engine.cache.positions_total_count(),
            "positions_closed": engine.cache.positions_closed_count(),
            "positions_open": engine.cache.positions_open_count(),
        }
    finally:
        # Always release the native engine (Rust kernel/clock/cache), even if a
        # broken strategy edit raises mid-build/run — otherwise the watch loop
        # leaks one engine per failed replay.
        engine.dispose()


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
_TF_TO_NT = {"1m": "1-MINUTE", "5m": "5-MINUTE", "15m": "15-MINUTE", "1h": "1-HOUR"}


def _timeframe_to_nt(timeframe: str) -> str:
    try:
        return _TF_TO_NT[timeframe]
    except KeyError:
        raise DevRunError(
            f"Unsupported timeframe {timeframe!r}. Supported: {sorted(_TF_TO_NT)}"
        )


def _import_or_raise(spec: str, ns_repo: Path):
    try:
        return import_class(spec, ns_repo)
    except DevRunError:
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced to operator
        raise DevRunError(
            f"Could not import {spec!r} from {ns_repo}: {type(exc).__name__}: {exc}. "
            f"Check the module path and that the strategies repo is at {ns_repo} "
            f"(override with --strategies-repo)."
        ) from exc
