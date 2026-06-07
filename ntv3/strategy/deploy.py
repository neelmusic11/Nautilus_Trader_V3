"""`ntv3 strategy deploy <alias>` — generate a Compose overlay for a strategy.

B.1.T2.c. Turns an authored strategy (from `ntv3 strategy new` + edited) into a
runnable fleet member by:

  1. Generating the `strategies.d/<service>.yml` Compose overlay from the
     committed template (`_TEMPLATE_DO_NOT_RUN.yml.example`), filling the
     REPLACE_ME markers from the strategy's `strategy_config.yaml`.
  2. Creating the per-strategy host log directory `logs/<service>/`.
  3. Running the 6 authoring checks (`ntv3 strategy validate`) against the new
     overlay and ABORTING (rolling back the overlay) if any fail — unless
     `--force`.
  4. Printing the exact rate-aware `fleet-restart.sh` command to bring the
     container up — or running it directly when `--restart` is given.

Design decisions (operator-confirmed, B.1.T2.c):
- **Prepare + opt-in restart.** deploy is idempotent and does NOT start a live
  container unless `--restart` is passed. By default it prints the command.
- **Gate on validate; `--force` overrides.** A strategy CI would reject does not
  deploy silently.
- **No PG write.** Strategies self-register into the `strategies` table at boot
  via the existing `client.py` ON CONFLICT upsert; deploy does not duplicate it.
- **demo-only MVP.** `--env live` is refused until the IMP-2 production-operator
  role lands in Phase B+.

Exit codes:
  0 — overlay generated (+ validated, + restarted if requested)
  1 — user error (overlay already exists without --force; validation failed)
  2 — could not run (strategies repo / config not found; --env live)
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

import yaml

from nui.sdk.strategy_checks import NT_V3_ROOT_DEFAULT
from ntv3.strategy import validate as validate_cmd
from ntv3.strategy.new import (
    _derive_slot,
    _normalize_alias,
    _resolve_strategies_repo,
)

_TEMPLATE_REL = Path("strategies.d") / "_TEMPLATE_DO_NOT_RUN.yml.example"

# Untrusted values are substituted into a docker-compose overlay AND into a
# healthcheck shell command. Constrain them to safe identifier shapes BEFORE
# anything is written, so a hostile strategy_config.yaml or CLI arg can never
# inject shell/YAML (B.1.T2.c R1 audit: healthcheck RCE + YAML-key smuggling +
# path traversal). These shapes accept every real fleet value (e.g.
# `s2_zvwap_binance_nt`, service `s2-zvwap-strategy`).
_STRATEGY_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
_SERVICE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
# Each component of the container-side --config path is substituted into the
# overlay's `command:` + header comment; a newline/`:`/`#` in a path component
# would inject YAML (R2 audit N1). Real components like `S2_ZvwapStrategy_Binance`
# and `strategy_config.yaml` match this.
_PATH_COMPONENT_RE = re.compile(r"[A-Za-z0-9._-]+")

# The three overlay-template markers, longest first so the single-pass
# substitution never partially matches a shorter marker.
_OVERLAY_MARKERS = (
    "REPLACE_ME/path/to/your_strategy_config.yaml",
    "REPLACE_ME_strategy_name",
    "REPLACE_ME_strategy_id",
)


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "deploy",
        help="generate the Compose overlay (+ log dir) for a strategy",
    )
    p.add_argument("alias", help="logical strategy name (e.g. my_alpha, demo_strategy)")
    p.add_argument("--slot", help="slot label (e.g. S99); derived from the alias if omitted")
    p.add_argument(
        "--config",
        help="path to the strategy_config.yaml (relative to <repo>/strategies/ "
        "or absolute); auto-located from the alias/slot if omitted",
    )
    p.add_argument(
        "--name",
        help="overlay/service name (the strategies.d/<name>.yml stem); "
        "defaults to <slot>-<alias-with-hyphens>",
    )
    p.add_argument(
        "--env", choices=("demo", "live"), default="demo",
        help="deployment environment (default: demo). live is not yet available.",
    )
    p.add_argument(
        "--restart", action="store_true",
        help="actually run the rate-aware fleet restart to bring the container "
        "up (default: just print the command)",
    )
    p.add_argument(
        "--force", action="store_true",
        help="overwrite an existing overlay and deploy even if validation fails",
    )
    p.add_argument("--strategies-repo", help="path to the Nautilus_Strategies repo")
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    """CLI entry with a last-resort operator guard (no raw tracebacks)."""
    try:
        return _deploy(args)
    except Exception as e:  # noqa: BLE001 — last-resort operator guard
        print(
            f"Cannot deploy '{args.alias}': an unexpected error occurred "
            f"({type(e).__name__}: {e}).",
            file=sys.stderr,
        )
        return 2


def _deploy(args: argparse.Namespace) -> int:
    # --- demo-only MVP -------------------------------------------------------
    if args.env == "live":
        print(
            "Live deployment is not yet available. `ntv3 strategy deploy "
            "--env live` requires the production_operator role, which lands "
            "with the CLI auth model in Phase B+ (IMP-2). Deploy to demo and "
            "validate there first.",
            file=sys.stderr,
        )
        return 2

    nt_v3_root = NT_V3_ROOT_DEFAULT
    ns_repo = _resolve_strategies_repo(args.strategies_repo)
    if ns_repo is None:
        print(
            "Could not find the Nautilus_Strategies repo. Pass "
            "--strategies-repo, set NTV3_STRATEGIES_REPO, or place it at "
            "/home/neelesh/Nautilus_Strategies.",
            file=sys.stderr,
        )
        return 2
    ns_strategies = ns_repo / "strategies"

    alias = _normalize_alias(args.alias)
    if not alias:
        print(f"Invalid alias: {args.alias!r}", file=sys.stderr)
        return 1
    slot = (args.slot or _derive_slot(alias)).strip()

    # --- locate the strategy config YAML ------------------------------------
    config_path = _locate_config(args.config, ns_strategies, alias, slot)
    if config_path is None:
        print(
            f"Could not find a strategy_config.yaml for '{alias}'. Looked under "
            f"{ns_strategies}/{alias}/ and {ns_strategies}/{slot}/{alias}/. "
            f"Pass --config <path> to point at it explicitly.",
            file=sys.stderr,
        )
        return 2

    # Container-side --config path is relative to <repo>/strategies/. Resolve
    # both sides first so `..` segments + symlinks collapse — a lexical
    # relative_to would let `--config ../../x` escape the strategies tree
    # (R1 audit H2).
    try:
        rel = config_path.resolve().relative_to(ns_strategies.resolve())
    except ValueError:
        print(
            f"The strategy config {config_path} is not under {ns_strategies}; "
            f"deploy can only wire configs that live inside the strategies repo "
            f"(the container bind-mounts that directory).",
            file=sys.stderr,
        )
        return 2
    if not all(_PATH_COMPONENT_RE.fullmatch(part) for part in rel.parts):
        print(
            f"The config path '{rel}' has an unsafe path component. Each "
            f"component must match [A-Za-z0-9._-]+ — the path is substituted "
            f"into the overlay's command line and header, so a newline or YAML "
            f"metacharacter there would corrupt or inject the overlay.",
            file=sys.stderr,
        )
        return 2

    # --- read the strategy_id (env + label + healthcheck need it) ------------
    doc = yaml.safe_load(config_path.read_text()) or {}
    if not isinstance(doc, dict):
        print(f"{config_path.name}: not a YAML mapping.", file=sys.stderr)
        return 2
    strategy_id = str(((doc.get("nui") or {}).get("strategy_id") or "")).strip()
    if not strategy_id:
        print(
            f"{config_path.name}: missing `nui.strategy_id`. Every strategy "
            f"needs a stable, unique strategy_id (it keys the PG `strategies` "
            f"table + the dashboard).",
            file=sys.stderr,
        )
        return 1
    if not _STRATEGY_ID_RE.fullmatch(strategy_id):
        print(
            f"{config_path.name}: nui.strategy_id {strategy_id!r} contains "
            f"unsafe characters. It must match [A-Za-z0-9_-]+ — it is "
            f"substituted into the container healthcheck command and the "
            f"overlay, so anything else risks shell/YAML injection.",
            file=sys.stderr,
        )
        return 1

    service_name = (args.name or f"{slot.lower()}-{alias.replace('_', '-')}").strip()
    if not _SERVICE_NAME_RE.fullmatch(service_name):
        print(
            f"Invalid service/overlay name {service_name!r}. It must match "
            f"[a-z0-9][a-z0-9-]* (it becomes the overlay filename, the Compose "
            f"service key, the container name, and the log dir). Pass a clean "
            f"--name, or use an alias/slot that yields one.",
            file=sys.stderr,
        )
        return 1
    container_name = f"nt-v3-{service_name}"
    overlay_path = nt_v3_root / "strategies.d" / f"{service_name}.yml"

    if overlay_path.exists() and not args.force:
        print(
            f"An overlay already exists at {overlay_path.relative_to(nt_v3_root)}. "
            f"Re-run with --force to overwrite it.",
            file=sys.stderr,
        )
        return 1

    # --- generate the overlay -----------------------------------------------
    overlay_text = _render_overlay(
        nt_v3_root, service_name, str(rel), strategy_id
    )
    overlay_path.write_text(overlay_text, encoding="utf-8")

    log_dir = nt_v3_root / "logs" / service_name
    log_dir_created = not log_dir.exists()
    log_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Generated overlay {overlay_path.relative_to(nt_v3_root)} "
        f"(service '{service_name}', strategy_id '{strategy_id}').\n"
    )

    # --- gate on validate ----------------------------------------------------
    print("Validating the generated overlay...\n")
    try:
        rc = validate_cmd.run(argparse.Namespace(alias=service_name))
    except Exception as e:  # noqa: BLE001 — validate has its own guard, but if
        # it somehow raises, treat it as a failure so the half-written overlay
        # is rolled back rather than left on disk (R1 audit L1).
        print(f"\nValidation could not run: {type(e).__name__}: {e}",
              file=sys.stderr)
        rc = 2
    if rc != 0:
        if not args.force:
            # Roll back so a failed deploy leaves no half-wired overlay.
            overlay_path.unlink(missing_ok=True)
            if log_dir_created:
                shutil.rmtree(log_dir, ignore_errors=True)
            print(
                f"\nValidation failed — removed the generated overlay. Fix the "
                f"items above and re-run `ntv3 strategy deploy {args.alias}` "
                f"(or pass --force to deploy anyway).",
                file=sys.stderr,
            )
            return 1
        print(
            "\nValidation failed but --force was given — keeping the overlay. "
            "Deploy at your own risk.",
            file=sys.stderr,
        )

    # --- bring it up (opt-in) or print the command ---------------------------
    restart_cmd = [
        "bash", "scripts/fleet-restart.sh", container_name,
        "--recreate", "--rate-aware",
    ]
    if args.restart:
        print(f"\nStarting the container: {' '.join(restart_cmd)}\n")
        result = subprocess.run(restart_cmd, cwd=str(nt_v3_root))
        if result.returncode != 0:
            print(
                f"\nThe fleet restart exited with code {result.returncode}. The "
                f"overlay is in place; inspect the output above and re-run the "
                f"restart manually if needed.",
                file=sys.stderr,
            )
            return 1
        print(f"\nDeployed '{service_name}'. The strategy registers itself in "
              f"PG on first boot.")
        return 0

    print(
        f"\nOverlay is ready. To bring the container up (sequential, "
        f"rate-aware):\n"
        f"  {' '.join(restart_cmd)}\n"
        f"The strategy registers itself in the PG `strategies` table on first "
        f"boot — no manual seeding needed."
    )
    return 0


def _locate_config(
    explicit: Optional[str], ns_strategies: Path, alias: str, slot: str
) -> Optional[Path]:
    """Find the strategy_config.yaml. Explicit --config wins; else derive."""
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = ns_strategies / explicit
        return p if p.exists() else None
    candidates = [
        ns_strategies / alias / "strategy_config.yaml",
        ns_strategies / slot / alias / "strategy_config.yaml",
    ]
    return next((c for c in candidates if c.exists()), None)


def _render_overlay(
    nt_v3_root: Path, service_name: str, rel_config: str, strategy_id: str
) -> str:
    """Render the overlay from the committed template.

    Replaces the template's instructional header with a generated-by banner,
    then fills the three REPLACE_ME marker families:
      - REPLACE_ME_strategy_name → service_name (service key, container_name,
        log subdir)
      - REPLACE_ME/path/to/your_strategy_config.yaml → rel_config (the
        container-side `--config` path under /app/strategies/)
      - REPLACE_ME_strategy_id → strategy_id (env var, label, healthcheck file)
    """
    template = (nt_v3_root / _TEMPLATE_REL).read_text(encoding="utf-8")

    # Drop the instructional header (everything before the `services:` block).
    lines = template.splitlines()
    try:
        services_idx = next(i for i, ln in enumerate(lines) if ln.startswith("services:"))
    except StopIteration:
        raise AssertionError(
            f"{_TEMPLATE_REL} is malformed: no top-level `services:` block found."
        )
    body = "\n".join(lines[services_idx:])

    # Single pass so a substitution's OUTPUT is never re-scanned for another
    # marker (R1 audit M1). _OVERLAY_MARKERS is ordered longest-first.
    replacements = {
        "REPLACE_ME/path/to/your_strategy_config.yaml": rel_config,
        "REPLACE_ME_strategy_name": service_name,
        "REPLACE_ME_strategy_id": strategy_id,
    }
    pattern = re.compile("|".join(re.escape(m) for m in _OVERLAY_MARKERS))
    body = pattern.sub(lambda m: replacements[m.group(0)], body)

    header = (
        f"# strategies.d/{service_name}.yml\n"
        f"# Generated by `ntv3 strategy deploy` (B.1.T2.c). Operator overlays "
        f"are gitignored;\n"
        f"# re-run deploy to regenerate. Source strategy config: {rel_config}\n"
        f"\n"
    )
    return header + body + "\n"
