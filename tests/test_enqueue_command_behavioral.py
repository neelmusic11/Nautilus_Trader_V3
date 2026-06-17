"""Behavioral gate for the canonical command ingress (Phase 15 M-CL1, H1).

Spins a THROWAWAY PostgreSQL initialized from `postgres/init/` (so the schema
includes init 48's lifecycle columns + active-idempotency index), points the
DSN resolver at it, and drives the REAL `enqueue_command` against it. This is the
behavioral counterpart the AST/source-grep tests cannot give — it would have
caught a missing column / wrong INSERT shape / lastrowid break / dedupe bug.

Loud-skips ONLY when docker is genuinely unavailable (never a silent pass —
feedback_skip_in_acceptance_gates_is_silent_failure.md).

Requires docker + the postgres image (same as test_initdb_replay).
"""
from __future__ import annotations

import json
import os
import time
import uuid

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
_PW = "replay-gate"


def _mapped_port(name: str) -> str:
    out = _docker(
        "inspect", "-f",
        "{{(index (index .NetworkSettings.Ports \"5432/tcp\") 0).HostPort}}", name,
    ).stdout.strip()
    return out


@pytest.fixture(scope="module")
def pg_dsn():
    _require_docker_and_image()
    name = f"nt-enqueue-behav-{os.getpid()}-{uuid.uuid4().hex[:8]}"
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
        # Point the DSN resolver at the throwaway PG for enqueue_command's get_db().
        os.environ["TRADING_OPS_DSN"] = dsn
        # Seed one strategy row (enqueue_command validates the strategy exists).
        import psycopg2
        conn = psycopg2.connect(dsn, connect_timeout=10)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO strategies (id, display_name, status) VALUES (%s,%s,'online') "
                "ON CONFLICT (id) DO NOTHING",
                ("BEHAV-SID", "behav"),
            )
        conn.close()
        yield dsn
    finally:
        _docker("rm", "-f", name)
        os.environ.pop("TRADING_OPS_DSN", None)


def _row(dsn, cmd_id):
    import psycopg2
    conn = psycopg2.connect(dsn, connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT command, status, lifecycle_state, correlation_id, idempotency_key, "
                "target_symbol FROM nui_commands WHERE id=%s", (cmd_id,))
            return cur.fetchone()
    finally:
        conn.close()


def test_enqueue_command_inserts_normalized_lifecycle_row(pg_dsn):
    from nui.manager import commands as C
    # Uppercase alias normalizes to canonical 'force_exit'.
    r = C.enqueue_command("BEHAV-SID", "FORCE_EXIT", {"tradeid": "all", "symbol": "BTCUSDT"},
                          source="test", actor="behav")
    assert r["command"] == "force_exit"
    assert r["deduped"] is False
    assert r["lifecycle_state"] == "queued"
    assert r["correlation_id"]
    command, status, lifecycle, corr, idem, tgt_sym = _row(pg_dsn, r["command_id"])
    assert command == "force_exit"
    assert status == "pending"           # back-compat mirror
    assert lifecycle == "queued"         # fine-grained truth
    assert corr == r["correlation_id"]
    assert idem                          # idempotency_key populated
    assert tgt_sym == "BTCUSDT"          # target extracted from payload


def test_enqueue_command_dedupes_identical_within_window(pg_dsn):
    from nui.manager import commands as C
    p = {"tradeid": "all"}
    a = C.enqueue_command("BEHAV-SID", "force_exit", p, source="test")
    b = C.enqueue_command("BEHAV-SID", "FORCE_EXIT", p, source="test")  # alias + same payload
    assert b["deduped"] is True, "identical active command must dedupe"
    assert b["command_id"] == a["command_id"], "dedupe must return the existing row"


def test_terminal_status_releases_idempotency_key(pg_dsn):
    import psycopg2
    from nui.manager import commands as C
    p = {"tradeid": "RELEASE-TEST"}
    a = C.enqueue_command("BEHAV-SID", "force_exit", p, source="test")
    # Mark the first command terminal via the status mirror (as a consumer would).
    conn = psycopg2.connect(pg_dsn, connect_timeout=10)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("UPDATE nui_commands SET status='done' WHERE id=%s", (a["command_id"],))
    conn.close()
    # A new identical command must NOT dedupe — the key was released.
    b = C.enqueue_command("BEHAV-SID", "force_exit", p, source="test")
    assert b["deduped"] is False, "terminal status must release the idempotency key"
    assert b["command_id"] != a["command_id"]
