"""ntv3 strategy restart — Docker-level restart of a deployed strategy.

BP-002 (Phase B+) mutating verb. Thin wrapper around the EXISTING manager
endpoint `POST /api/v1/admin/container/{name}/restart`, which proxies a
`restart` to the Docker daemon (decided 2026-06-19: container restart, not a
cooperative stop+start — matches the dashboard and the A4.T5 shim). The
strategy's own safe-boot sequence handles re-arming on the way back up.

MUTATING: this restarts a live container. It does not flatten positions; the
strategy reconciles open positions on boot via the bridge.

Exit codes: see _lifecycle.
"""
from __future__ import annotations

import argparse

from ntv3.strategy import _lifecycle, _manager_client


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "restart",
        help="restart a deployed strategy's container (mutating)",
        description=(
            "Restart a deployed strategy's Docker container via the manager. The "
            "strategy re-arms through its normal safe-boot on the way back up."
        ),
    )
    p.add_argument(
        "alias",
        help="the strategy overlay to restart (the strategies.d/<alias>.yml stem).",
    )
    p.add_argument(
        "--root",
        default=None,
        help="NT-V3 repo root (defaults to the installed package's repo).",
    )
    _manager_client.add_connection_args(p)
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    from ntv3.strategy import _overlays

    return _overlays.guarded("restart the strategy", _run, args)


def _run(args: argparse.Namespace) -> int:
    row, code = _lifecycle.resolve_alias_row(args)
    if row is None:
        return code
    container, code = _lifecycle.require_container(row)
    if container is None:
        return code
    return _lifecycle.post_and_report(
        args,
        path=f"/api/v1/admin/container/{container}/restart",
        body=None,
        success=lambda res: f"Restarted '{args.alias}' (container {container}).",
    )
