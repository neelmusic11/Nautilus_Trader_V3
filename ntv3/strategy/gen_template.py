"""`ntv3 strategy gen-template` — generate the canonical config superset (B.1.T3).

Generates ONE template that is the superset of every fleet strategy's config
fields (introspected natively from the live `msgspec.Struct` Config classes).
Each strategy config is a subset of it. Design:
docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md.

The template is a generated build artifact — regenerate wholesale; never
hand-edit. This command does NOT touch the live per-strategy configs.

Exit codes:
  0 — template written (or, with --check, up to date)
  1 — with --check: the on-disk template is stale or missing
  2 — could not run (strategies repo not found; no fleet configs)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from nui.sdk.config_superset import discover_fleet_configs, render_superset
from ntv3.strategy.new import _resolve_strategies_repo

# Canonical location of the generated template inside the strategies repo.
_CANONICAL_REL = Path("strategies") / "CANONICAL_CONFIG_SUPERSET.yaml"


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "gen-template",
        help="generate the canonical config superset template",
    )
    p.add_argument(
        "--out",
        help="output path (default: <strategies-repo>/strategies/"
        "CANONICAL_CONFIG_SUPERSET.yaml)",
    )
    p.add_argument(
        "--check", action="store_true",
        help="exit 1 if the on-disk template is stale vs the live Configs "
        "(no write) — a CI guard that the committed template tracks the code",
    )
    p.add_argument("--strategies-repo", help="path to the Nautilus_Strategies repo")
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    try:
        return _gen(args)
    except Exception as e:  # noqa: BLE001 — last-resort operator guard
        print(
            f"Could not generate the config template: an unexpected error "
            f"occurred ({type(e).__name__}: {e}).",
            file=sys.stderr,
        )
        return 2


def _gen(args: argparse.Namespace) -> int:
    ns_repo = _resolve_strategies_repo(args.strategies_repo)
    if ns_repo is None:
        print(
            "Could not find the Nautilus_Strategies repo. Pass "
            "--strategies-repo, set NTV3_STRATEGIES_REPO, or place it at "
            "/home/neelesh/Nautilus_Strategies.",
            file=sys.stderr,
        )
        return 2

    configs = discover_fleet_configs(ns_repo)
    if not configs:
        print(
            f"No fleet config classes resolved under {ns_repo}/strategies. "
            f"Nothing to generate.",
            file=sys.stderr,
        )
        return 2

    rendered = render_superset(configs)
    out = Path(args.out) if args.out else ns_repo / _CANONICAL_REL
    n_tags = len({tag for _, tag in configs})

    if args.check:
        if not out.exists():
            print(
                f"{out} does not exist. Run `ntv3 strategy gen-template` to "
                f"create it.",
                file=sys.stderr,
            )
            return 1
        if out.read_text(encoding="utf-8") != rendered:
            print(
                f"{out} is STALE — it differs from a fresh render (a Config "
                f"change, or formatting drift in the committed file). "
                f"Regenerate with `ntv3 strategy gen-template`.",
                file=sys.stderr,
            )
            return 1
        print(f"{out} is up to date (superset of {n_tags} strategies).")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8")
    print(
        f"Wrote {out} — canonical config superset of {n_tags} strategies "
        f"({len(rendered.splitlines())} lines). Each strategy config is a "
        f"subset of this template."
    )
    return 0
