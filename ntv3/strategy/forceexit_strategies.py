"""ntv3 strategy force-exit — submit live close orders for a deployed strategy.

BP-002 (Phase B+) mutating verb. Thin wrapper around the EXISTING manager
endpoint `POST /api/v1/strategies/{sid}/forceexit`, which funnels into the
Phase 15 canonical command ingress and the force_exit lifecycle (CLOSE_ALL /
CLOSE_POSITION). This is the only fully-wired lifecycle command (M-CL3).

LIVE MONEY: this submits real close orders. Per the 2026-06-19 operator
checkpoint the verb requires a scope-aware typed confirmation before it sends
anything (type `CLOSE-ALL` for a close-all, the alias for a single-position
close); `--yes` bypasses the prompt for scripted use. With no terminal and no
`--yes`, it refuses rather than send unconfirmed. (The spec's IMP-2
`production_operator` role does not yet exist manager-side — `_require_authed`
is a flat authed check — so this typed-confirmation gate is the interim control
for the live-money surface.)

Scope (faithful to the endpoint's primitives — no symbol→tradeid resolver):
  --all              close every open position for the strategy (CLOSE_ALL)
  --tradeid N        close one position by its trade row id (CLOSE_POSITION);
                     --symbol may be given when the id is not resolvable.

Exit codes: see _lifecycle (plus 1 for a declined/unconfirmable confirmation).
"""
from __future__ import annotations

import argparse
import sys

from ntv3.strategy import _lifecycle, _manager_client


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "force-exit",
        help="submit live close orders for a deployed strategy (mutating, LIVE money)",
        description=(
            "Submit live close orders via the manager force_exit command. Closes "
            "all open positions (--all) or one position by trade id (--tradeid). "
            "Requires typed confirmation unless --yes is given."
        ),
    )
    p.add_argument("alias", help="the strategy overlay to force-exit (strategies.d/<alias>.yml stem).")
    scope = p.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", action="store_true", help="close every open position for the strategy.")
    scope.add_argument("--tradeid", default=None, help="close one position by its trade row id.")
    p.add_argument("--symbol", default=None, help="symbol for a --tradeid close when not resolvable (e.g. BTCUSDT); ignored with --all.")
    p.add_argument("--yes", action="store_true", help="skip the typed confirmation (for scripted use).")
    p.add_argument("--root", default=None, help="NT-V3 repo root (defaults to the package's repo).")
    _manager_client.add_connection_args(p)
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    from ntv3.strategy import _overlays

    return _overlays.guarded("force-exit the strategy", _run, args)


def _confirm(scope_desc: str, confirm_token: str, assume_yes: bool) -> bool:
    """Scope-aware typed-confirmation gate for a live close. True → proceed.

    The operator must type `confirm_token` exactly — `CLOSE-ALL` for a
    close-all, the alias for a single-position close. A scope-blind gate (always
    retype the alias) let a close-all be confirmed while the operator believed
    they were closing one position (audit F1); the close-all therefore demands a
    distinct, scope-encoding token. All prompting goes to stderr (audit F7) so a
    piped stdout can't hide the live-money warning.
    """
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print(
            "Refusing to force-exit without confirmation: stdin is not a "
            "terminal. Re-run with --yes to confirm in a non-interactive context.",
            file=sys.stderr,
        )
        return False
    # Both the warning AND the prompt go to stderr (audit F7/L1): builtin
    # input(prompt) writes its prompt to stdout, which a pipe could hide — so
    # write the prompt ourselves and read with a bare input().
    print(f"This will submit LIVE close orders for {scope_desc}.", file=sys.stderr)
    print(f"Type {confirm_token!r} to confirm: ", end="", file=sys.stderr, flush=True)
    try:
        resp = input().strip()
    except EOFError:
        resp = ""
    if resp != confirm_token:
        print("Confirmation did not match; aborting. No command was sent.", file=sys.stderr)
        return False
    return True


def _render_success(res: _manager_client.CallResult, queued_desc: str, alias: str, sid: str) -> str:
    """Render the force-exit outcome, verifying the 2xx body actually queued a
    command (audit F5). `enqueue` never soft-fails — it returns a command_id or
    the call is non-2xx — so a 2xx WITHOUT a command_id is anomalous and must
    not be reported as success on a live-money verb."""
    cmd = res.data.get("command") if isinstance(res.data, dict) else None
    cid = cmd.get("command_id") if isinstance(cmd, dict) else None
    if cid is None:
        raise _lifecycle.ResultRejected(
            f"The manager returned HTTP {res.status} but the response carried no "
            f"command id, so the force-exit may NOT have been queued (body: "
            f"{res.data!r}). Verify open positions with `ntv3 strategy status` or "
            f"the dashboard before retrying."
        )
    deduped = bool(cmd.get("deduped"))
    note = " — matched an in-flight force-exit, not re-sent" if deduped else ""
    # "queued" is the truthful word: enqueue means accepted into the durable
    # command bus, NOT executed. Submission to NT/venue is fully async and can
    # still be denied/rejected later, so the operator is told to verify.
    return (
        f"Force-exit ENQUEUED for {queued_desc} on '{alias}' (command {cid}, to "
        f"{sid}){note}. This queues the close; submission is async — confirm it "
        f"completed with `ntv3 strategy status` or the dashboard."
    )


def _run(args: argparse.Namespace) -> int:
    row, code = _lifecycle.resolve_alias_row(args)
    if row is None:
        return code
    sid, code = _lifecycle.require_sid(row)
    if sid is None:
        return code

    if args.all:
        # tradeid="all" (string) is the ONLY close-all trigger end-to-end (SDK
        # resolve_force_exit_targets / manager CLOSE_ALL) — it must come from
        # --all, never from --tradeid (audit F1).
        body = {"tradeid": "all"}
        scope_desc = f"ALL open positions on '{args.alias}'"
        queued_desc = "all open positions"
        confirm_token = "CLOSE-ALL"
    else:
        # A single-position close keys on an integer trade row id. Reject any
        # non-integer here so `--tradeid all` cannot smuggle a fleet-flatten past
        # the mutually-exclusive group (audit F1, CRITICAL).
        raw = str(args.tradeid).strip()
        # isascii() guards against unicode digits — '²'.isdigit() is True but
        # int('²') raises; '٢'.isdigit() is True and int() coerces it (L3).
        if not (raw.isascii() and raw.isdigit()) or int(raw) <= 0:
            print(
                f"--tradeid must be a positive integer trade row id (got "
                f"{args.tradeid!r}). To close every open position, use --all.",
                file=sys.stderr,
            )
            return 1
        body = {"tradeid": raw}
        if args.symbol:
            body["symbol"] = args.symbol.strip().upper()
        sym = f" ({body['symbol']})" if args.symbol else ""
        scope_desc = f"trade {raw}{sym} on '{args.alias}'"
        queued_desc = f"trade {raw}{sym}"
        confirm_token = args.alias

    if not _confirm(scope_desc, confirm_token, args.yes):
        return 1

    return _lifecycle.post_and_report(
        args,
        path=f"/api/v1/strategies/{sid}/forceexit",
        body=body,
        success=lambda res: _render_success(res, queued_desc, args.alias, sid),
    )
