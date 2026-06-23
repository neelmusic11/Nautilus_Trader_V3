"""Behavioural tests for `ntv3 dev` (Phase B+ BP-005 / LD-B+4).

Three layers:
  1. ``stub_feed`` — pure NT, deterministic synthetic instrument + bars.
  2. ``runner`` / ``command`` — driven against a SELF-CONTAINED dummy offline
     strategy written to a tmp repo, so the engine driver + alias/override +
     hot-reload mechanics are covered with no cross-repo dependency.
  3. An opt-in end-to-end run of the shipped ``s99-demo`` (skipped when the
     Nautilus_Strategies checkout with s99-demo isn't importable, e.g. bare CI).
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from nautilus_trader.model.data import BarType

from ntv3.dev import runner, stub_feed
from ntv3.dev import command as dev_command


# --------------------------------------------------------------------------- #
# 1. stub_feed
# --------------------------------------------------------------------------- #
def test_make_instrument_fields():
    inst = stub_feed.make_instrument("BTC", price_precision=2, size_precision=3)
    assert str(inst.id) == "BTCUSDT-PERP.BINANCE"
    assert inst.price_precision == 2
    assert inst.size_precision == 3


def test_make_bars_deterministic_and_monotonic():
    bt = BarType.from_str("BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL")
    step = stub_feed.timeframe_step_ns("5m")
    a = stub_feed.make_bars(bt, n_bars=40, step_ns=step)
    b = stub_feed.make_bars(bt, n_bars=40, step_ns=step)
    assert [float(x.close) for x in a] == [float(x.close) for x in b]  # deterministic
    ts = [x.ts_event for x in a]
    assert ts == sorted(ts) and len(set(ts)) == len(ts)  # strictly increasing
    assert all(float(x.low) > 0 for x in a)  # never non-positive


def test_make_bars_contains_crossovers():
    bt = BarType.from_str("BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL")
    closes = [
        float(x.close)
        for x in stub_feed.make_bars(bt, n_bars=60, step_ns=stub_feed.timeframe_step_ns("5m"))
    ]
    # fast(3) vs slow(8) must cross at least twice over 60 bars
    crosses, above = 0, None
    for i in range(8, len(closes)):
        f = sum(closes[i - 2 : i + 1]) / 3
        s = sum(closes[i - 7 : i + 1]) / 8
        a = f > s
        if above is not None and a != above:
            crosses += 1
        above = a
    assert crosses >= 2


def test_timeframe_step_ns_rejects_unknown():
    with pytest.raises(ValueError):
        stub_feed.timeframe_step_ns("3d")


def test_make_bars_rejects_nonpositive_count():
    bt = BarType.from_str("BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL")
    with pytest.raises(ValueError):
        stub_feed.make_bars(bt, n_bars=0)


# --------------------------------------------------------------------------- #
# dummy offline strategy fixture (self-contained — no NS dependency)
# --------------------------------------------------------------------------- #
_DUMMY_SRC = textwrap.dedent(
    '''
    from __future__ import annotations
    from nautilus_trader.config import StrategyConfig
    from nautilus_trader.model.data import Bar, BarType
    from nautilus_trader.model.enums import OrderSide, TimeInForce
    from nautilus_trader.trading.strategy import Strategy

    # MARKER controls behaviour so a hot-reload edit is observable.
    MARKER = "ALPHA"

    class DummyConfig(StrategyConfig, frozen=True, forbid_unknown_fields=True):
        universe: tuple = ("BTC",)
        venue: str = "BINANCE"
        timeframe: str = "5m"
        initial_equity: float = 10_000.0

    class DummyStrat(Strategy):
        def __init__(self, config):
            super().__init__(config)
            self.cfg = config
            self._n = {}  # per-symbol bar count
        def on_start(self):
            super().on_start()
            for canon in self.cfg.universe:
                self.subscribe_bars(BarType.from_str(
                    f"{canon}USDT-PERP.{self.cfg.venue}-5-MINUTE-LAST-EXTERNAL"))
            self.log.info(f"[DUMMY] start marker={MARKER}")
        def on_bar(self, bar):
            inst_id = bar.bar_type.instrument_id
            sym = inst_id.symbol.value
            self._n[sym] = self._n.get(sym, 0) + 1
            # Behaviour is gated on MARKER so a hot-reload edit is observable
            # through the real run_once path: ALPHA trades, BETA does not. Opens
            # once per symbol (at that symbol's 5th bar).
            if MARKER == "ALPHA" and self._n[sym] == 5 and not self.cache.positions_open(instrument_id=inst_id):
                inst = self.cache.instrument(inst_id)
                qty = inst.make_qty(1000.0 / float(bar.close))
                self.submit_order(self.order_factory.market(
                    instrument_id=inst_id, order_side=OrderSide.BUY,
                    quantity=qty, time_in_force=TimeInForce.IOC))
                self.log.info(f"[DUMMY] OPEN marker={MARKER}")
    '''
)


@pytest.fixture()
def dummy_repo(tmp_path: Path):
    pkg = tmp_path / "devdummy"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "strat.py").write_text(_DUMMY_SRC)
    spec = runner.StrategySpec(
        strategy_path="devdummy.strat:DummyStrat",
        config_path="devdummy.strat:DummyConfig",
    )
    yield tmp_path, spec
    # cleanup sys.modules so tests don't leak the temp module
    for name in ("devdummy.strat", "devdummy"):
        sys.modules.pop(name, None)


# --------------------------------------------------------------------------- #
# 2a. runner — build_run_config resolution + errors
# --------------------------------------------------------------------------- #
def test_build_run_config_resolves_dummy(dummy_repo):
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        n_bars=50, ns_repo=repo,
    )
    assert rc.symbols == ["BTC"]
    assert rc.timeframe == "5m"
    assert rc.n_bars == 50


def test_build_run_config_unknown_alias_raises():
    with pytest.raises(runner.DevRunError):
        runner.build_run_config(alias="does-not-exist")


def test_build_run_config_partial_explicit_spec_raises():
    with pytest.raises(runner.DevRunError):
        runner.build_run_config(alias=None, strategy_path="m:C")  # missing config_path


def test_build_run_config_symbols_and_timeframe_override(dummy_repo):
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        symbols=["BTC", "ETH"], timeframe="1h", ns_repo=repo,
    )
    assert rc.symbols == ["BTC", "ETH"]
    assert rc.timeframe == "1h"


def test_build_run_config_bad_timeframe_raises(dummy_repo):
    repo, spec = dummy_repo
    with pytest.raises(runner.DevRunError):
        runner.build_run_config(
            alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
            timeframe="3d", ns_repo=repo,
        )


# --------------------------------------------------------------------------- #
# 2b. runner — run_once drives a real engine offline
# --------------------------------------------------------------------------- #
def test_run_once_opens_position(dummy_repo):
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        n_bars=30, ns_repo=repo, log_level="ERROR",
    )
    summary = runner.run_once(rc)
    assert summary["bars"] == 30
    assert summary["positions_total"] >= 1
    assert summary["symbols"] == ["BTC"]


def test_run_once_multi_symbol(dummy_repo):
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        symbols=["BTC", "ETH"], n_bars=20, ns_repo=repo, log_level="ERROR",
    )
    summary = runner.run_once(rc)
    assert summary["bars"] == 40  # 20 per symbol
    assert summary["symbols"] == ["BTC", "ETH"]
    # M5: prove BOTH symbols actually traded (the dummy opens 1 per symbol),
    # not just that bar counts summed — catches a dropped/mis-routed 2nd symbol.
    assert summary["positions_total"] == 2


# --------------------------------------------------------------------------- #
# 2c. command — helpers + hot-reload mechanics
# --------------------------------------------------------------------------- #
def test_split_symbols():
    assert dev_command._split_symbols("BTC,eth, sol") == ["BTC", "ETH", "SOL"]
    assert dev_command._split_symbols("") is None
    assert dev_command._split_symbols(None) is None


def test_strategy_source_path_resolves(dummy_repo):
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        ns_repo=repo,
    )
    path = dev_command._strategy_source_path(rc, repo)
    assert path == repo / "devdummy" / "strat.py"


def test_hot_reload_changes_behaviour_through_run_once(dummy_repo):
    """End-to-end hot-reload: editing the source + purging makes the NEXT real
    run_once (via ImportableStrategyConfig/StrategyFactory) observe the new
    behaviour — not just a re-import. ALPHA opens a position; BETA does not."""
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        n_bars=10, ns_repo=repo, log_level="ERROR",
    )
    src = repo / "devdummy" / "strat.py"

    # Run 1 (ALPHA): opens a position.
    dev_command._purge_strategy_modules(rc)
    before = runner.run_once(rc)
    assert before["positions_total"] >= 1

    # Edit the watched file to flip behaviour, purge, run again.
    src.write_text(_DUMMY_SRC.replace('MARKER = "ALPHA"', 'MARKER = "BETA"'))
    dev_command._purge_strategy_modules(rc)
    assert "devdummy.strat" not in sys.modules
    after = runner.run_once(rc)
    assert after["positions_total"] == 0, "hot-reload did not pick up the edit"


def test_safe_mtime_missing_returns_none(tmp_path):
    assert dev_command._safe_mtime(tmp_path / "nope.py") is None
    f = tmp_path / "a.py"
    f.write_text("x")
    assert dev_command._safe_mtime(f) is not None


# --------------------------------------------------------------------------- #
# 2d. CLI dispatch
# --------------------------------------------------------------------------- #
def test_cli_parser_has_dev_verb():
    from ntv3.cli import build_parser
    parser = build_parser()
    # dev is a top-level area
    sub = [a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction"][0]
    assert "dev" in sub.choices


def test_cli_dev_no_arg_lists_aliases(capsys):
    from ntv3.cli import main
    rc = main(["dev"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "s99-demo" in out


def test_cli_dev_unknown_alias_exit_1(capsys, tmp_path):
    from ntv3.cli import main
    # point at an existing dir so we get past the repo-exists check
    rc = main(["dev", "nope", "--strategies-repo", str(tmp_path)])
    assert rc == 1


# --------------------------------------------------------------------------- #
# 2e. log-level validation (H1: an invalid level crashes the Rust core/SIGABRT)
# --------------------------------------------------------------------------- #
def test_invalid_log_level_raises_devrunerror(dummy_repo):
    repo, spec = dummy_repo
    with pytest.raises(runner.DevRunError):
        runner.build_run_config(
            alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
            ns_repo=repo, log_level="banana",
        )


@pytest.mark.parametrize("level", ["warn", "INFO", "OFF", "WARNING", "error", "TRACE", "debug"])
def test_valid_log_levels_accepted_case_insensitive(dummy_repo, level):
    # Every level NT accepts must pass the guard (R2: OFF/WARNING were wrongly
    # rejected by the first H1 fix). rc keeps the original casing for NT.
    repo, spec = dummy_repo
    rc = runner.build_run_config(
        alias=None, strategy_path=spec.strategy_path, config_path=spec.config_path,
        ns_repo=repo, log_level=level,
    )
    assert rc.log_level == level


# --------------------------------------------------------------------------- #
# 3. cross-repo contract + end-to-end for the shipped s99-demo
# --------------------------------------------------------------------------- #
def _ns_repo_with_s99() -> Path | None:
    candidates = []
    env = os.environ.get("NTV3_STRATEGIES_REPO")
    if env:
        candidates.append(Path(env))
    candidates.append(runner.NS_REPO_DEFAULT)
    for c in candidates:
        if (c / "strategies" / "s99_demo" / "S99Demo_NT.py").exists():
            return c
    return None


def test_dev_aliases_contract_resolve():
    """§5 rule-10 cross-repo gate: every DEV_ALIASES entry must resolve to real
    classes in the NS checkout. FAILS LOUDLY if a strategy is renamed/moved
    (the silent-skip footgun the audit flagged). xfails — visibly, not silently
    — only when no NS checkout is present (bare CI)."""
    ns = _ns_repo_with_s99()
    if ns is None:
        pytest.xfail("NS checkout with s99-demo absent — cross-repo contract unverified")
    from nui.sdk.strategy_checks import import_class
    for alias, spec in runner.DEV_ALIASES.items():
        strat_cls = import_class(spec.strategy_path, ns)
        cfg_cls = import_class(spec.config_path, ns)
        assert isinstance(strat_cls, type), f"{alias}: strategy_path not a class"
        assert isinstance(cfg_cls, type), f"{alias}: config_path not a class"


@pytest.mark.skipif(_ns_repo_with_s99() is None, reason="s99-demo not present in NS checkout")
def test_s99_demo_end_to_end_subprocess():
    ns = _ns_repo_with_s99()
    proc = subprocess.run(
        [sys.executable, "-m", "ntv3", "dev", "s99-demo", "--once", "--bars", "120",
         "--strategies-repo", str(ns)],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True, text=True, timeout=120,
    )
    combined = proc.stdout + proc.stderr
    assert proc.returncode == 0, combined[-2000:]
    assert "[S99]" in combined
    assert "gate=" in combined
    assert "OPEN" in combined and "CLOSE" in combined
    assert "[dev] done" in combined
