"""`ntv3 strategy deploy` — stub for B.1.T2.c.

The full implementation:
  1. Writes the strategies.d/<slot>.yml overlay (Compose service block)
     from the strategy's strategy_config.yaml + the canonical template.
  2. Validates that the secrets the strategy needs are mounted.
  3. Issues `bash scripts/fleet-restart.sh --recreate --service <slot>`
     so the new container picks up the overlay.

Lands as B.1.T2.c in a follow-up PR. Until then this stub returns
exit 3 (feature not yet implemented) with a clear pointer.
"""
from __future__ import annotations

import argparse
import sys


_NOT_IMPLEMENTED_MSG = (
    "The deploy command is not yet implemented; it ships as B.1.T2.c in "
    "a follow-up pull request. Until then, deploy a new strategy "
    "manually:\n"
    "  1. Add a Compose overlay for the strategy at "
    "strategies.d/<slot>.yml in the NT-V3 repository.\n"
    "  2. Make sure the secrets the strategy needs are mounted in the "
    "overlay (see strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example for "
    "the canonical secret set).\n"
    "  3. Restart the fleet with the sequential throttle:\n"
    "       bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware\n"
    "See docs/PHASE_B_README.md (section \"B.1 — The tooling "
    "foundation\") for the canonical deploy workflow."
)


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "deploy",
        help="bake overlay + restart container for a strategy (stub)",
    )
    p.add_argument("alias", help="snake_case strategy alias")
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    print(_NOT_IMPLEMENTED_MSG, file=sys.stderr)
    print(f"Strategy alias supplied: {args.alias}", file=sys.stderr)
    return 3
