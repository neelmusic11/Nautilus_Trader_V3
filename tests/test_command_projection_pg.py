"""Real-PG behavioral gate for CommandProjection (Phase 15 M-CL2).

Spins a THROWAWAY PostgreSQL initialized from `postgres/init/` (so the schema
carries init 48's lifecycle columns, the lifecycle CHECK, and the
active-idempotency index), seeds a `nui_commands` row, then drives the REAL
`CommandProjection` (imported by path from the sibling Nautilus_Strategies repo)
against it with synthetic NT order events.

This is the behavioral counterpart to the pure-logic gates in NS
(`tests/test_command_projection.py`): it proves the actual UPDATE semantics
against the real schema — COALESCE non-downgrade, array_append of client_order_ids,
completed_at/acked_at, venue_raw::jsonb, the lifecycle CHECK accepting our states,
audit rows written — and the headline invariant: a submit→reject sequence ends
`exchange_rejected`/FAILED, never `completed`.

Loud-skips ONLY when docker is genuinely unavailable or the NS repo is not beside
this one (never a silent pass — feedback_skip_in_acceptance_gates_is_silent_failure).
"""
from __future__ import annotations

import importlib.util
import os
import time
import uuid
from pathlib import Path

import pytest

from tests.test_initdb_replay import (
    IMAGE,
    INIT_DIR,
    _BOOT_TIMEOUT_S,
    _INIT_DONE_MARKER,
    _docker,
    _logs,
    _require_docker_and_image,
)

_USER = "nt_trading_ops"
_DB = "nt_trading"
_PW = "projection-gate"

# sibling repo: /home/neelesh/Nautilus_Strategies/strategies/shared/command_projection.py
_NS_MODULE = (
    Path(__file__).resolve().parents[2]
    / "Nautilus_Strategies" / "strategies" / "shared" / "command_projection.py"
)


def _load_projection_module():
    if not _NS_MODULE.exists():
        pytest.skip(f"Nautilus_Strategies command_projection not found at {_NS_MODULE}")
    spec = importlib.util.spec_from_file_location("ns_command_projection", _NS_MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mapped_port(name: str) -> str:
    return _docker(
        "inspect", "-f",
        "{{(index (index .NetworkSettings.Ports \"5432/tcp\") 0).HostPort}}", name,
    ).stdout.strip()


@pytest.fixture(scope="module")
def pg_conn():
    _require_docker_and_image()
    import psycopg2

    name = f"nt-projection-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", name)
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "-e", f"POSTGRES_DB={_DB}",
            "-e", f"POSTGRES_USER={_USER}",
            "-e", f"POSTGRES_PASSWORD={_PW}",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",
            "-p", "127.0.0.1::5432",
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
            IMAGE, "postgres",
        )
        assert run.returncode == 0, f"docker run failed: {run.stderr}"
        outcome = "timeout"
        while time.time() - start < _BOOT_TIMEOUT_S:
            status = _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip()
            if status == "exited":
                outcome = "exited"
                break
            ready = _docker("exec", name, "pg_isready", "-U", _USER, "-d", _DB).returncode == 0
            if ready and _INIT_DONE_MARKER in _logs(name):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", (
            f"throwaway PG did not init cleanly (outcome={outcome}).\n"
            + "\n".join(_logs(name).splitlines()[-30:])
        )
        port = _mapped_port(name)
        assert port, "no published host port for the throwaway PG"
        dsn = f"postgresql://{_USER}:{_PW}@127.0.0.1:{port}/{_DB}"
        conn = psycopg2.connect(dsn, connect_timeout=10)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO strategies (id, display_name, status) VALUES (%s,%s,'online') "
                "ON CONFLICT (id) DO NOTHING",
                ("PROJ-SID", "proj"),
            )
        yield conn
        conn.close()
    finally:
        _docker("rm", "-f", name)


def _seed_command(conn, *, lifecycle="claimed", status="processing") -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
            "lifecycle_state) VALUES ('PROJ-SID','force_exit','{}', EXTRACT(EPOCH FROM now()), "
            "%s, %s) RETURNING id",
            (status, lifecycle),
        )
        return cur.fetchone()[0]


def _read(conn, cmd_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT lifecycle_state, status, failure_stage, error_code, next_action, "
            "venue_raw, client_order_ids, completed_at FROM nui_commands WHERE id=%s",
            (cmd_id,),
        )
        cols = ["lifecycle_state", "status", "failure_stage", "error_code",
                "next_action", "venue_raw", "client_order_ids", "completed_at"]
        return dict(zip(cols, cur.fetchone()))


def _audit_count(conn, cmd_id) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM nui_audit_log WHERE command_id=%s", (cmd_id,))
        return cur.fetchone()[0]


def _proj(mod, conn):
    return mod.CommandProjection(conn_getter=lambda: conn)


# ── happy path: submitted → accepted → filled = completed ────────────────────
def test_full_fill_reaches_completed(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    assert p.project_order_event(command_id=cid, client_order_id="O-A",
                                 event_type="SUBMITTED", leaves_qty=None) == "submitted_to_exchange"
    assert p.project_order_event(command_id=cid, client_order_id="O-A",
                                 event_type="ACCEPTED", leaves_qty=None) == "exchange_accepted"
    assert p.project_order_event(command_id=cid, client_order_id="O-A",
                                 event_type="FILLED", leaves_qty=0, ts=1000.0) == "completed"
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "completed"
    assert r["status"] == "done"
    assert r["completed_at"] == 1000.0
    assert r["client_order_ids"] == ["O-A"]   # appended once, deduped
    assert _audit_count(pg_conn, cid) == 3    # one per real transition


# ── false-success impossible: submit → reject = exchange_rejected, NOT completed
def test_reject_after_submit_is_failed_with_evidence(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    p.project_order_event(command_id=cid, client_order_id="O-R",
                          event_type="SUBMITTED", leaves_qty=None)
    out = p.project_order_event(
        command_id=cid, client_order_id="O-R", event_type="REJECTED", leaves_qty=None,
        reason="APIError(code=-2019): Margin is insufficient", venue_order_id="V-1",
    )
    assert out == "exchange_rejected"
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "exchange_rejected"
    assert r["status"] == "failed"
    assert r["failure_stage"] == "venue"
    assert r["error_code"] == "-2019"
    assert r["next_action"]
    assert r["venue_raw"]["reason"] == "APIError(code=-2019): Margin is insufficient"


# ── terminal-sticky: a late event never overwrites a completed command ────────
def test_late_event_never_overwrites_terminal(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    p.project_order_event(command_id=cid, client_order_id="O-1",
                          event_type="FILLED", leaves_qty=0)
    before = _read(pg_conn, cid)
    assert before["lifecycle_state"] == "completed"
    # a stray REJECTED arrives late (FSM race) — must be ignored
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="REJECTED", leaves_qty=None) is None
    after = _read(pg_conn, cid)
    assert after["lifecycle_state"] == "completed"
    assert after["status"] == "done"


# ── partial then full fill, multi-order append ───────────────────────────────
def test_partial_then_full_fill(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="FILLED", leaves_qty=5) == "partially_filled"
    assert p.project_order_event(command_id=cid, client_order_id="O-2",
                                 event_type="FILLED", leaves_qty=0) == "completed"
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "completed"
    assert sorted(r["client_order_ids"]) == ["O-1", "O-2"]


# ── no downgrade: a stale SUBMITTED after ACCEPTED is ignored ─────────────────
def test_no_downgrade(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    p.project_order_event(command_id=cid, client_order_id="O-1",
                          event_type="ACCEPTED", leaves_qty=None)
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="SUBMITTED", leaves_qty=None) is None
    assert _read(pg_conn, cid)["lifecycle_state"] == "exchange_accepted"


# ── Fix 2: a full fill supersedes a prior cancelled (venue cancels remainder
#    before reporting the fill) — position is flat, so completed must win ────────
def test_full_fill_supersedes_cancelled(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="CANCELED", leaves_qty=None) == "cancelled"
    assert _read(pg_conn, cid)["status"] == "failed"   # projection's own soft terminal
    # the fill that proves the position is flat arrives late — must supersede
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="FILLED", leaves_qty=0) == "completed"
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "completed"
    assert r["status"] == "done"


# ── Fix 1: a LEGACY-set terminal status (status terminal, lifecycle non-terminal)
#    must never be revived by a late event ──────────────────────────────────────
def test_legacy_failed_status_not_resurrected(pg_conn):
    mod = _load_projection_module()
    # legacy completer wrote status='failed' WITHOUT touching lifecycle_state
    cid = _seed_command(pg_conn, lifecycle="claimed", status="failed")
    p = _proj(mod, pg_conn)
    assert p.project_order_event(command_id=cid, client_order_id="O-1",
                                 event_type="FILLED", leaves_qty=0) is None
    r = _read(pg_conn, cid)
    assert r["status"] == "failed"            # NOT revived to done
    assert r["lifecycle_state"] == "claimed"  # untouched


# ── foreign command_id is a no-op (NULL-correlation tolerance) ────────────────
def test_unknown_command_id_noop(pg_conn):
    mod = _load_projection_module()
    p = _proj(mod, pg_conn)
    assert p.project_order_event(command_id=999999, client_order_id="O-X",
                                 event_type="FILLED", leaves_qty=0) is None


# ── Fix 5 (audit H5): a projection-driven terminal releases the idempotency key ─
def test_projection_terminal_releases_idempotency_key(pg_conn):
    import psycopg2
    mod = _load_projection_module()
    key = "IDEM-PROJ-RELEASE"
    # an active command holding the idempotency key
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
            "lifecycle_state, idempotency_key) VALUES ('PROJ-SID','force_exit','{}', "
            "EXTRACT(EPOCH FROM now()), 'processing', 'claimed', %s) RETURNING id",
            (key,),
        )
        cid = cur.fetchone()[0]
    # while active, a second row with the same key is blocked by the partial unique index
    with pytest.raises(psycopg2.errors.UniqueViolation):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
                "lifecycle_state, idempotency_key) VALUES ('PROJ-SID','force_exit','{}', "
                "EXTRACT(EPOCH FROM now()), 'pending', 'queued', %s)",
                (key,),
            )
    # drive the first command to a terminal via the projection (status → 'done')
    p = _proj(mod, pg_conn)
    p.project_order_event(command_id=cid, client_order_id="O-1",
                          event_type="FILLED", leaves_qty=0)
    assert _read(pg_conn, cid)["status"] == "done"
    # now the SAME key is free again — a new active command inserts cleanly
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
            "lifecycle_state, idempotency_key) VALUES ('PROJ-SID','force_exit','{}', "
            "EXTRACT(EPOCH FROM now()), 'pending', 'queued', %s) RETURNING id",
            (key,),
        )
        assert cur.fetchone()[0] != cid


# ── nt_denied (risk reject) is terminal failed with stage=nt_risk ─────────────
def test_nt_denied_failure_stage(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command(pg_conn)
    p = _proj(mod, pg_conn)
    out = p.project_order_event(command_id=cid, client_order_id="O-D",
                                event_type="DENIED", leaves_qty=None,
                                reason="risk: max notional exceeded")
    assert out == "nt_denied"
    r = _read(pg_conn, cid)
    assert r["status"] == "failed"
    assert r["failure_stage"] == "nt_risk"


# ── M-CL3 3h A1: order path must not complete a MULTI-target (close-all) force_exit ──

def test_order_path_multi_target_fill_demoted_then_position_completes(pg_conn):
    """A1 (CRITICAL): a close-all force_exit (2 targets) must NOT complete when its
    first tagged close fills — the order path demotes the fill to partially_filled;
    only the position path completes once BOTH targets are flat."""
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-A1", "PID-A2"])
    p = _proj(mod, pg_conn)
    # First close order fully fills → must NOT complete (demoted).
    p.project_order_event(command_id=cid, client_order_id="O-A1",
                          event_type="SUBMITTED", leaves_qty=None)
    out = p.project_order_event(command_id=cid, client_order_id="O-A1",
                                event_type="FILLED", leaves_qty=0)
    assert out == "partially_filled"
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "partially_filled" and r["status"] == "processing"
    # Now both positions flatten → position path completes.
    _seed_live_trade(pg_conn, "PID-A1", symbol="A1MULTIUSDT", status="closed")
    assert p.project_position_event(nt_position_id="PID-A2", event_type="PositionClosed") == [cid]
    assert _read(pg_conn, cid)["status"] == "done"


# ── M-CL3 3h A3: idempotency overlap query (init 49 target_position_ids && operator) ──

def _has_earlier_inflight(conn, command_id, targets):
    """Mirror of client.has_earlier_inflight_force_exit's SQL, proven against the
    real schema (psycopg2 %s here; the SDK client uses its ?→%s wrapper)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM nui_commands WHERE lower(command)='force_exit' AND id < %s "  # I-2: mirror prod case-insensitive dedup
            "AND status NOT IN ('done','failed') AND target_position_ids && %s LIMIT 1",
            (command_id, list(targets)),
        )
        return cur.fetchone() is not None


def test_a3_overlap_detects_earlier_active_force_exit(pg_conn):
    earlier = _seed_command_with_targets(pg_conn, ["PID-DUP1", "PID-DUP2"], status="processing")
    later = _seed_command_with_targets(pg_conn, ["PID-DUP2"], status="processing")
    assert later > earlier
    # the later command sees the earlier active one targeting PID-DUP2
    assert _has_earlier_inflight(pg_conn, later, ["PID-DUP2"]) is True
    # the earlier command does NOT defer to the later (id < tiebreaker)
    assert _has_earlier_inflight(pg_conn, earlier, ["PID-DUP1", "PID-DUP2"]) is False


def test_a3_overlap_ignores_terminal_and_nonoverlapping(pg_conn):
    done = _seed_command_with_targets(pg_conn, ["PID-Q1"], lifecycle="completed", status="done")
    other = _seed_command_with_targets(pg_conn, ["PID-Q2"], status="processing")
    probe = _seed_command_with_targets(pg_conn, ["PID-Q1", "PID-Q3"], status="processing")
    # PID-Q1's earlier command is terminal (done) → not in-flight; PID-Q3 has none.
    assert _has_earlier_inflight(pg_conn, probe, ["PID-Q1", "PID-Q3"]) is False


# ── M-CL3 3e: position-flat completion (real init 49 target_position_ids + live_trades) ──

def _seed_command_with_targets(conn, targets, *, lifecycle="submitted_to_exchange",
                               status="processing") -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
            "lifecycle_state, target_position_ids) "
            "VALUES ('PROJ-SID','force_exit','{}', EXTRACT(EPOCH FROM now()), %s, %s, %s) "
            "RETURNING id",
            (status, lifecycle, list(targets)),
        )
        return cur.fetchone()[0]


def _seed_live_trade(conn, nt_position_id, *, symbol="BTCUSDT", status="open"):
    # uniq_live_trades_open is a partial unique index on (strategy_id, symbol,
    # pos_dir) WHERE status='open' — distinct OPEN positions need distinct symbols.
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO live_trades (strategy_id, symbol, side, pos_dir, status, nt_position_id) "
            "VALUES ('PROJ-SID',%s,'buy',1,%s,%s)",
            (symbol, status, nt_position_id),
        )


def test_position_single_target_completes(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-S1"])
    _seed_live_trade(pg_conn, "PID-S1", symbol="SINGLEUSDT", status="open")
    p = _proj(mod, pg_conn)
    # The just-closed position is flat by virtue of the event (exclude_pid), so a
    # single-target force_exit completes on its PositionClosed regardless of the
    # live_trades writer timing.
    done = p.project_position_event(nt_position_id="PID-S1", event_type="PositionClosed",
                                    ts=1000.0)
    assert done == [cid]
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "completed" and r["status"] == "done"
    assert r["completed_at"] == 1000.0
    assert _audit_count(pg_conn, cid) == 1


def test_position_other_target_open_blocks_then_completes(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-M1", "PID-M2"])
    _seed_live_trade(pg_conn, "PID-M1", symbol="MULTAUSDT", status="open")
    _seed_live_trade(pg_conn, "PID-M2", symbol="MULTBUSDT", status="open")
    p = _proj(mod, pg_conn)
    # M1 closes: the SDK writer flips M1's live_trades to closed, then PositionClosed
    # (M1) fires. M2 is still open → must NOT complete (all targets must be flat).
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE live_trades SET status='closed' WHERE nt_position_id='PID-M1'")
    assert p.project_position_event(nt_position_id="PID-M1", event_type="PositionClosed") == []
    assert _read(pg_conn, cid)["lifecycle_state"] == "submitted_to_exchange"
    # M2 closes: writer flips M2 to closed, PositionClosed(M2) fires → M1 already
    # closed + M2 flat by the event → all targets flat → completed.
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE live_trades SET status='closed' WHERE nt_position_id='PID-M2'")
    assert p.project_position_event(nt_position_id="PID-M2", event_type="PositionClosed") == [cid]
    assert _read(pg_conn, cid)["status"] == "done"


def test_position_non_closed_event_is_noop(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-N1"])
    p = _proj(mod, pg_conn)
    assert p.project_position_event(nt_position_id="PID-N1", event_type="PositionChanged") == []
    assert _read(pg_conn, cid)["lifecycle_state"] == "submitted_to_exchange"


def test_position_does_not_complete_unrelated_command(pg_conn):
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-U1"])
    p = _proj(mod, pg_conn)
    # A different position closing must not touch this command.
    assert p.project_position_event(nt_position_id="PID-OTHER", event_type="PositionClosed") == []
    assert _read(pg_conn, cid)["lifecycle_state"] == "submitted_to_exchange"


def test_position_closed_orphan_other_target_does_not_complete(pg_conn):
    """Audit 3e F1 (CRITICAL): an OTHER target in 'closed_orphan' (NT lost track —
    the venue position MAY still be live) is NOT proven flat → closing the first
    target must NOT complete (no false success with residual exposure)."""
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-O1", "PID-O2"])
    _seed_live_trade(pg_conn, "PID-O1", symbol="ORPHANAUSDT", status="closed")
    _seed_live_trade(pg_conn, "PID-O2", symbol="ORPHANBUSDT", status="closed_orphan")
    p = _proj(mod, pg_conn)
    assert p.project_position_event(nt_position_id="PID-O1", event_type="PositionClosed") == []
    assert _read(pg_conn, cid)["lifecycle_state"] == "submitted_to_exchange"


def test_position_missing_row_other_target_does_not_complete(pg_conn):
    """Audit 3e F2 (HIGH): an OTHER target with NO live_trades row (writer-gap) is
    NOT proven flat → must NOT complete."""
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-G1", "PID-G2-NOROW"])
    _seed_live_trade(pg_conn, "PID-G1", symbol="GAPUSDT", status="closed")
    # PID-G2-NOROW intentionally has no live_trades row.
    p = _proj(mod, pg_conn)
    assert p.project_position_event(nt_position_id="PID-G1", event_type="PositionClosed") == []
    assert _read(pg_conn, cid)["lifecycle_state"] == "submitted_to_exchange"


def test_position_reconciled_closed_other_target_completes(pg_conn):
    """A 'reconciled_closed' target IS venue-confirmed flat → counts toward
    completion (the safe-but-not-over-strict side of the F1 fix)."""
    mod = _load_projection_module()
    cid = _seed_command_with_targets(pg_conn, ["PID-R1", "PID-R2"])
    _seed_live_trade(pg_conn, "PID-R1", symbol="RECONAUSDT", status="reconciled_closed")
    p = _proj(mod, pg_conn)
    # R2 is the just-closed pid (flat by event); R1 reconciled_closed (proven flat).
    assert p.project_position_event(nt_position_id="PID-R2", event_type="PositionClosed") == [cid]
    assert _read(pg_conn, cid)["status"] == "done"


# ── M-CL3 3f: processing-age (no-consumer) reaper backstop ──────────────────
#
# force_exit is claimed LEASE-FREE by the bridge (lease_expires_ts NULL); if the
# projection never completes it the lease-based reaper sweeps never touch it. The
# 3f sweep moves such aged rows to manual_action_required(no_consumer). These call
# the REAL _sweep_no_consumer against the throwaway PG (raw conn wrapped in the
# manager PGConnection) with a fixed `now` so the age is controlled.

_NOW_3F = 2_000_000_000.0  # fixed epoch; seed acked_at relative to it


def _load_reaper():
    try:
        from nui.manager.commands import _sweep_no_consumer, PROCESSING_NO_CONSUMER_SECS
        from nui.manager.db import PGConnection
    except Exception as exc:  # pragma: no cover - import-env guard
        pytest.skip(f"manager reaper not importable: {exc}")
    return _sweep_no_consumer, PROCESSING_NO_CONSUMER_SECS, PGConnection


def _seed_processing_no_lease(conn, targets, *, acked_at, lease_expires_ts=None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status, "
            "lifecycle_state, target_position_ids, acked_at, lease_expires_ts) "
            "VALUES ('PROJ-SID','force_exit','{}', %s, 'processing', 'claimed', %s, %s, %s) "
            "RETURNING id",
            (acked_at, list(targets) if targets else None, acked_at, lease_expires_ts),
        )
        return cur.fetchone()[0]


def test_3f_stuck_lease_free_force_exit_goes_manual_action(pg_conn):
    """A lease-free 'processing' force_exit aged past the threshold, with a target
    that has no proven-flat row, → manual_action_required(no_consumer) + audit."""
    sweep, threshold, PGConnection = _load_reaper()
    cid = _seed_processing_no_lease(
        pg_conn, ["PID-Z1-NOROW"], acked_at=_NOW_3F - (threshold + 100))
    n = sweep(PGConnection(pg_conn), _NOW_3F)
    assert n >= 1
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "manual_action_required"
    assert r["status"] == "failed"
    assert r["failure_stage"] == "no_consumer"
    assert "still be open" in (r["next_action"] or "")
    assert _audit_count(pg_conn, cid) >= 1


def test_3f_recent_processing_not_swept(pg_conn):
    """A lease-free 'processing' row younger than the threshold is left alone (a
    legit in-flight close must not be false-flagged)."""
    sweep, threshold, PGConnection = _load_reaper()
    cid = _seed_processing_no_lease(
        pg_conn, ["PID-Z2"], acked_at=_NOW_3F - 10)  # well under threshold
    sweep(PGConnection(pg_conn), _NOW_3F)
    assert _read(pg_conn, cid)["status"] == "processing"


def test_3f_leased_processing_not_swept_by_no_consumer(pg_conn):
    """A LEASED 'processing' row (lease_expires_ts set, not NULL) is the lease
    reaper's domain — the 3f no-consumer sweep must NOT touch it even when old."""
    sweep, threshold, PGConnection = _load_reaper()
    cid = _seed_processing_no_lease(
        pg_conn, ["PID-Z3"], acked_at=_NOW_3F - (threshold + 100),
        lease_expires_ts=_NOW_3F + 60)  # still-valid lease
    sweep(PGConnection(pg_conn), _NOW_3F)
    assert _read(pg_conn, cid)["status"] == "processing"


def test_3f_still_open_evidence_uses_proven_flat_polarity(pg_conn):
    """Evidence reports only NOT-proven-flat targets: a 'closed' target is flat; a
    'closed_orphan' target (venue may still be live) is reported still-open."""
    import json as _json
    sweep, threshold, PGConnection = _load_reaper()
    cid = _seed_processing_no_lease(
        pg_conn, ["PID-Y1", "PID-Y2"], acked_at=_NOW_3F - (threshold + 100))
    _seed_live_trade(pg_conn, "PID-Y1", symbol="EVIDAUSDT", status="closed")
    _seed_live_trade(pg_conn, "PID-Y2", symbol="EVIDBUSDT", status="closed_orphan")
    sweep(PGConnection(pg_conn), _NOW_3F)
    r = _read(pg_conn, cid)
    assert r["lifecycle_state"] == "manual_action_required"
    evidence = r["venue_raw"] if isinstance(r["venue_raw"], dict) else _json.loads(r["venue_raw"])
    assert evidence["stage"] == "no_consumer"
    assert evidence["still_open_targets"] == ["PID-Y2"]  # Y1 proven flat, Y2 orphan→still-open
