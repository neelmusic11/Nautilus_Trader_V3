"""Shared base for the ntv3 mutating lifecycle verbs (BP-002).

`restart`/`pause`/`resume`/`force-exit` all do the same three things: resolve
the alias to its deployed overlay row, resolve auth + manager URL, POST to an
existing manager endpoint, and render the outcome as an operator-facing line +
exit code. This module owns that spine so the four verb modules stay thin and a
single fix (error wording, exit-code policy) lands everywhere at once.

Exit codes (consistent with the BP-001 verbs):
  0 — success (command queued / container restarted)
  1 — user error (bad alias, missing token, untargetable overlay, declined
      confirmation, or a 4xx the operator can fix)
  2 — system error (strategies.d missing, manager unreachable, 5xx)
"""
from __future__ import annotations

import argparse
import re
import sys
from typing import Callable, Optional, Tuple

from ntv3.strategy import _manager_client, _overlays

# Mirror the manager's FastAPI path-param patterns so a malformed overlay value
# (a label with a space / slash / query char) fails LOUDLY here with a clear
# message, rather than building an un-encoded URL the server returns an opaque
# 404/422 for. The CLI does not delegate path safety to the server (audit F2):
#   sid       — nui/manager/routers/{strategies_2,trades}.py  ^[A-Za-z0-9_-]{1,64}$
#   container — nui/manager/routers/admin.py                   ^[A-Za-z0-9_.\-]{1,128}$
_SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CONTAINER_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")


class ResultRejected(Exception):
    """Raised by a `success` renderer when a 2xx response body does NOT confirm
    the command was accepted (audit F5). Lets a verb fail a syntactically-OK
    HTTP 200 whose body shows the command was not queued — matters for the
    live-money force-exit, where a false 'queued' is dangerous."""

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


def resolve_alias_row(args: argparse.Namespace) -> Tuple[Optional[dict], int]:
    """Resolve `args.alias` to its overlay row. (row, 0) on success, else
    (None, exit_code) with an operator message already printed to stderr."""
    root = _overlays.resolve_root(getattr(args, "root", None))
    try:
        rows = _overlays.read_inventory(root)
    except FileNotFoundError:
        print(
            f"No strategies.d/ directory under {root}. Pass --root to point at "
            f"the NT-V3 repo, or deploy a strategy first.",
            file=sys.stderr,
        )
        return None, 2
    alias = getattr(args, "alias", None)
    match = [r for r in rows if r["alias"] == alias]
    if not match:
        print(
            f"No deployed overlay named '{alias}'. Run `ntv3 strategy list` to "
            f"see the deployed aliases.",
            file=sys.stderr,
        )
        return None, 1
    return match[0], 0


def require_sid(row: dict) -> Tuple[Optional[str], int]:
    """The strategy_id (nautilus.strategy_id label) used to target commands."""
    sid = str(row.get("strategy_id") or "").strip()
    if not sid or sid == "—":
        print(
            f"Overlay '{row['alias']}' has no nautilus.strategy_id label, so the "
            f"manager cannot target it with a command. Add the label to its "
            f"strategies.d overlay and redeploy.",
            file=sys.stderr,
        )
        return None, 1
    if not _SID_RE.match(sid):
        print(
            f"Overlay '{row['alias']}' has a malformed nautilus.strategy_id "
            f"('{sid}') — it must match {_SID_RE.pattern} (letters, digits, "
            f"'_' or '-'). Fix the label in its strategies.d overlay.",
            file=sys.stderr,
        )
        return None, 1
    return sid, 0


def require_container(row: dict) -> Tuple[Optional[str], int]:
    """The container_name used for a Docker-level restart."""
    container = str(row.get("container") or "").strip()
    if not container or container == "—":
        print(
            f"Overlay '{row['alias']}' declares no container_name, so it cannot "
            f"be restarted at the container level.",
            file=sys.stderr,
        )
        return None, 1
    if not _CONTAINER_RE.match(container):
        print(
            f"Overlay '{row['alias']}' has a malformed container_name "
            f"('{container}') — it must match {_CONTAINER_RE.pattern}. Fix it in "
            f"its strategies.d overlay.",
            file=sys.stderr,
        )
        return None, 1
    return container, 0


def post_and_report(
    args: argparse.Namespace,
    *,
    path: str,
    body: Optional[dict],
    success: Callable[[_manager_client.CallResult], str],
) -> int:
    """Resolve auth, POST to the manager, render the outcome + return exit code."""
    token = _manager_client.resolve_token(getattr(args, "token", None))
    if token is None:
        print(
            "No manager token. Set $NTV3_TOKEN to a manager access token, or "
            "pass --token. (Mutating verbs authenticate to the manager; the "
            "read-only list/status/logs verbs do not.)",
            file=sys.stderr,
        )
        return 1
    try:
        url = _manager_client.resolve_manager_url(getattr(args, "manager_url", None))
        res = _manager_client.post(path, body, manager_url=url, token=token)
    except _manager_client.ManagerClientError as e:
        print(e.message, file=sys.stderr)
        return e.exit_code
    if not res.ok:
        print(res.error, file=sys.stderr)
        return res.exit_code
    try:
        line = success(res)
    except ResultRejected as e:
        print(e.message, file=sys.stderr)
        return e.exit_code
    print(line)
    return 0
