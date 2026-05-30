"""W1.T2 / AUD-037 regression net.

Fails if the `logs/` directory and the `strategies.d/*.yml` overlay set
disagree on which strategy aliases are live. Catches two classes:

1. **Overlay without log dir.** A new strategy overlay was added but
   `setup-host-dirs.sh` was not re-run. Strategy boots; `read_only:true`
   container can't `mkdir` its log dir; every log line silently lost.
   This was the AUD-037 incident class on 2026-05-17 fleet expansion.
2. **Log dir without overlay.** A removed/renamed strategy left an orphan
   `logs/X/` dir behind. Operator sees stale dir; greps see stale data.

The PLATFORM_DIRS set lists infrastructure log dirs that aren't tied to
strategies.d (postgres backups, binance data updater, etc.).

The LEGACY_DIRS set lists strategy log dirs from before the current
overlay set — kept so operators can still grep historical logs. Curate
explicitly when adding (don't auto-allowlist anything).

Source: AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381 (AUD-037 CRITICAL
VERIFIED · MANIFESTS NOW); canonical-plan §4.1.2 W1.T2 acceptance.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent  # NT-V3/
STRATEGIES_D = REPO / "strategies.d"
LOGS_DIR = REPO / "logs"

# Platform/infra log dirs not tied to strategy overlays.
PLATFORM_DIRS: set[str] = {
    "pgbackrest",
    "backups",
    "binance-data-updater",
}

# Stale strategy log dirs from before the current overlay set. Curated;
# add explicitly when retiring a strategy. Operators may still grep
# historical logs here; cleanup is a separate decision.
LEGACY_DIRS: set[str] = {
    "at-v11",          # superseded by at-v11-ho (2026-04-27)
    "s1-vd-v12",       # superseded by s1-vd-v12-bidir (2026-04-27)
    "ns4dca",          # superseded by ns4dca-ctl (2026-04-27)
}


def _discover_overlay_aliases() -> set[str]:
    aliases: set[str] = set()
    if not STRATEGIES_D.exists():
        return aliases
    for f in STRATEGIES_D.glob("*.yml"):
        if f.name.startswith("_"):  # _TEMPLATE_DO_NOT_RUN.yml.example excluded
            continue
        aliases.add(f.stem)
    return aliases


def _discover_logs_aliases() -> set[str]:
    if not LOGS_DIR.exists():
        return set()
    return {d.name for d in LOGS_DIR.iterdir() if d.is_dir()}


def test_overlay_set_matches_logs_dirs() -> None:
    """Every overlay has a logs/ dir; every logs/ dir maps to overlay/platform/legacy."""
    overlays = _discover_overlay_aliases()
    logs = _discover_logs_aliases()

    overlay_only = overlays - logs
    logs_only = logs - overlays - PLATFORM_DIRS - LEGACY_DIRS

    messages: list[str] = []
    if overlay_only:
        messages.append(
            f"Overlays without logs/ dirs ({len(overlay_only)}): "
            f"{sorted(overlay_only)}. "
            f"Run `bash scripts/setup-host-dirs.sh` to create them."
        )
    if logs_only:
        messages.append(
            f"logs/ dirs without overlays ({len(logs_only)}): "
            f"{sorted(logs_only)}. "
            f"Either add them to PLATFORM_DIRS / LEGACY_DIRS in this test, "
            f"or remove the stale dirs from disk."
        )

    assert not messages, " | ".join(messages)


def test_overlay_set_nonempty() -> None:
    """Catch a YAML-set wipe (e.g. accidental rm strategies.d/*.yml)."""
    aliases = _discover_overlay_aliases()
    assert aliases, "No overlays discovered under strategies.d/*.yml — investigate"
