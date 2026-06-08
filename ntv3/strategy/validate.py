"""`ntv3 strategy validate <alias>` — run the 6 authoring checks locally.

B.1.T2.b. Gives the operator, at strategy-authoring time, the same feedback CI
gives at merge time. The check logic is the single source of truth in
``nui/sdk/strategy_checks.py`` — the same functions the CI gates call.

The 6 checks (canonical plan §5.1.2):

  1. gate uniformity          (this strategy)
  2. strategy_id derivation   (this strategy)
  3. MRO snapshot             (this strategy)
  4. forbid_unknown_fields    (this strategy)
  5. mixin signature snapshot (fleet-wide invariant)
  6. DSN-loader uniqueness    (fleet-wide invariant)

Checks 5 and 6 validate shared infrastructure, not the named strategy. They are
run and reported, but labelled "fleet-wide" so a failure there is understood as
not specific to the strategy being authored.

Exit codes:
  0 — all 6 checks passed
  1 — at least one check failed (the strategy / fleet has a problem to fix)
  2 — could not run (unknown alias, or a strategy artifact could not be loaded)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from nui.sdk.strategy_checks import (
    NS_REPO_DEFAULT,
    NT_V3_ROOT_DEFAULT,
    AliasResolutionError,
    CheckResult,
    check_canonical_mro,
    check_dsn_provisioning,
    check_forbid_unknown_fields,
    check_gate_uniformity,
    check_mixin_signatures,
    check_strategy_id_agreement,
    resolve_alias,
)

_SNAPSHOT_REL = Path("tests") / "snapshots" / "mixin_signatures.json"
_COMPOSE_REL = Path("docker-compose.yml")


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "validate",
        help="run the 6 authoring checks against a strategy",
    )
    p.add_argument("alias", help="strategy alias (the strategies.d/<alias>.yml stem)")
    p.set_defaults(func=run)


def _safe(name: str, scope: str, fn) -> CheckResult:
    """Run a check, converting any unexpected exception into a failed result.

    A single check raising (e.g. a strategy module that won't import) must not
    crash the whole command — the operator still wants to see the other checks.
    """
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 — deliberate: report, don't crash
        return CheckResult(
            name, scope, False,
            f"check could not run: {type(e).__name__}: {e}",
        )


def _print_result(result: CheckResult) -> None:
    label = " (fleet-wide)" if result.scope == "fleet" else ""
    status = "PASS" if result.passed else "FAIL"
    print(f"  {status}  {result.name}{label} — {result.summary}")
    if not result.passed:
        for line in result.details:
            # Indent detail lines under the failing check for readability.
            for sub in line.splitlines():
                print(f"          {sub}")


def run(args: argparse.Namespace) -> int:
    """CLI entry point with a last-resort operator guard.

    Any unexpected error that slips past the inner handling (a malformed
    artifact, a check raising before `_safe`, etc.) is reported as a plain
    "could not run" line and exit 2 — the operator never sees a raw traceback.
    """
    alias: str = args.alias
    try:
        return _validate(alias)
    except Exception as e:  # noqa: BLE001 — last-resort operator guard
        print(
            f"Cannot validate '{alias}': an unexpected error occurred "
            f"({type(e).__name__}: {e}).",
            file=sys.stderr,
        )
        return 2


def _validate(alias: str) -> int:
    nt_v3_root = NT_V3_ROOT_DEFAULT
    ns_repo = NS_REPO_DEFAULT

    # 1. Resolve the alias to its artifacts. A resolution failure is a "could
    #    not run" condition (exit 2), distinct from a check failure (exit 1).
    try:
        resolved = resolve_alias(alias, nt_v3_root, ns_repo)
    except AliasResolutionError as e:
        print(f"Cannot validate '{alias}': {e}", file=sys.stderr)
        return 2

    print(
        f"Validating strategy '{alias}' "
        f"({resolved.strategy_cls.__name__})...\n"
    )

    # Load the committed mixin-signature snapshot + locate compose for the two
    # fleet-wide checks.
    snapshot_path = nt_v3_root / _SNAPSHOT_REL
    snapshot: dict = {}
    if snapshot_path.exists():
        try:
            snapshot = json.loads(snapshot_path.read_text())
        except (OSError, json.JSONDecodeError) as e:
            print(
                f"Warning: could not read mixin-signature snapshot "
                f"({type(e).__name__}: {e}); the snapshot check will report "
                f"it as missing.",
                file=sys.stderr,
            )
    compose_file = nt_v3_root / _COMPOSE_REL

    # 2. Run all 6 checks. The 4 alias-scoped first, then the 2 fleet-wide.
    results = [
        _safe("gate uniformity", "alias",
              lambda: check_gate_uniformity(resolved.strategy_yaml_path)),
        _safe("strategy_id derivation", "alias",
              lambda: check_strategy_id_agreement(resolved.overlay_path, ns_repo)),
        _safe("MRO snapshot", "alias",
              lambda: check_canonical_mro(resolved.strategy_cls)),
        _safe("forbid_unknown_fields", "alias",
              lambda: check_forbid_unknown_fields(resolved.config_cls)),
        _safe("mixin signature snapshot", "fleet",
              lambda: check_mixin_signatures(snapshot, ns_repo)),
        _safe("DSN-loader uniqueness", "fleet",
              lambda: check_dsn_provisioning(compose_file)),
    ]

    for result in results:
        _print_result(result)

    failed = [r for r in results if not r.passed]
    print()
    if not failed:
        print(f"All {len(results)} checks passed. Strategy '{alias}' is ready to deploy.")
        return 0

    print(
        f"{len(failed)} of {len(results)} checks failed for '{alias}'. "
        f"Fix the items above and re-run `ntv3 strategy validate {alias}`."
    )
    return 1
