"""Shared read-only inventory of strategy overlays (BP-001 support module).

`list`, `status`, and `logs` all start from the same source of truth: the
Compose overlays in `strategies.d/*.yml` that declare what is deployed. This
module owns the root resolution + overlay parsing so the three verbs stay
byte-consistent and a single parser fix benefits all of them.

READ-ONLY: nothing here executes a docker/compose command, mutates a config,
or touches the venue or PG. It only reads overlay files already on disk, so it
works during the blackout (it reports what *would* run, not what is running —
live runtime state is layered on top by `status`).
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Callable, List, Optional

import yaml

# Repo root = three parents up from this file
# (ntv3/strategy/_overlays.py → ntv3/strategy → ntv3 → <repo>).
DEFAULT_ROOT = Path(__file__).resolve().parents[2]

_CONFIG_RE = re.compile(r"--config\s+(\S+)")

# A deployed alias is a single safe path component (the strategies.d/<alias>.yml
# stem / log subdir name). It must never contain a separator or be a `..`
# traversal — `logs` builds a filesystem path from it. Mirrors deploy.py's
# service-name shape but case-insensitive to also accept overlay stems.
_SAFE_COMPONENT_RE = re.compile(r"[A-Za-z0-9._-]+")

# Callback invoked with one operator-facing warning line per malformed overlay.
WarnFn = Callable[[str], None]


def _default_warn(msg: str) -> None:
    print(msg, file=sys.stderr)


def resolve_root(root_arg: Optional[str]) -> Path:
    """Resolve the --root CLI arg (or fall back to the package's repo root)."""
    return Path(root_arg).expanduser() if root_arg else DEFAULT_ROOT


def safe_child(parent: Path, name: str) -> Optional[Path]:
    """Resolve <parent>/<name> only if <name> is a single in-tree component.

    Returns the resolved child path, or None if `name` is not a safe single
    component (separator, `.`/`..`, disallowed chars) or if the resolved path
    escapes `parent` (defence-in-depth against symlink/`..` traversal). This is
    the guard `deploy.py` applies to user-supplied path pieces; the read-only
    verbs need it too because `name` comes straight from argv.
    """
    if not name or name in (".", "..") or "/" in name or os.sep in name:
        return None
    if (os.altsep and os.altsep in name) or not _SAFE_COMPONENT_RE.fullmatch(name):
        return None
    parent_r = parent.resolve()
    child_r = (parent / name).resolve()
    if child_r != parent_r and parent_r not in child_r.parents:
        return None
    return child_r


def _extract_config(svc: dict) -> str:
    """Find the `--config <path>` the service's command runs.

    Scopes the search to the chosen service's own `command:` (string or list
    form) only — a whole-file scan would let a commented-out path or another
    service's command win (audit A5/SF-3). A service with no command has no
    config to report, so it renders as '—'.
    """
    cmd = svc.get("command")
    if isinstance(cmd, list):
        cmd_text = " ".join(str(c) for c in cmd)
    elif isinstance(cmd, str):
        cmd_text = cmd
    else:
        return "—"
    m = _CONFIG_RE.search(cmd_text)
    return m.group(1) if m else "—"


def guarded(verb_phrase: str, inner: Callable, args) -> int:
    """Run a verb's `run` body under a last-resort operator guard.

    Mirrors `deploy.py`'s pattern: any unanticipated exception becomes a
    plain-English system error (exit 2) instead of a raw traceback (SF-4).
    """
    try:
        return int(inner(args) or 0)
    except Exception as e:  # noqa: BLE001 — last-resort operator guard
        print(
            f"Could not {verb_phrase}: an unexpected error occurred "
            f"({type(e).__name__}: {e}).",
            file=sys.stderr,
        )
        return 2


def overlay_row(path: Path, warn: WarnFn = _default_warn) -> Optional[dict]:
    """Parse one strategies.d/<alias>.yml overlay into a summary row.

    Returns None (after a warning) if the overlay is unreadable or not a
    compose mapping — one broken overlay must not blank the whole listing.
    """
    try:
        text = path.read_text()
        doc = yaml.safe_load(text) or {}
    except (OSError, yaml.YAMLError) as e:  # noqa: PERF203 — per-file isolation
        warn(f"Skipped {path.name}: it could not be read ({type(e).__name__}).")
        return None
    services = doc.get("services") if isinstance(doc, dict) else None
    if not isinstance(services, dict) or not services:
        warn(f"Skipped {path.name}: it has no compose `services` block.")
        return None
    # One overlay defines exactly one strategy service.
    service = next(iter(services))
    svc = services.get(service) or {}
    if not isinstance(svc, dict):
        svc = {}
    labels = svc.get("labels") or {}
    if isinstance(labels, list):  # compose allows list-form "k=v" labels
        labels = dict(
            (kv.split("=", 1) + [""])[:2] for kv in labels if isinstance(kv, str)
        )
    if not isinstance(labels, dict):
        labels = {}
    strategy_id = str(labels.get("nautilus.strategy_id") or "").strip() or "—"
    return {
        "alias": path.stem,
        "service": str(service),
        "container": str(svc.get("container_name") or "—"),
        "strategy_id": strategy_id,
        "config": _extract_config(svc),
    }


def read_inventory(root: Path, warn: WarnFn = _default_warn) -> List[dict]:
    """Return the alias-sorted overlay rows under <root>/strategies.d/.

    Raises FileNotFoundError if strategies.d/ does not exist — the caller maps
    that to a system-error exit code with an operator-facing message. Malformed
    overlays are reported through `warn` and skipped. Two overlays mapping to
    the same container_name are flagged (a deployment ambiguity).
    """
    strategies_d = root / "strategies.d"
    if not strategies_d.is_dir():
        raise FileNotFoundError(str(strategies_d))
    overlays = sorted(strategies_d.glob("*.yml"))
    rows = [r for r in (overlay_row(p, warn) for p in overlays) if r is not None]
    rows.sort(key=lambda r: r["alias"])

    # Flag duplicate container names — two overlays pointing at one container
    # means `status` would report the same runtime state twice (audit A8).
    seen: dict = {}
    for r in rows:
        c = r["container"]
        if c != "—":
            seen.setdefault(c, []).append(r["alias"])
    for container, aliases in seen.items():
        if len(aliases) > 1:
            warn(
                f"Overlays {', '.join(aliases)} all declare container "
                f"'{container}'; their runtime state will be identical."
            )
    return rows
