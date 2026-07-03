#!/usr/bin/env python3
"""Command lifecycle proof harness for Phase 15.

Modes:
  live-read-only
      Read existing command lifecycle rows from a running DB. This mode never
      writes and exits non-zero when no command evidence exists.

  disposable-e2e
      Mutate a disposable Postgres DB to prove the canonical enqueue path plus
      lifecycle projection completion against the real schema. This mode refuses
      to run unless --allow-mutate is provided.

This is not a substitute for a real demo-position operator drill. It gives the
next session a checkable, repeatable proof command and prevents "tests exist" from
being mistaken for deployed lifecycle evidence.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
NS_PROJECTION = (
    REPO_ROOT.parent
    / "Nautilus_Strategies"
    / "strategies"
    / "shared"
    / "command_projection.py"
)


def _fail(message: str, code: int = 1) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return code


def _connect(dsn: str, *, readonly: bool = False):
    import psycopg2

    conn = psycopg2.connect(dsn, connect_timeout=10)
    conn.set_session(readonly=readonly, autocommit=True)
    return conn


def _load_projection():
    if not NS_PROJECTION.exists():
        raise RuntimeError(f"CommandProjection not found at {NS_PROJECTION}")
    spec = importlib.util.spec_from_file_location("phase15_command_projection", NS_PROJECTION)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load CommandProjection from {NS_PROJECTION}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CommandProjection


def _json_default(value: Any):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def live_read_only(args: argparse.Namespace) -> int:
    conn = _connect(args.dsn, readonly=True)
    try:
        filters = []
        params: list[Any] = []
        if args.strategy_id:
            filters.append("strategy_id = %s")
            params.append(args.strategy_id)
        if args.command:
            filters.append("command = %s")
            params.append(args.command)
        where = "WHERE " + " AND ".join(filters) if filters else ""
        sql = f"""
            SELECT id, strategy_id, command, status, lifecycle_state,
                   target_position_ids, issued_at, acked_at, completed_at,
                   failure_stage, error_code, next_action
            FROM nui_commands
            {where}
            ORDER BY id DESC
            LIMIT %s
        """
        params.append(args.limit)
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [desc[0] for desc in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        conn.close()

    print(json.dumps({"mode": "live-read-only", "rows": rows}, indent=2, default=_json_default))
    if not rows:
        return _fail("no command lifecycle rows found for the requested filter", code=2)
    if args.require_terminal and not any(r["status"] in ("done", "failed") for r in rows):
        return _fail("rows found, but none are terminal", code=3)
    return 0


def _seed_strategy(conn, sid: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO strategies (id, display_name, status) VALUES (%s,%s,'online') "
            "ON CONFLICT (id) DO NOTHING",
            (sid, "phase15-proof"),
        )


def _read_command(conn, command_id: int) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, strategy_id, command, status, lifecycle_state,
                   target_position_ids, acked_at, completed_at,
                   failure_stage, error_code, next_action
            FROM nui_commands
            WHERE id = %s
            """,
            (command_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"command row disappeared: {command_id}")
        return dict(zip([desc[0] for desc in cur.description], row))


def disposable_e2e(args: argparse.Namespace) -> int:
    if not args.allow_mutate:
        return _fail("disposable-e2e mutates its target DB; pass --allow-mutate", code=64)

    sid = args.strategy_id or f"PROOF-SID-{uuid.uuid4().hex[:8]}"
    position_id = args.position_id or f"PROOF-POS-{uuid.uuid4().hex[:8]}"

    conn = _connect(args.dsn, readonly=False)
    try:
        _seed_strategy(conn, sid)
    finally:
        conn.close()

    os.environ["TRADING_OPS_DSN"] = args.dsn
    sys.path.insert(0, str(REPO_ROOT))
    from nui.manager import commands as command_bus

    enqueued = command_bus.enqueue_command(
        sid,
        "force_exit",
        {"tradeid": position_id},
        source="phase15-proof",
        actor="proof-harness",
    )
    command_id = int(enqueued["command_id"])

    conn = _connect(args.dsn, readonly=False)
    try:
        with conn.cursor() as cur:
            # This mirrors the bridge's lease-free force_exit claim shape. The real
            # strategy would receive commands.exec.{sid}, resolve targets, then
            # persist target_position_ids before submitting a cmd-tagged close.
            cur.execute(
                """
                UPDATE nui_commands
                   SET status='processing',
                       lifecycle_state='claimed',
                       acked_at=%s,
                       lease_expires_ts=NULL,
                       target_position_ids=%s
                 WHERE id=%s
                """,
                (time.time(), [position_id], command_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError(f"failed to claim command row {command_id}")

        CommandProjection = _load_projection()
        projection = CommandProjection(conn_getter=lambda: conn)
        completed = projection.project_position_event(
            nt_position_id=position_id,
            event_type="PositionClosed",
            ts=time.time(),
        )
        row = _read_command(conn, command_id)
    finally:
        conn.close()

    proof = {
        "mode": "disposable-e2e",
        "command_id": command_id,
        "strategy_id": sid,
        "position_id": position_id,
        "enqueued": enqueued,
        "completed": completed,
        "row": row,
    }
    print(json.dumps(proof, indent=2, default=_json_default))

    if command_id not in [int(x) for x in completed]:
        return _fail("CommandProjection did not complete the command", code=4)
    if row["status"] != "done" or row["lifecycle_state"] != "completed":
        return _fail(f"unexpected final command state: {row}", code=5)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify Phase 15 command lifecycle evidence")
    parser.add_argument("--dsn", default=os.environ.get("TRADING_OPS_DSN", ""),
                        help="Postgres DSN. Defaults to TRADING_OPS_DSN.")
    parser.add_argument("--strategy-id", default="", help="Strategy id filter/seed.")
    parser.add_argument("--command", default="force_exit", help="Command filter for live-read-only.")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--require-terminal", action="store_true")
    sub = parser.add_subparsers(dest="mode", required=True)

    sub.add_parser("live-read-only", help="Read existing lifecycle evidence; no writes.")

    disposable = sub.add_parser("disposable-e2e", help="Mutate a disposable DB to prove lifecycle completion.")
    disposable.add_argument("--position-id", default="")
    disposable.add_argument("--allow-mutate", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.dsn:
        return _fail("missing --dsn or TRADING_OPS_DSN", code=64)
    if args.mode == "live-read-only":
        return live_read_only(args)
    if args.mode == "disposable-e2e":
        return disposable_e2e(args)
    return _fail(f"unsupported mode: {args.mode}", code=64)


if __name__ == "__main__":
    raise SystemExit(main())
