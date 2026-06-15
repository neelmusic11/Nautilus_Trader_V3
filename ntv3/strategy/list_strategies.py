"""ntv3 strategy list — read-only inventory of deployed strategy overlays.

BP-001 (Phase B+) first verb: enumerate the strategy overlays in
`strategies.d/*.yml` (the compose overlays that define what is deployed)
and print a stable table of alias · service · container · strategy_id ·
config. This is the deployed *inventory*; live runtime state (running /
stopped / health) is the separate `status` verb.

READ-ONLY CONTRACT (BP-001): this command never executes a docker/compose
command, never mutates a config, never touches the venue or PG. It only
reads the overlay files already on disk. No live dependency — it works
during the blackout (it reports what *would* run, not what is running).

Exit codes: 0 ok · 2 system error (strategies.d not found / unreadable).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Optional

import yaml

# Repo root = three parents up from this file (ntv3/strategy/list_strategies.py
# → ntv3/strategy → ntv3 → <repo>). Overridable via --root for tests.
_DEFAULT_ROOT = Path(__file__).resolve().parents[2]

_CONFIG_RE = re.compile(r"--config\s+(\S+)")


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


def _overlay_row(path: Path) -> Optional[dict]:
    """Parse one strategies.d/<alias>.yml overlay into a summary row.

    Returns None (with a stderr note) if the overlay is unreadable or not a
    compose mapping — one broken overlay must not blank the whole listing.
    """
    try:
        text = path.read_text()
        doc = yaml.safe_load(text) or {}
    except (OSError, yaml.YAMLError) as e:  # noqa: PERF203 — per-file isolation
        print(f"  ! {path.name}: unreadable ({type(e).__name__})", file=sys.stderr)
        return None
    services = doc.get("services") if isinstance(doc, dict) else None
    if not isinstance(services, dict) or not services:
        print(f"  ! {path.name}: no compose `services` block — skipped",
              file=sys.stderr)
        return None
    # One overlay defines exactly one strategy service.
    service = next(iter(services))
    svc = services.get(service) or {}
    labels = svc.get("labels") or {}
    if isinstance(labels, list):  # compose allows list-form "k=v" labels
        labels = dict(
            (kv.split("=", 1) + [""])[:2] for kv in labels if isinstance(kv, str)
        )
    strategy_id = str(labels.get("nautilus.strategy_id") or "").strip() or "—"
    m = _CONFIG_RE.search(text)
    config = m.group(1) if m else "—"
    return {
        "alias": path.stem,
        "service": str(service),
        "container": str(svc.get("container_name") or "—"),
        "strategy_id": strategy_id,
        "config": config,
    }


def run(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser() if getattr(args, "root", None) else _DEFAULT_ROOT
    strategies_d = root / "strategies.d"
    if not strategies_d.is_dir():
        print(
            f"No strategies.d/ directory under {root}. Pass --root to point at "
            f"the NT-V3 repo, or deploy a strategy first.",
            file=sys.stderr,
        )
        return 2

    overlays = sorted(strategies_d.glob("*.yml"))
    rows = [r for r in (_overlay_row(p) for p in overlays) if r is not None]
    if not rows:
        print("No deployed strategy overlays found in strategies.d/.")
        return 0

    # Stable, alias-sorted table.
    rows.sort(key=lambda r: r["alias"])
    w_alias = max(len("ALIAS"), *(len(r["alias"]) for r in rows))
    w_sid = max(len("STRATEGY_ID"), *(len(r["strategy_id"]) for r in rows))
    print(f"{'ALIAS':<{w_alias}}  {'STRATEGY_ID':<{w_sid}}  CONFIG")
    for r in rows:
        print(f"{r['alias']:<{w_alias}}  {r['strategy_id']:<{w_sid}}  {r['config']}")
    print(f"\n{len(rows)} deployed strategy overlay(s) in {strategies_d}")
    return 0
