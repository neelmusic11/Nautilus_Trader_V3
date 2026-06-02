"""`ntv3 strategy validate` — stub for B.1.T2.b.

The full implementation runs the 6 authoring checks listed in canonical
plan §5.1.2 IMP-2:
  1. importability
  2. dataclass field parity (cfg fields match the strategy_config.yaml keys)
  3. gate registry agreement
  4. MRO conformance (5-mixin canonical order)
  5. signature checks (cross-strategy shared-mixin signatures match)
  6. smoke import (the strategy file imports cleanly in a subprocess)

Each of these checks already exists as a CI gate (see `tests/test_w_*`,
`tests/test_shared_mixin_signatures.py`) — `ntv3 strategy validate`
will call into those at strategy authoring time so the operator gets
the same feedback locally that CI gives at merge time.

Lands as B.1.T2.b in a follow-up PR. Until then this stub returns
exit 3 (feature not yet implemented) with a clear pointer.
"""
from __future__ import annotations

import argparse
import sys


_NOT_IMPLEMENTED_MSG = (
    "The validate command is not yet implemented; it ships as B.1.T2.b "
    "in a follow-up pull request. See docs/PHASE_B_README.md (section "
    "\"B.1 — The tooling foundation\") for the six checks this command "
    "will run. Until then, the same checks already run in CI via "
    "tests/test_w_*.py and tests/test_shared_mixin_signatures.py — push "
    "a draft pull request to see those results."
)


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "validate",
        help="run the 6 authoring checks against a strategy (stub)",
    )
    p.add_argument("alias", help="snake_case strategy alias")
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    print(_NOT_IMPLEMENTED_MSG, file=sys.stderr)
    print(f"Strategy alias supplied: {args.alias}", file=sys.stderr)
    return 3
