"""ntv3 CLI dispatcher.

Top-level argparse wiring: routes `ntv3 <subcommand> ...` to the
corresponding subcommand module. Subcommands live under their own
sub-packages (e.g. `ntv3.strategy`) so the surface stays organized
as `strategy`, `dev`, and the lifecycle verbs land in Phase B+.

Adding a new subcommand
=======================
1. Create a new module under `ntv3/<area>/<verb>.py` with a
   `register_subparser(subparsers)` function and a
   `run(args) -> int` function.
2. Register it in `_register_<area>_subcommands` below.
3. Add a behavioural test in `tests/test_ntv3_cli.py`.

Exit codes
==========
0  — success
1  — user error (missing arg, unknown template, etc.)
2  — system error (template directory not found, permission denied, etc.)
3  — feature not yet implemented (validate / deploy stubs)
"""
from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from ntv3 import __version__


def _register_strategy_subcommands(strategy_subparsers: argparse._SubParsersAction) -> None:
    """Wire the `strategy new / validate / deploy` subcommands."""
    # Import inside the function so a broken subcommand module can't
    # crash the whole CLI at startup. Each subcommand handles its own
    # errors and returns an exit code.
    from ntv3.strategy import new as strategy_new
    from ntv3.strategy import validate as strategy_validate
    from ntv3.strategy import deploy as strategy_deploy
    from ntv3.strategy import gen_template as strategy_gen_template
    from ntv3.strategy import list_strategies as strategy_list

    strategy_new.register_subparser(strategy_subparsers)
    strategy_validate.register_subparser(strategy_subparsers)
    strategy_deploy.register_subparser(strategy_subparsers)
    strategy_gen_template.register_subparser(strategy_subparsers)
    # BP-001 (Phase B+) read-only lifecycle: `list` (inventory) shipped;
    # `status` / `logs` land next (runtime sources).
    strategy_list.register_subparser(strategy_subparsers)


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level argparse tree. Exposed for tests."""
    parser = argparse.ArgumentParser(
        prog="ntv3",
        description=(
            "NT-V3 operator CLI. Authoring + validation + deploy for "
            "strategies. See docs/PHASE_B_README.md §B.1 for context."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"ntv3 {__version__}",
    )

    subparsers = parser.add_subparsers(
        dest="area",
        title="areas",
        description="High-level subcommand groups.",
    )

    # `strategy` area — the only area in the B.1.T2 MVP. `dev` lands
    # in B+ via LD-B+4 (simulated market + hot-reload).
    strategy_parser = subparsers.add_parser(
        "strategy",
        help="strategy authoring + validation + deploy",
    )
    strategy_subparsers = strategy_parser.add_subparsers(
        dest="verb",
        title="verbs",
    )
    _register_strategy_subcommands(strategy_subparsers)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Parse argv and dispatch. Returns the exit code.

    `argv` defaults to `sys.argv[1:]` when None. Pass an explicit list
    in tests so pytest can drive the CLI without subprocess overhead.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    # No area → print help + exit 0. This matches `git`'s ergonomics.
    if not getattr(args, "area", None):
        parser.print_help()
        return 0
    if args.area == "strategy" and not getattr(args, "verb", None):
        # `ntv3 strategy` with no verb — print strategy help.
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                strategy_subparser = action.choices.get("strategy")
                if strategy_subparser is not None:
                    strategy_subparser.print_help()
                    return 0

    # Each subcommand has stored its handler on args.func via
    # set_defaults(func=...) in register_subparser. Run it.
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 1
    return int(func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
