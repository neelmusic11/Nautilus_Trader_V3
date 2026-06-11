"""Plan 13 — behavioral fresh-`initdb` replay gate.

The static drift gate (test_schema_migrations_drift) checks each init file's tail
in isolation; it CANNOT catch an ORDERING failure. This gate actually boots a
throwaway, fully-ephemeral PostgreSQL from postgres/init/ on an EMPTY data dir and
proves the whole set replays clean — the regression that bricked fresh initdb on
2026-06-11 (00_cluster_config tail-INSERT before 00a created the table; musl byte
collation + ON_ERROR_STOP=1) would turn this gate RED.

Hardened against false-pass (audit edge F1/F2, adversarial #3/#4):
  * EMPTY PGDATA guaranteed — container-internal storage only (no host volume),
    unique container name, `docker rm -f` pre-flight + in finally (no orphan, no
    silent reuse of a carried-over ledger).
  * INIT ACTUALLY RAN — assert the entrypoint logged it running the first init
    file AND that every ledger row's applied_ts is within this run (a stale
    carried ledger can't satisfy that) AND the container did not exit non-zero.
  * COMPLETION not just count — assert no `ERROR:`/`FATAL:` in the init logs
    (NOTICE/WARNING allowed: role-missing + DROP ... IF EXISTS NOTICEs are normal),
    ledger count == EXPECTED_COUNT (imported, not re-globbed), and set-equality of
    ledger filenames == disk basenames.

Requires docker + the postgres image. Loud-skips ONLY when genuinely unavailable
(never a silent pass — feedback_skip_in_acceptance_gates_is_silent_failure.md).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid

import pytest

from tests.test_init_file_count import EXPECTED_COUNT, INIT_DIR

IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
_FIRST_FILE_MARKER = "docker-entrypoint-initdb.d/00_cluster_config.sql"
_INIT_DONE_MARKER = "PostgreSQL init process complete"
_BOOT_TIMEOUT_S = 90


def _docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout
    )


def _require_docker_and_image() -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker CLI not available — cannot run the initdb replay gate")
    if _docker("version").returncode != 0:
        pytest.skip("docker daemon not reachable — cannot run the initdb replay gate")
    if _docker("image", "inspect", IMAGE).returncode != 0:
        pytest.skip(
            f"postgres image {IMAGE!r} not present — build it "
            f"(docker compose build postgres) to run the initdb replay gate"
        )


def _logs(name: str) -> str:
    p = _docker("logs", name)
    return (p.stdout or "") + (p.stderr or "")


def _psql(name: str, sql: str) -> str:
    p = _docker(
        "exec", name, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
        "-At", "-c", sql,
    )
    return p.stdout.strip()


def test_fresh_initdb_replays_clean() -> None:
    _require_docker_and_image()

    name = f"nt-rearm-replay-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", name)  # pre-flight: no stale same-named container
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "-e", "POSTGRES_DB=nt_trading",
            "-e", "POSTGRES_USER=nt_trading_ops",
            "-e", "POSTGRES_PASSWORD=replay-gate",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",  # container-internal
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
            IMAGE, "postgres", "-c", "wal_level=replica",
        )
        assert run.returncode == 0, f"docker run failed: {run.stderr}"

        # Wait for init to complete (real server up) OR the container to die.
        outcome = "timeout"
        while time.time() - start < _BOOT_TIMEOUT_S:
            status = _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip()
            if status == "exited":
                code = _docker("inspect", "-f", "{{.State.ExitCode}}", name).stdout.strip()
                outcome = f"exited:{code}"
                break
            ready = _docker("exec", name, "pg_isready", "-U", "nt_trading_ops",
                            "-d", "nt_trading").returncode == 0
            if ready and _INIT_DONE_MARKER in _logs(name):
                outcome = "init_ok"
                break
            time.sleep(2)

        logs = _logs(name)
        assert outcome == "init_ok", (
            f"fresh initdb did not complete cleanly (outcome={outcome}). "
            f"This is the ordering/replay failure the gate exists to catch.\n"
            f"--- container logs (tail) ---\n" + "\n".join(logs.splitlines()[-40:])
        )

        # Init ACTUALLY ran (not a skipped non-empty PGDATA).
        assert _FIRST_FILE_MARKER in logs, (
            "entrypoint never logged running 00_cluster_config.sql — PGDATA was "
            "not empty, so init was SKIPPED and this gate would false-pass.\n"
            + "\n".join(logs.splitlines()[-40:])
        )

        # No hard errors in the init phase (NOTICE/WARNING are allowed).
        bad = [
            ln for ln in logs.splitlines()
            if ("ERROR:" in ln or "FATAL:" in ln)
            and "archiver" not in ln and "archive_command" not in ln
        ]
        assert not bad, "init produced ERROR/FATAL lines:\n" + "\n".join(bad)

        # Ledger == disk, and freshly written in THIS run.
        rows = int(_psql(name, "SELECT count(*) FROM schema_migrations;"))
        assert rows == EXPECTED_COUNT, (
            f"schema_migrations has {rows} rows, expected EXPECTED_COUNT="
            f"{EXPECTED_COUNT} (one per init file)."
        )
        fresh = int(_psql(
            name,
            "SELECT count(*) FROM schema_migrations "
            "WHERE applied_ts > now() - interval '1 hour';",
        ))
        assert fresh == EXPECTED_COUNT, (
            f"only {fresh}/{EXPECTED_COUNT} ledger rows are recent — a stale "
            f"carried-over ledger would make this gate lie."
        )

        ledger_names = set(
            _psql(name, "SELECT filename FROM schema_migrations;").splitlines()
        )
        disk_names = {p.name for p in INIT_DIR.glob("*.sql")}
        assert ledger_names == disk_names, (
            "ledger filenames != disk init basenames.\n"
            f"only in ledger: {sorted(ledger_names - disk_names)}\n"
            f"only on disk:   {sorted(disk_names - ledger_names)}"
        )
    finally:
        _docker("rm", "-f", name)
