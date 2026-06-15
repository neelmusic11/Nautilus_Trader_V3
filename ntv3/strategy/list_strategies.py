"""ntv3 strategy list — read-only inventory of deployed strategy overlays.

BP-001 (Phase B+) first verb: enumerate the strategy overlays in
`strategies.d/*.yml` (the compose overlays that define what is deployed)
and print a stable table of alias · strategy_id · config. This is the
deployed *inventory*; live runtime state (running / stopped / health) is the
separate `status` verb.

READ-ONLY CONTRACT (BP-001): this command never executes a docker/compose
command, never mutates a config, never touches the venue or PG. It only
reads the overlay files already on disk. No live dependency — it works
during the blackout (it reports what *would* run, not what is running).

Exit codes: 0 ok · 2 system error (strategies.d not found / unreadable).
"""
from __future__ import annotations

import argparse
import sys

from ntv3.strategy import _overlays


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "list",
        help="list deployed strategy overlays (read-only inventory)",
        description=(
            "Read-only inventory of the strategy overlays in strategies.d/. "
            "Shows what is wired to deploy; use `status` for live runtime state."
        ),
    )
    p.add_argument(
        "--root",
        default=None,
        help="NT-V3 repo root (defaults to the installed package's repo).",
    )
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    return _overlays.guarded("list deployed strategies", _run, args)


def _run(args: argparse.Namespace) -> int:
    root = _overlays.resolve_root(getattr(args, "root", None))
    try:
        rows = _overlays.read_inventory(root)
    except FileNotFoundError:
        print(
            f"No strategies.d/ directory under {root}. Pass --root to point at "
            f"the NT-V3 repo, or deploy a strategy first.",
            file=sys.stderr,
        )
        return 2

    if not rows:
        print("No deployed strategy overlays found in strategies.d/.")
        return 0

    w_alias = max(len("ALIAS"), *(len(r["alias"]) for r in rows))
    w_sid = max(len("STRATEGY_ID"), *(len(r["strategy_id"]) for r in rows))
    print(f"{'ALIAS':<{w_alias}}  {'STRATEGY_ID':<{w_sid}}  CONFIG")
    for r in rows:
        print(f"{r['alias']:<{w_alias}}  {r['strategy_id']:<{w_sid}}  {r['config']}")
    print(f"\n{len(rows)} deployed strategy overlay(s) in {root / 'strategies.d'}")
    return 0
