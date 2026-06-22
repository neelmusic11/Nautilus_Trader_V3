"""ntv3 CLI dispatcher.

Top-level argparse wiring: routes `ntv3 <subcommand> ...` to the
corresponding subcommand module. Subcommands live under their own
sub-packages (e.g. `ntv3.strategy`) so the surface stays organized.
The read-only lifecycle verbs (`list`/`status`/`logs`) landed in Phase B+
(BP-001); the mutating verbs (`restart`/`pause`/…) land with BP-002.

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
1  — user error (missing arg, unknown template, bad alias, etc.)
2  — system error (template/strategies directory not found, permission denied, etc.)
"""
from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from ntv3 import __version__


def _register_strategy_subcommands(strategy_subparsers: argparse._SubParsersAction) -> None:
    """Wire the `strategy` verbs: new / validate / deploy / gen-template +
    the BP-001 read-only lifecycle verbs list / status / logs."""
    # Import inside the function so a broken subcommand module can't
    # crash the whole CLI at startup. Each subcommand handles its own
    # errors and returns an exit code.
    from ntv3.strategy import new as strategy_new
    from ntv3.strategy import validate as strategy_validate
    from ntv3.strategy import deploy as strategy_deploy
    from ntv3.strategy import gen_template as strategy_gen_template
    from ntv3.strategy import list_strategies as strategy_list
    from ntv3.strategy import status_strategies as strategy_status
    from ntv3.strategy import logs_strategies as strategy_logs
    from ntv3.strategy import restart_strategies as strategy_restart
    from ntv3.strategy import pause_strategies as strategy_pause
    from ntv3.strategy import resume_strategies as strategy_resume
    from ntv3.strategy import forceexit_strategies as strategy_forceexit

    strategy_new.register_subparser(strategy_subparsers)
    strategy_validate.register_subparser(strategy_subparsers)
    strategy_deploy.register_subparser(strategy_subparsers)
    strategy_gen_template.register_subparser(strategy_subparsers)
    # BP-001 (Phase B+) read-only lifecycle: `list` (inventory), `status`
    # (live Docker/runtime state), `logs` (host log tail). All read-only —
    # no command execution, no mutation.
    strategy_list.register_subparser(strategy_subparsers)
    strategy_status.register_subparser(strategy_subparsers)
    strategy_logs.register_subparser(strategy_subparsers)
    # BP-002 (Phase B+) mutating lifecycle: `restart` (Docker restart via the
    # manager admin endpoint), `pause`/`resume` (entry pause via the Phase 15
    # command bus), `force-exit` (live close orders, typed-confirmation gated).
    # Each is a thin wrapper over an EXISTING manager endpoint.
    strategy_restart.register_subparser(strategy_subparsers)
    strategy_pause.register_subparser(strategy_subparsers)
    strategy_resume.register_subparser(strategy_subparsers)
    strategy_forceexit.register_subparser(strategy_subparsers)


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
        help="strategy authoring, validation, deploy, and read-only lifecycle",
    )
    strategy_subparsers = strategy_parser.add_subparsers(
        dest="verb",
        title="verbs",
    )
    _register_strategy_subcommands(strategy_subparsers)

    # `dev` area (BP-005 / LD-B+4) — run a strategy locally against a synthetic
    # feed with hot-reload. Single top-level verb (`ntv3 dev <strategy>`), no
    # sub-verbs. Imported lazily so a broken dev module can't crash the CLI.
    from ntv3.dev import command as dev_command
    dev_command.register_subparser(subparsers)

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
