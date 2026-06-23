"""``ntv3 dev`` — the CLI verb (Phase B+ BP-005, LD-B+4).

Runs a strategy locally against the synthetic ``stub_feed`` and, by default,
watches the strategy source file: edit the signal logic, save, and the runner
re-imports the module and replays the same synthetic stream. The shipped
``s99-demo`` is offline-native (no role, no live fleet, no network — IMP-2).
``--once`` disables the watch.

The runner itself only feeds synthetic data; it never connects anywhere. But
``--strategy-path`` will run ANY strategy, and a production strategy's
``on_start`` may itself open Postgres/NUI/network connections — so the
"no network" guarantee holds for OFFLINE-SAFE strategies (like s99-demo), not
for whatever you point ``--strategy-path`` at.

Exit codes: 0 ok · 1 user error (bad alias / args) · 2 system error.

NOTE on file layout: the BP-005 spec named ``ntv3/cli/dev.py``, but BP-001/002
established the ``ntv3/<area>/`` package convention (verbs live beside their
support code). This verb therefore lives in ``ntv3/dev/`` alongside the runner
and stub feed it drives. Same surface, consistent with the rest of the CLI.
"""
from __future__ import annotations

import argparse
import importlib
import os
import sys
import time
from pathlib import Path
from typing import List, Optional

from nui.sdk.strategy_checks import NS_REPO_DEFAULT

from ntv3.dev import runner

_POLL_SECONDS = 0.5


def register_subparser(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "dev",
        help="run a strategy locally on a synthetic feed with hot-reload",
        description=(
            "Run a strategy on a synthetic in-memory market feed (no Postgres, "
            "no NUI/manager, no network) and stream bar-by-bar gate decisions + "
            "entry/exit signals to the console. Edits to the strategy file "
            "hot-reload and replay automatically. Ships with `s99-demo`."
        ),
    )
    p.add_argument(
        "strategy",
        nargs="?",
        help="dev strategy alias (e.g. s99-demo). Omit to list built-in aliases.",
    )
    p.add_argument("--once", action="store_true", help="run once; do not watch for edits")
    p.add_argument("--bars", type=int, default=120, help="synthetic bars per symbol (default 120)")
    p.add_argument("--symbols", help="comma-separated symbols to override the strategy universe (e.g. BTC,ETH)")
    p.add_argument("--timeframe", help="bar timeframe override (1m/5m/15m/1h)")
    p.add_argument("--strategy-path", help="run an arbitrary strategy: module.path:StrategyClass")
    p.add_argument("--config-path", help="its config class: module.path:ConfigClass")
    p.add_argument("--strategies-repo", help=f"path to the Nautilus_Strategies repo (default {NS_REPO_DEFAULT})")
    p.add_argument("--log-level", default="INFO", help="engine log level (default INFO)")
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    if not args.strategy and not args.strategy_path:
        _print_aliases()
        return 0

    ns_repo = Path(args.strategies_repo).expanduser() if args.strategies_repo else NS_REPO_DEFAULT
    if not ns_repo.exists():
        print(
            f"Strategies repo not found at {ns_repo}. Pass --strategies-repo "
            f"or set it to your Nautilus_Strategies checkout.",
            file=sys.stderr,
        )
        return 2

    symbols = _split_symbols(args.symbols)
    try:
        rc = runner.build_run_config(
            alias=args.strategy,
            strategy_path=args.strategy_path,
            config_path=args.config_path,
            symbols=symbols,
            timeframe=args.timeframe,
            n_bars=args.bars,
            ns_repo=ns_repo,
            log_level=args.log_level,
        )
    except runner.DevRunError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.once:
        return _run_once_reporting(rc)

    # Only the watch path needs the source file resolved (L2: --once skips it).
    try:
        watch_path = _strategy_source_path(rc, ns_repo)
    except runner.DevRunError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return _watch_loop(rc, watch_path)


# --------------------------------------------------------------------------- #
# run + watch
# --------------------------------------------------------------------------- #
def _run_once_reporting(rc: runner.DevRunConfig) -> int:
    _purge_strategy_modules(rc)
    try:
        summary = runner.run_once(rc)
    except runner.DevRunError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 — a strategy edit may be broken; show it
        print(f"\n[dev] run failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(
        f"\n[dev] done — {summary['bars']} bars over {summary['symbols']}: "
        f"{summary['positions_closed']} closed / {summary['positions_open']} open "
        f"position(s).",
    )
    # A4: a runtime error inside on_bar is caught + logged by the NT engine (an
    # "[ERROR] Error on handling Bar" line above) and the run still "completes"
    # with no trades. Flag the likely cause so an edit bug isn't read as "no
    # signal" — the traceback is in the streamed log above.
    if summary["positions_total"] == 0:
        print(
            "[dev] note: 0 positions opened. If you just edited the strategy, "
            "scan the log above for [ERROR] lines — a raised exception in a "
            "handler is logged (not fatal) and suppresses trading.",
            file=sys.stderr,
        )
    return 0


def _watch_loop(rc: runner.DevRunConfig, watch_path: Path) -> int:
    print(
        f"[dev] watching {watch_path} — edit + save to replay, Ctrl-C to stop.",
    )
    # A5: only the strategy + its config module hot-reload. Edits to shared deps
    # (strategies.shared.*) stay cached — re-run `ntv3 dev` to pick those up.
    print(
        "[dev] note: hot-reload re-imports only the strategy + config module; "
        "edits to shared modules need a fresh `ntv3 dev` run.",
    )
    last_mtime = _safe_mtime(watch_path)
    _run_once_reporting(rc)
    try:
        while True:
            time.sleep(_POLL_SECONDS)
            mtime = _safe_mtime(watch_path)
            if mtime is not None and mtime != last_mtime:
                last_mtime = mtime
                print(f"\n[dev] change detected in {watch_path.name} — replaying…\n")
                _run_once_reporting(rc)
    except KeyboardInterrupt:
        print("\n[dev] stopped.")
        return 0


# --------------------------------------------------------------------------- #
# hot-reload plumbing
# --------------------------------------------------------------------------- #
def _strategy_module_name(rc: runner.DevRunConfig) -> str:
    return rc.spec.strategy_path.partition(":")[0]


def _strategy_source_path(rc: runner.DevRunConfig, ns_repo: Path) -> Path:
    """Resolve the on-disk file of the strategy module (the watch target)."""
    module_name = _strategy_module_name(rc)
    candidate = ns_repo / (module_name.replace(".", "/") + ".py")
    if candidate.exists():
        return candidate
    # Fall back to importing and reading __file__ (e.g. namespace edge cases).
    runner._import_or_raise(rc.spec.strategy_path, ns_repo)
    mod = sys.modules.get(module_name)
    f = getattr(mod, "__file__", None) if mod else None
    if f:
        return Path(f)
    raise runner.DevRunError(
        f"Could not locate the source file for {module_name!r} under {ns_repo}."
    )


def _purge_strategy_modules(rc: runner.DevRunConfig) -> None:
    """Drop the strategy + config modules from sys.modules so the next run
    re-imports the edited file. Shared infra (strategies.shared.*) stays cached.
    """
    targets = {
        _strategy_module_name(rc),
        rc.spec.config_path.partition(":")[0],
    }
    for name in targets:
        sys.modules.pop(name, None)
    importlib.invalidate_caches()


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _split_symbols(raw: Optional[str]) -> Optional[List[str]]:
    if not raw:
        return None
    syms = [s.strip().upper() for s in raw.split(",") if s.strip()]
    return syms or None


def _safe_mtime(path: Path) -> Optional[float]:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def _print_aliases() -> None:
    print("Built-in dev strategies:")
    for alias in sorted(runner.DEV_ALIASES):
        print(f"  {alias}")
    print("\nRun one with:  ntv3 dev s99-demo")
    print("Or any offline-safe strategy:  "
          "ntv3 dev --strategy-path module:Class --config-path module:ConfigClass")
