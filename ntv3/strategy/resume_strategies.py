"""ntv3 strategy resume — resume new entries for a deployed strategy.

BP-002 (Phase B+) mutating verb. Mirror of `pause`: a thin wrapper around the
EXISTING manager endpoint `POST /api/v1/strategies/{sid}/resume`, which funnels
into the Phase 15 canonical `enqueue_command` ingress (command="resume"). The
manager rejects the call with 409 if the strategy does not declare
`cap_pause_entries`; that rejection is surfaced verbatim.

Exit codes: see _lifecycle.
"""
from __future__ import annotations

import argparse

from ntv3.strategy import _lifecycle, _manager_client


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "resume",
        help="resume new entries for a deployed strategy (mutating)",
        description=(
            "Resume new entries for a previously-paused strategy via the manager "
            "command bus."
        ),
    )
    p.add_argument("alias", help="the strategy overlay to resume (strategies.d/<alias>.yml stem).")
    p.add_argument("--root", default=None, help="NT-V3 repo root (defaults to the package's repo).")
    _manager_client.add_connection_args(p)
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    from ntv3.strategy import _overlays

    return _overlays.guarded("resume the strategy", _run, args)


def _run(args: argparse.Namespace) -> int:
    row, code = _lifecycle.resolve_alias_row(args)
    if row is None:
        return code
    sid, code = _lifecycle.require_sid(row)
    if sid is None:
        return code
    return _lifecycle.post_and_report(
        args,
        path=f"/api/v1/strategies/{sid}/resume",
        body={},
        success=lambda res: f"Resumed new entries for '{args.alias}' (queued to {sid}).",
    )
