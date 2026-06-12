"""`ntv3 strategy new` — scaffold a new strategy from a template.

Copies a template directory from the Nautilus_Strategies repo (default
`strategies/demo_strategy/`) into a new slot, substituting placeholder
identifiers with the alias the operator chose. The result is a runnable
strategy stub — the operator then replaces the signal-logic methods
with their alpha + tunes the config YAML.

Example
=======

    python3 -m ntv3 strategy new --template demo --alias my_alpha --slot S99

After this:
- `<NS>/strategies/S99/my_alpha/` exists with the demo template files
- `DemoStrategy` → `MyAlphaStrategy` substitutions are applied
- `strategy_config.yaml` has the new alias / strategy-id
- Print next-step instructions

Where the NS repo lives
=======================
1. `--strategies-repo` flag (highest precedence)
2. `NTV3_STRATEGIES_REPO` env var
3. `/home/neelesh/Nautilus_Strategies` (canonical operator path)

If the resolved path does not contain a `strategies/` subdirectory the
command fails loud with exit code 2.

Template names
==============
- `demo` — copies `strategies/demo_strategy/` (the only template in
  the MVP). Future templates (`futures-basic`, `spot-basic`, etc.) get
  registered in TEMPLATE_REGISTRY below as they're authored.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Optional


# Map template alias → relative subpath inside the NS repo's strategies/ dir.
TEMPLATE_REGISTRY: dict[str, str] = {
    "demo": "demo_strategy",
}


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    """Wire the `strategy new` subcommand into the CLI parser tree."""
    p = strategy_subparsers.add_parser(
        "new",
        help="scaffold a new strategy from a template",
        description=(
            "Copy a template strategy from Nautilus_Strategies/strategies/"
            " into a new slot, substituting placeholder identifiers with "
            "your chosen alias. Result is a runnable stub."
        ),
    )
    p.add_argument(
        "--template",
        choices=sorted(TEMPLATE_REGISTRY.keys()),
        default="demo",
        help="template to scaffold from (default: demo)",
    )
    p.add_argument(
        "--alias",
        required=True,
        help=(
            "snake_case logical name for the new strategy "
            "(e.g. my_alpha_v1). Used for directory names, class names, "
            "and strategy IDs."
        ),
    )
    p.add_argument(
        "--slot",
        default=None,
        help=(
            "slot name like 'S99' (default: derived from alias by "
            "uppercasing the leading digit-prefix; if no digits, 'S99')"
        ),
    )
    p.add_argument(
        "--strategies-repo",
        default=None,
        help=(
            "path to the Nautilus_Strategies repo (defaults to "
            "$NTV3_STRATEGIES_REPO or /home/neelesh/Nautilus_Strategies)"
        ),
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would be copied + substituted; write nothing",
    )
    p.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    """Main entry — invoked via args.func dispatch from cli.py.

    Returns an exit code: 0 success, 1 user error, 2 system error.
    """
    repo = _resolve_strategies_repo(args.strategies_repo)
    if repo is None:
        print(
            "Cannot find the Nautilus_Strategies repository. Pass "
            "--strategies-repo, set the NTV3_STRATEGIES_REPO environment "
            "variable, or place the repository at "
            "/home/neelesh/Nautilus_Strategies.",
            file=sys.stderr,
        )
        return 2

    template_subpath = TEMPLATE_REGISTRY.get(args.template)
    if template_subpath is None:
        valid = ", ".join(sorted(TEMPLATE_REGISTRY.keys()))
        print(
            f"Unknown template {args.template!r}. Valid templates: {valid}.",
            file=sys.stderr,
        )
        return 1

    src_dir = repo / "strategies" / template_subpath
    if not src_dir.is_dir():
        print(
            f"Template directory not found at {src_dir}. The Nautilus_"
            f"Strategies clone may be at an older commit that does not "
            f"include this template. Pull the latest from main and try "
            f"again.",
            file=sys.stderr,
        )
        return 2

    alias = _normalize_alias(args.alias)
    if not alias:
        print(
            f"The alias {args.alias!r} produced an empty name after "
            f"normalization. Use snake_case with letters, digits, and "
            f"underscores (for example: my_alpha_v1).",
            file=sys.stderr,
        )
        return 1
    slot = args.slot or _derive_slot(alias)
    dest_dir = repo / "strategies" / slot / alias

    if dest_dir.exists():
        print(
            f"The destination directory {dest_dir} already exists. Pick "
            f"a different --alias or remove the existing directory "
            f"before running again.",
            file=sys.stderr,
        )
        return 1

    substitutions = _build_substitution_map(alias)

    print(f"Creating new strategy from the {args.template!r} template.")
    print(f"  source:      {src_dir}")
    print(f"  destination: {dest_dir}")
    print(f"  alias:       {alias}")
    print(f"  slot:        {slot}")
    print()
    print("Identifier substitutions applied to every file:")
    for k, v in substitutions.items():
        print(f"  {k:24s} → {v}")
    print()

    if args.dry_run:
        print("Dry-run mode: no files written.")
        return 0

    try:
        _scaffold_strategy(src_dir, dest_dir, substitutions)
    except OSError as exc:
        print(
            f"Failed to write the new strategy at {dest_dir}. "
            f"Underlying error: {exc}",
            file=sys.stderr,
        )
        return 2

    _print_next_steps(repo, dest_dir, alias, slot)
    return 0


# ─────────────────────────────────────────────────────────────────────────────
# Helpers (exposed for testing)
# ─────────────────────────────────────────────────────────────────────────────


def _resolve_strategies_repo(explicit: Optional[str]) -> Optional[Path]:
    """Resolution chain: explicit arg → env var → canonical default."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    # B-002: NTV3_STRATEGIES_REPO is resolved through the immutable Settings
    # singleton — the env var now has exactly one read site (settings.from_env),
    # not a second ad-hoc os.environ.get here.
    from nui.sdk.settings import get_settings
    env_val = get_settings().strategies_repo.strip()
    if env_val:
        candidates.append(Path(env_val))
    candidates.append(Path("/home/neelesh/Nautilus_Strategies"))
    for c in candidates:
        if (c / "strategies").is_dir():
            return c
    return None


_ALIAS_PATTERN = re.compile(r"[^a-z0-9_]")


def _normalize_alias(raw: str) -> str:
    """snake_case the alias: lowercase + collapse non-alphanumerics to `_`.

    Leading digits + lone underscores are preserved (Python identifiers
    can't start with a digit, but strategy IDs in this codebase
    sometimes do — see `s11_ns4dca`).
    """
    lowered = (raw or "").strip().lower()
    cleaned = _ALIAS_PATTERN.sub("_", lowered).strip("_")
    return cleaned


def _derive_slot(alias: str) -> str:
    """Derive a slot label like 'S99' from the alias.

    Heuristic: if the alias starts with `s<digits>`, use that uppercased.
    Otherwise default to S99 (the operator can override with --slot).
    """
    m = re.match(r"^s(\d+)", alias)
    if m:
        return f"S{m.group(1)}"
    return "S99"


def _to_camel_case(alias: str) -> str:
    """`my_alpha_v1` → `MyAlphaV1`."""
    parts = [p for p in alias.split("_") if p]
    return "".join(p[:1].upper() + p[1:] for p in parts)


def _build_substitution_map(alias: str) -> dict[str, str]:
    """Build the string-replacement map applied to every template file.

    Patterns chosen so they uniquely identify the placeholder forms in
    `demo_strategy/`:
      'demo_strategy'     → '<alias>'
      'DemoStrategy'      → '<CamelAlias>'
      'demo-strategy'     → '<alias-with-hyphens>'
      'DEMO_STRATEGY'     → '<ALIAS>'
      'demo'              → '<alias>'  (lowercase, used in NUI ids)

    Note: the 'demo' → '<alias>' substitution is intentionally last in
    the ordering of `_apply_substitutions` so that 'demo_strategy' is
    matched first (otherwise we'd write '<alias>_strategy' instead of
    '<alias>').
    """
    camel = _to_camel_case(alias)
    hyphen = alias.replace("_", "-")
    upper = alias.upper()
    return {
        "demo_strategy": alias,
        "DemoStrategy": camel,
        "demo-strategy": hyphen,
        "DEMO_STRATEGY": upper,
        "DEMO": upper,
        # WARNING: 'demo' must be LAST. The dict insertion order is
        # honoured by _apply_substitutions so the longer patterns hit
        # before the bare 'demo'.
        "demo": alias,
    }


def _apply_substitutions(text: str, subs: dict[str, str]) -> str:
    """Apply the substitution map in insertion order.

    Order matters — see the comment on `_build_substitution_map`. We
    use plain `str.replace` rather than regex because the placeholder
    patterns are literal substrings without metacharacters.
    """
    out = text
    for needle, replacement in subs.items():
        out = out.replace(needle, replacement)
    return out


def _scaffold_strategy(
    src_dir: Path,
    dest_dir: Path,
    substitutions: dict[str, str],
) -> None:
    """Copy `src_dir` to `dest_dir` with substitutions applied to each
    file's content AND to each filename.

    Raises OSError on a failed write — caller logs + returns exit 2.
    """
    dest_dir.mkdir(parents=True, exist_ok=False)

    for entry in sorted(src_dir.rglob("*")):
        if entry.name == "__pycache__" or entry.suffix == ".pyc":
            continue
        rel = entry.relative_to(src_dir)
        # Substitute the path components too — a file called
        # `DemoStrategy_NT.py` should become `<Alias>_NT.py`.
        new_rel = Path(*[
            _apply_substitutions(part, substitutions)
            for part in rel.parts
        ])
        target = dest_dir / new_rel
        if entry.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            content = entry.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Binary file (rare in strategy templates; copy raw).
            shutil.copy2(entry, target)
            continue
        target.write_text(
            _apply_substitutions(content, substitutions),
            encoding="utf-8",
        )


def _print_next_steps(
    repo: Path,
    dest_dir: Path,
    alias: str,
    slot: str,
) -> None:
    """Console summary printed on successful scaffold."""
    rel = dest_dir.relative_to(repo)
    print(
        f"Strategy {alias!r} scaffolded successfully at {dest_dir}.\n"
        f"Relative path inside the strategies repo: {rel}\n"
        f"\n"
        f"Next steps:\n"
        f"  1. Change into the new directory: cd {dest_dir}\n"
        f"  2. Replace _entry_signal() and _update_indicators() with "
        f"your trading logic.\n"
        f"  3. Edit strategy_config.yaml to set the universe, "
        f"initial_equity, and the gate flags you want enabled.\n"
        f"  4. Validate the scaffold: python3 -m ntv3 strategy "
        f"validate {alias}\n"
        f"  5. Run the backtest-equivalence parity harness and a "
        f"one-day demo soak (see docs/PHASE_B_README.md, section "
        f"\"How per-strategy migrations work in practice\").\n"
        f"  6. Add a Compose overlay for the new strategy at "
        f"strategies.d/{slot.lower()}-{alias.replace('_', '-')}.yml in "
        f"NT-V3, then deploy.\n"
    )
