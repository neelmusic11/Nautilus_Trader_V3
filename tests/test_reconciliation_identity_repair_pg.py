"""Real-PostgreSQL replay coverage for identity-repair ledger invariants.

This gate uses the project-standard throwaway fresh-initdb image.  It proves
the migration's database behaviour rather than relying solely on source-text
assertions: receipt recurrence does not advance material version, changed proof
does, stale fingerprints are rejected, and the paired rollback executes after
terminal resolution without leaving dependent functions/triggers behind.
"""
from __future__ import annotations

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
_PW = "identity-repair-gate"


def _mapped_port(name: str) -> str:
    return _docker(
        "inspect", "-f",
        "{{(index (index .NetworkSettings.Ports \"5432/tcp\") 0).HostPort}}", name,
    ).stdout.strip()


@pytest.fixture
def pg_conn():
    _require_docker_and_image()
    psycopg2 = pytest.importorskip("psycopg2")
    name = f"nt-identity-repair-{os.getpid()}-{uuid.uuid4().hex[:8]}"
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
            ready = _docker(
                "exec", name, "pg_isready", "-U", _USER, "-d", _DB,
            ).returncode == 0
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
        conn = psycopg2.connect(
            f"postgresql://{_USER}:{_PW}@127.0.0.1:{port}/{_DB}", connect_timeout=10,
        )
        conn.autocommit = True
        yield conn
        conn.close()
    finally:
        _docker("rm", "-f", name)


def _insert_candidate(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO reconciliation_identity_repairs (
                strategy_id, venue, account_id, position_mode, cache_position_id,
                native_position_id, native_evidence_received_at,
                evidence_snapshot, evidence_snapshot_hash, candidate_fingerprint,
                first_evidence_snapshot, first_evidence_snapshot_hash,
                first_candidate_fingerprint, first_evidence_received_at,
                lifecycle_state
            ) VALUES (
                'S8', 'BINANCE', 'acct-a', 'NET', 'cache-1',
                'native-1', '2026-10-07T00:00:00Z',
                '{"native_position_id":"native-1"}', 'hash-1', 'fingerprint-1',
                '{"native_position_id":"native-1"}', 'hash-1', 'fingerprint-1',
                '2026-10-07T00:00:00Z', 'needs_decision'
            ) RETURNING id
            """
        )
        return cur.fetchone()[0]


def _candidate_state(conn, repair_id: int) -> tuple[int, int, int, str, str, str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT candidate_version, observation_sequence, occurrence_count,
                   candidate_fingerprint, evidence_snapshot_hash, native_position_id
              FROM reconciliation_identity_repairs
             WHERE id = %s
            """,
            (repair_id,),
        )
        return cur.fetchone()


def test_recurrence_material_version_and_rollback_replay(pg_conn) -> None:
    repair_id = _insert_candidate(pg_conn)
    assert _candidate_state(pg_conn, repair_id) == (1, 1, 1, "fingerprint-1", "hash-1", "native-1")

    # Fresh receipt, unchanged material proof: exactly one recurrence increment,
    # never a candidate-version change.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET native_evidence_received_at = '2026-10-07T00:01:00Z',
                   observation_sequence = 2,
                   occurrence_count = 2,
                   last_seen_at = '2026-10-07T00:01:00Z'
             WHERE id = %s
            """,
            (repair_id,),
        )
    assert _candidate_state(pg_conn, repair_id) == (1, 2, 2, "fingerprint-1", "hash-1", "native-1")

    # Changed immutable ownership proof needs a new current fingerprint/snapshot
    # and exactly one material version step, alongside one new receipt.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET native_position_id = 'native-2',
                   native_evidence_received_at = '2026-10-07T00:02:00Z',
                   evidence_snapshot = '{"native_position_id":"native-2"}',
                   evidence_snapshot_hash = 'hash-2',
                   candidate_fingerprint = 'fingerprint-2',
                   candidate_version = 2,
                   observation_sequence = 3,
                   occurrence_count = 3,
                   last_seen_at = '2026-10-07T00:02:00Z'
             WHERE id = %s
            """,
            (repair_id,),
        )
    assert _candidate_state(pg_conn, repair_id) == (2, 3, 3, "fingerprint-2", "hash-2", "native-2")

    # No stale identity may accompany a changed position.  This protects
    # candidate+version command idempotency from being bypassed.
    with pytest.raises(Exception):
        with pg_conn.cursor() as cur:
            cur.execute(
                """
                UPDATE reconciliation_identity_repairs
                   SET native_position_id = 'native-3', candidate_version = 3
                 WHERE id = %s
                """,
                (repair_id,),
            )

    # Candidate must be terminal before fail-closed rollback can remove the
    # ledger.  The script is run as a whole, which also proves drop ordering.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET lifecycle_state = 'resolved_without_rebind'
             WHERE id = %s
            """,
            (repair_id,),
        )
        cur.execute(
            (INIT_DIR.parent / "rollback" / "56_reconciliation_identity_repair.rollback.sql").read_text()
        )
        cur.execute("SELECT to_regclass('reconciliation_identity_repairs')")
        assert cur.fetchone()[0] is None
        cur.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'enforce_reconciliation_identity_repair_predecessor'"
        )
        assert cur.fetchone()[0] == 0
