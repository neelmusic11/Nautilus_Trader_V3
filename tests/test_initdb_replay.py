"""Plan 13 — behavioral fresh-`initdb` replay gate (+ T-P2-13 alembic-on-fresh).

The static drift gate (test_schema_migrations_drift) checks each init file's tail
in isolation; it CANNOT catch an ORDERING failure. This gate actually boots a
throwaway, fully-ephemeral PostgreSQL from postgres/init/ on an EMPTY data dir and
proves the whole set replays clean — the regression that bricked fresh initdb on
2026-06-11 (00_cluster_config tail-INSERT before 00a created the table; musl byte
collation + ON_ERROR_STOP=1) would turn this gate RED.

T-P2-13: the fresh-initdb schema is CI's build state (all init tables, alembic
implicitly at baseline) but it DIVERGES from live (002 applied, 8 tables dropped).
A defective migration (e.g. a future 003 that references a table dropped by 002,
or a column the init files don't create) would pass CI's init replay yet crash the
manager's boot-time assert_alembic_at_head() live. So after the fresh initdb boots
clean we run `alembic upgrade head` against it (mirrors rearm-infra.sh:294-301, via
a one-off manager container sharing the PG netns) and assert alembic reaches head.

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

Requires docker + the postgres image (initdb gate) and additionally the manager
image (alembic gate). Loud-skips ONLY when genuinely unavailable (never a silent
pass — feedback_skip_in_acceptance_gates_is_silent_failure.md).
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import time
import uuid

import pytest

from tests.test_init_file_count import EXPECTED_COUNT, INIT_DIR

IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
MANAGER_IMAGE = os.environ.get("NT_V3_MANAGER_IMAGE", "nt-v3-manager:latest")
_FIRST_FILE_MARKER = "docker-entrypoint-initdb.d/00_cluster_config.sql"
_INIT_DONE_MARKER = "PostgreSQL init process complete"
_BOOT_TIMEOUT_S = 90
_PG_PASSWORD = "replay-gate"
_ALEMBIC_VERSIONS = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions"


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


def _alembic_head() -> str:
    """Compute the head revision from alembic/versions/ — the revision id that
    is no other migration's down_revision. Auto-tracks a future 003."""
    revisions: set[str] = set()
    downs: set[str] = set()
    for f in _ALEMBIC_VERSIONS.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        rm = re.search(r'^revision\s*=\s*["\']([^"\']+)["\']', text, re.M)
        dm = re.search(r'^down_revision\s*=\s*["\']([^"\']+)["\']', text, re.M)
        if rm:
            revisions.add(rm.group(1))
        if dm:
            downs.add(dm.group(1))
    heads = revisions - downs
    assert len(heads) == 1, f"expected exactly one alembic head, found {heads}"
    return heads.pop()


@pytest.fixture(scope="module")
def fresh_initdb_container():
    """Boot ONE throwaway PG from postgres/init/ on an empty data dir, verify it
    came up cleanly, yield its container name; force-remove in teardown. Shared by
    the replay gate and the alembic gate so the ~90s boot happens once."""
    _require_docker_and_image()
    name = f"nt-rearm-replay-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", name)  # pre-flight: no stale same-named container
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "-e", "POSTGRES_DB=nt_trading",
            "-e", "POSTGRES_USER=nt_trading_ops",
            "-e", f"POSTGRES_PASSWORD={_PG_PASSWORD}",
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
        yield name
    finally:
        _docker("rm", "-f", name)


def test_fresh_initdb_replays_clean(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    logs = _logs(name)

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


def test_alembic_upgrades_to_head_on_fresh_initdb(fresh_initdb_container) -> None:
    """T-P2-13: alembic must upgrade cleanly to head against the FRESH-initdb
    schema, catching a migration that CI's init-only replay wouldn't (a 003 that
    breaks against the init table set). Runs in a one-off manager container that
    shares the PG container's network namespace (PG reachable at 127.0.0.1:5432).
    """
    name = fresh_initdb_container
    if _docker("image", "inspect", MANAGER_IMAGE).returncode != 0:
        pytest.skip(
            f"manager image {MANAGER_IMAGE!r} not present — build it "
            f"(docker compose build manager) to run the alembic-on-fresh-initdb gate"
        )

    dsn = f"postgresql://nt_trading_ops:{_PG_PASSWORD}@127.0.0.1:5432/nt_trading"
    # resolve_dsn("trading_ops") prefers *_DSN_FILE env over the direct env var;
    # blank them so a baked *_DSN_FILE in the manager image can't redirect alembic
    # off the throwaway PG (audit P2-13-F1). The netns is already isolated to the
    # throwaway, and the version_num read below (from the throwaway container) is
    # the definitive cross-DB guard: if alembic hit a different PG, the throwaway's
    # alembic_version would be absent and the assertion would fail.
    r = _docker(
        "run", "--rm", "--network", f"container:{name}",
        "-e", f"TRADING_OPS_DSN={dsn}",
        "-e", "TRADING_OPS_DSN_FILE=",
        "-e", "POSTGRES_DSN_FILE=",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", "alembic -c /app/alembic/alembic.ini upgrade head",
        timeout=120,
    )
    assert r.returncode == 0, (
        "alembic upgrade head FAILED against the fresh initdb schema — a "
        "migration is incompatible with CI's build state (the divergence "
        "T-P2-13 exists to catch).\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )

    # alembic_version must now carry the computed head (auto-tracks a future 003).
    head = _alembic_head()
    version = _psql(name, "SELECT version_num FROM alembic_version;")
    assert version == head, (
        f"alembic_version is {version!r} after upgrade head, expected {head!r}."
    )

    # T-P2-04 (behavioral column-type gate): after `alembic upgrade head` the five
    # operational money columns must actually be numeric(20,8). This asserts the real
    # post-migration schema (not the migration source text), closing the audit's H2 gap —
    # the migration-content test is a substring check; THIS proves 004 does what it claims.
    for tbl, col in (
        ("risk_state", "peak_equity"),
        ("strategies", "initial_equity"),
        ("strategies", "equity_peak"),
        ("equity_snapshots", "equity"),
        ("equity_snapshots", "open_pnl"),
    ):
        typ = _psql(
            name,
            "SELECT data_type||'/'||numeric_precision||'/'||numeric_scale "
            "FROM information_schema.columns "
            f"WHERE table_name='{tbl}' AND column_name='{col}';",
        )
        assert typ == "numeric/20/8", (
            f"{tbl}.{col} must be numeric(20,8) after migration 004 (T-P2-04); got {typ!r}"
        )
