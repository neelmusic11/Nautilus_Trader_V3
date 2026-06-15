"""ntv3 strategy status — read-only live runtime state of deployed strategies.

BP-001 (Phase B+) second verb. Layers live container state on top of the
`list` inventory: for each strategy overlay in `strategies.d/`, report whether
its container is running, its health, how long it has been up, and its restart
count — the payload an operator needs during re-arm bring-up.

READ-ONLY CONTRACT (BP-001): the only process this verb runs is
`docker inspect`, which is a read — it never starts/stops/restarts a container,
never mutates a config, never writes to the venue or PG. Per the canonical plan
§6.1 the runtime source is Docker/manager status; this verb reads Docker (the
authoritative per-container source) directly.

If the Docker CLI is unavailable (e.g. authoring on a laptop), the verb still
prints the inventory and marks runtime state unknown rather than failing — it
degrades, it does not crash.

Exit codes:
  0 — status printed (including the docker-unavailable degraded case)
  1 — user error (named alias is not a deployed overlay)
  2 — system error (strategies.d not found)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ntv3.strategy import _overlays

# Sentinels distinguishing "docker ran and the container is absent" (a real,
# reportable state) from "docker itself is unavailable / did not respond" (a
# tooling gap that must NOT be rendered as "everything is absent").
DOCKER_UNAVAILABLE = object()
DOCKER_TIMEOUT = object()

# Substrings docker writes to stderr when the daemon cannot be reached. If we
# see one of these AND no records parsed, the right answer is "unavailable",
# not "all containers absent" (audit A1: a stopped daemon prints `[]` to stdout
# with exit 1, which is indistinguishable from "absent" on stdout alone).
_DAEMON_DOWN_MARKERS = (
    "cannot connect to the docker daemon",
    "is the docker daemon running",
    "error during connect",
    "permission denied while trying to connect",
)


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "status",
        help="show live runtime state of deployed strategies (read-only)",
        description=(
            "Read-only live state for each strategy overlay: container state, "
            "health, uptime, restart count. Reads `docker inspect` only — it "
            "never starts, stops, or mutates anything."
        ),
    )
    p.add_argument(
        "alias",
        nargs="?",
        help="limit to one strategy overlay (the strategies.d/<alias>.yml stem); "
        "omit to show all.",
    )
    p.add_argument(
        "--root",
        default=None,
        help="NT-V3 repo root (defaults to the installed package's repo).",
    )
    p.set_defaults(func=run)


def _docker_states(container_names: List[str]):
    """Return {container_name: state-dict} from a single read-only inspect.

    Returns DOCKER_UNAVAILABLE if the docker CLI cannot be invoked at all.
    Containers that do not exist are simply absent from the returned mapping
    (the caller renders them as "absent"). Parsing is tolerant: a non-zero
    exit (some names missing) still yields the JSON for the names that do
    exist, which docker writes to stdout regardless.
    """
    if not container_names:
        return {}
    try:
        proc = subprocess.run(
            # `--` terminates flag parsing so an overlay container_name that
            # starts with `-` is treated as a name, not a docker flag (audit L-7).
            ["docker", "inspect", "--", *container_names],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        return DOCKER_TIMEOUT
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return DOCKER_UNAVAILABLE

    out = (proc.stdout or "").strip()
    records = []
    if out:
        try:
            parsed = json.loads(out)
            records = parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            records = []

    states: Dict[str, dict] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        name = str(rec.get("Name") or "").lstrip("/")
        if name:
            states[name] = rec

    # Distinguish a downed daemon (exit≠0 + daemon-connectivity stderr, no
    # records) from "the named containers simply don't exist" (also exit≠0 but
    # with "No such object" stderr). Misclassifying the former as the latter is
    # audit A1 — it tells the operator nothing is deployed during re-arm.
    if not states and proc.returncode != 0:
        stderr_l = (proc.stderr or "").lower()
        if any(m in stderr_l for m in _DAEMON_DOWN_MARKERS):
            return DOCKER_UNAVAILABLE
    return states


def _fmt_uptime(started_at: Optional[str]) -> str:
    """Human uptime from a docker StartedAt ISO timestamp ('—' if unknown)."""
    if not started_at:
        return "—"
    raw = started_at.replace("Z", "+00:00")
    try:
        started = datetime.fromisoformat(raw)
    except ValueError:
        return "—"
    # Docker reports a zero time for never-started containers.
    if started.year <= 1:
        return "—"
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - started
    secs = int(delta.total_seconds())
    if secs < 0:
        return "—"
    if secs < 60:
        return f"{secs}s"
    mins = secs // 60
    if mins < 60:
        return f"{mins}m"
    hours = mins // 60
    if hours < 24:
        return f"{hours}h{mins % 60:02d}m"
    days = hours // 24
    return f"{days}d{hours % 24:02d}h"


def _row_runtime(rec: Optional[dict]) -> dict:
    """Reduce a docker inspect record to the display fields ('absent' if None)."""
    if rec is None:
        return {"state": "absent", "health": "—", "uptime": "—", "restarts": "—"}
    state = rec.get("State") or {}
    status = str(state.get("Status") or "unknown")
    # Health is meaningful only for live-ish states. A cleanly-stopped
    # container keeps its last health value, which reads as a misleading
    # "unhealthy" — so blank it for exited/created/dead. But a `restarting`
    # (crash-loop) or `paused` container IS live, and hiding its health would
    # make a crash-loop look benign (audit A7) — keep health there.
    live_ish = status in ("running", "restarting", "paused")
    health = ((state.get("Health") or {}).get("Status")) or "—" if live_ish else "—"
    uptime = _fmt_uptime(state.get("StartedAt")) if status == "running" else "—"
    restarts = rec.get("RestartCount")
    return {
        "state": status,
        "health": str(health),
        "uptime": uptime,
        "restarts": str(restarts) if restarts is not None else "—",
    }


def run(args: argparse.Namespace) -> int:
    return _overlays.guarded("read strategy status", _run, args)


def _run(args: argparse.Namespace) -> int:
    root = _overlays.resolve_root(getattr(args, "root", None))
    try:
        rows = _overlays.read_inventory(root)
    except FileNotFoundError:
        print(
            f"No strategies.d/ directory under {root}. Pass --root to point at "
            f"the NT-V3 repo, or deploy a strategy first.",
            file=sys.stderr,
        )
        return 2

    if not rows:
        print("No deployed strategy overlays found in strategies.d/.")
        return 0

    alias = getattr(args, "alias", None)
    if alias:
        rows = [r for r in rows if r["alias"] == alias]
        if not rows:
            print(
                f"No deployed overlay named '{alias}'. Run `ntv3 strategy list` "
                f"to see the deployed aliases.",
                file=sys.stderr,
            )
            return 1

    states = _docker_states([r["container"] for r in rows if r["container"] != "—"])
    docker_down = states is DOCKER_UNAVAILABLE
    docker_timeout = states is DOCKER_TIMEOUT
    runtime_unknown = docker_down or docker_timeout
    lookup = {} if runtime_unknown else states

    display = []
    for r in rows:
        if runtime_unknown:
            rt = {"state": "unknown", "health": "—", "uptime": "—", "restarts": "—"}
        else:
            rt = _row_runtime(lookup.get(r["container"]))
        display.append({"alias": r["alias"], **rt})

    # `display` is always non-empty here (the `not rows` and unknown-alias
    # guards above return early), but compute widths defensively so a future
    # refactor that empties it can't crash the splat (audit A6).
    def _w(col: str, header: str) -> int:
        return max([len(header)] + [len(d[col]) for d in display])

    w_alias = _w("alias", "ALIAS")
    w_state = _w("state", "STATE")
    w_health = _w("health", "HEALTH")
    w_up = _w("uptime", "UPTIME")
    header = (
        f"{'ALIAS':<{w_alias}}  {'STATE':<{w_state}}  {'HEALTH':<{w_health}}  "
        f"{'UPTIME':<{w_up}}  RESTARTS"
    )
    print(header)
    for d in display:
        print(
            f"{d['alias']:<{w_alias}}  {d['state']:<{w_state}}  "
            f"{d['health']:<{w_health}}  {d['uptime']:<{w_up}}  {d['restarts']}"
        )

    if docker_down:
        print(
            "\nDocker is not available here, so live container state could not "
            "be read. The list above is the deployed inventory; run this on the "
            "fleet host to see running/health state.",
            file=sys.stderr,
        )
    elif docker_timeout:
        print(
            "\nDocker did not respond within 15 seconds, so live container "
            "state could not be read. The daemon may be overloaded; the list "
            "above is the deployed inventory.",
            file=sys.stderr,
        )
    return 0
