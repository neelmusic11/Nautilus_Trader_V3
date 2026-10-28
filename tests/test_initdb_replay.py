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

import json
import os
import pathlib
import re
import shutil
import subprocess
import time
import uuid

import pytest

from tests.test_init_file_count import EXPECTED_COUNT, INIT_DIR
from tests.test_assert_alembic_head_messages import _revision_metadata

IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
MANAGER_IMAGE = os.environ.get("NT_V3_MANAGER_IMAGE", "nt-v3-manager:latest")
_FIRST_FILE_MARKER = "docker-entrypoint-initdb.d/00_cluster_config.sql"
_INIT_DONE_MARKER = "PostgreSQL init process complete"
_BOOT_TIMEOUT_S = 90
_PG_PASSWORD = "replay-gate"
_ALEMBIC_VERSIONS = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions"
_ALEMBIC_ROOT = _ALEMBIC_VERSIONS.parent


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


def _alembic_head(versions_dir: pathlib.Path = _ALEMBIC_VERSIONS) -> str:
    """Compute the head revision from alembic/versions/ — the revision id that
    is no other migration's down_revision. Auto-tracks a future 003."""
    revisions: set[str] = set()
    downs: set[str] = set()
    for migration in versions_dir.glob("*.py"):
        revision, down_revisions = _revision_metadata(migration)
        revisions.add(revision)
        downs.update(down_revisions)
    heads = revisions - downs
    assert len(heads) == 1, f"expected exactly one alembic head, found {heads}"
    return heads.pop()


def test_alembic_head_accepts_annotated_revision_metadata(tmp_path: pathlib.Path) -> None:
    (tmp_path / "013.py").write_text(
        'revision = "013_accounting_transfer_type"\n'
        'down_revision = "012_accounting_journal"\n',
        encoding="utf-8",
    )
    (tmp_path / "014.py").write_text(
        'revision: str = "014_position_capacity_claims"\n'
        'down_revision: str | None = "013_accounting_transfer_type"\n',
        encoding="utf-8",
    )
    assert _alembic_head(tmp_path) == "014_position_capacity_claims"


def _require_manager_image() -> None:
    if _docker("image", "inspect", MANAGER_IMAGE).returncode != 0:
        pytest.skip(
            f"manager image {MANAGER_IMAGE!r} not present — build it "
            f"(docker compose build manager) to run the alembic gate"
        )


def _alembic_upgrade_head(name: str) -> subprocess.CompletedProcess:
    """`alembic upgrade head` in a one-off manager container sharing the throwaway
    PG's netns (mirrors rearm-infra.sh:294-301). Idempotent (no-op at head).

    resolve_dsn("trading_ops") prefers *_DSN_FILE over the direct env var; blank the
    file vars so a baked *_DSN_FILE in the manager image can't redirect alembic off
    the throwaway PG (audit P2-13-F1). The netns is isolated to the throwaway and the
    version_num read from that container is the definitive cross-DB guard."""
    dsn = f"postgresql://nt_trading_ops:{_PG_PASSWORD}@127.0.0.1:5432/nt_trading"
    return _docker(
        "run", "--rm", "--network", f"container:{name}",
        "-e", f"TRADING_OPS_DSN={dsn}",
        "-e", "TRADING_OPS_DSN_FILE=",
        "-e", "POSTGRES_DSN_FILE=",
        "-v", f"{_ALEMBIC_ROOT}:/app/alembic:ro",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", "alembic -c /app/alembic/alembic.ini upgrade head",
        timeout=120,
    )


def _alembic_downgrade(
    name: str,
    target: str,
) -> subprocess.CompletedProcess:
    """Run one explicit downgrade only against the disposable replay database."""
    assert re.fullmatch(r"[a-z0-9_]+", target), target
    dsn = f"postgresql://nt_trading_ops:{_PG_PASSWORD}@127.0.0.1:5432/nt_trading"
    return _docker(
        "run", "--rm", "--network", f"container:{name}",
        "-e", f"TRADING_OPS_DSN={dsn}",
        "-e", "TRADING_OPS_DSN_FILE=",
        "-e", "POSTGRES_DSN_FILE=",
        "-v", f"{_ALEMBIC_ROOT}:/app/alembic:ro",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", f"alembic -c /app/alembic/alembic.ini downgrade {target}",
        timeout=120,
    )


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
            "--tmpfs", "/var/lib/postgresql/data",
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

    tmpfs_config = json.loads(
        _docker("inspect", "-f", "{{json .HostConfig.Tmpfs}}", name).stdout
    )
    assert "/var/lib/postgresql/data" in tmpfs_config, (
        "disposable PostgreSQL must override the image VOLUME with tmpfs; "
        f"got tmpfs configuration {tmpfs_config!r}"
    )


def test_alembic_upgrades_to_head_on_fresh_initdb(fresh_initdb_container) -> None:
    """T-P2-13: alembic must upgrade cleanly to head against the FRESH-initdb
    schema, catching a migration that CI's init-only replay wouldn't (a 003 that
    breaks against the init table set). Runs in a one-off manager container that
    shares the PG container's network namespace (PG reachable at 127.0.0.1:5432).
    """
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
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

    registration_trigger = _psql(
        name,
        "SELECT count(*) FROM pg_catalog.pg_trigger AS t "
        "WHERE t.tgrelid = 'public.strategies'::pg_catalog.regclass "
        "AND t.tgname = 'trg_capture_restart_registration' "
        "AND NOT t.tgisinternal "
        "AND pg_catalog.pg_get_triggerdef(t.oid) LIKE '%UPDATE OF registered_at%' "
        "AND pg_catalog.obj_description(t.oid, 'pg_trigger') = "
        "'restart-drawdown-57:registration-trigger:' || t.oid::TEXT || ':' || "
        "pg_catalog.md5(pg_catalog.pg_get_triggerdef(t.oid));",
    )
    assert registration_trigger == "1", (
        "Alembic 005 must recreate the owned registration trigger and its "
        "definition fingerprint after converting strategies.registered_at"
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


# ── T-P2-05 timestamp-integrity gate (D-P2c: timestamptz + documented carve-outs) ──
# After `alembic upgrade head`, the float-epoch (double precision, Unix-epoch-seconds
# written by Python time.time()) application/log/command timestamp columns must be
# timestamptz; equity_snapshots.ts must be DROPPED (redundant with its ts_ns); and NO
# other float-epoch timestamp column may survive except the documented carve-outs. Runs
# on the same fresh-initdb+alembic DB as the T-P2-13 gate — behavioral + CI-real, never
# a silent skip when the images exist (feedback_skip_in_acceptance_gates_is_silent_failure).
_P2_05_TIMESTAMPTZ_COLS = {
    ("metadata", "updated_at"),
    ("notification_events", "created_at"),
    ("notification_events", "sent_at"),
    ("nui_commands", "issued_at"),
    ("nui_commands", "completed_at"),
    ("nui_commands", "acked_at"),
    ("nui_commands", "lease_expires_ts"),
    ("nui_logs", "ts"),
    ("pair_locks", "created_at"),
    ("strategies", "last_heartbeat"),
    ("strategies", "last_data_ts"),
    ("strategies", "registered_at"),
    ("strategies", "peak_seeded_at"),
}
# Stay double precision BY DESIGN (see alembic 005 docstring):
#   nui_audit_log.ts — folded into the immutable audit-hash preimage (migration 47);
#     v_audit_log is a view over it. (command_log.created_ts/sent_ts carve-outs were
#     removed with T-P2-09 — migration 008 drops the whole table, so those float
#     columns no longer exist to be flagged.)
#   nui_commands identity-repair verification deadlines — init/58 deliberately
#     stores executor lease/retry instants as epoch seconds alongside the existing
#     float-epoch nui_commands lifecycle contract.
_P2_05_FLOAT_EPOCH_CARVEOUTS = {
    "nui_audit_log.ts",
    "nui_commands.identity_repair_verification_lease_expires_ts",
    "nui_commands.identity_repair_verification_next_attempt_ts",
    "v_audit_log.ts",
    "v_audit_log.amended_at",
}


def test_p2_05_no_float_epoch_timestamp_columns(fresh_initdb_container) -> None:
    """T-P2-05: migration 005 converts the float-epoch app/log/command stamps to
    timestamptz, drops the redundant equity_snapshots.ts, and leaves only the
    documented float-epoch carve-outs. RED until 005 lands."""
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-05 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )

    # 1) every converted column is timestamptz.
    for tbl, col in sorted(_P2_05_TIMESTAMPTZ_COLS):
        dt = _psql(
            name,
            "SELECT data_type FROM information_schema.columns WHERE "
            f"table_schema='public' AND table_name='{tbl}' AND column_name='{col}';",
        )
        assert dt == "timestamp with time zone", (
            f"{tbl}.{col} is {dt!r} after migration 005, expected timestamptz."
        )

    # 2) equity_snapshots.ts dropped (redundant with ts_ns).
    assert _psql(
        name,
        "SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
        "AND table_name='equity_snapshots' AND column_name='ts';",
    ) == "", "equity_snapshots.ts must be DROPPED by migration 005 (redundant with ts_ns)."

    # 3) no OTHER float-epoch timestamp column survives except documented carve-outs.
    rows = _psql(
        name,
        "SELECT table_name||'.'||column_name FROM information_schema.columns WHERE "
        "table_schema='public' AND data_type='double precision' AND "
        "column_name ~ '(_at$|_ts$|^ts$|heartbeat|expires|issued|completed|acked|registered|seeded)' "
        "ORDER BY 1;",
    )
    found = {ln for ln in rows.splitlines() if ln}
    leftover = found - _P2_05_FLOAT_EPOCH_CARVEOUTS
    assert not leftover, (
        "unexpected float-epoch timestamp columns remain after migration 005 "
        f"(not in the documented carve-out allowlist): {sorted(leftover)}"
    )

    # T-P2-09 coupling (made explicit): command_log.created_ts/sent_ts were the
    # only reason command_log appeared in the carve-out allowlist; they were removed
    # BECAUSE migration 008 drops the whole table. Assert that here so the carve-out
    # edit can't silently pass against a stale image where the table still exists.
    assert _psql(name, "SELECT to_regclass('public.command_log');") == "", (
        "command_log must be dropped by migration 008 (T-P2-09) at head — its "
        "float carve-outs were removed from _P2_05_FLOAT_EPOCH_CARVEOUTS on that basis."
    )


# ── T-P2-11 table-removal gate (queue_fill_alerts → events) ───────────────────
# After `alembic upgrade head`, the queue_fill_alerts table must be GONE — its
# sole writer (NS _insert_queue_fill_alert) was repointed to
# events(category='queue_fill_alert') and migration 006 drops the table. Runs on
# the same fresh-initdb+alembic DB as the T-P2-13 gate. RED until 006 lands.
def test_p2_11_queue_fill_alerts_dropped(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-11 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )
    assert _psql(name, "SELECT to_regclass('public.queue_fill_alerts');") == "", (
        "queue_fill_alerts must be DROPPED by migration 006 (T-P2-11); its writer "
        "now routes to events(category='queue_fill_alert')."
    )


# ── T-P2-10 table-removal gate (drop dead order_book_snapshots) ───────────────
# After `alembic upgrade head`, order_book_snapshots must be GONE — its only writer
# (NS on_order_book_deltas → _upsert_order_book_snapshot) was DEAD CODE (the actor
# never subscribes to order-book deltas) and is removed; migration 007 drops the
# table. Same fresh-initdb+alembic DB as the T-P2-13 gate. RED until 007 lands.
def test_p2_10_order_book_snapshots_dropped(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-10 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )
    assert _psql(name, "SELECT to_regclass('public.order_book_snapshots');") == "", (
        "order_book_snapshots must be DROPPED by migration 007 (T-P2-10); its writer "
        "was dead code (no subscribe_order_book_deltas anywhere)."
    )


# ── T-P2-09 table-removal gate (drop command_log) ─────────────────────────────
# After `alembic upgrade head`, command_log must be GONE — its sole writer
# (ops/telegram-relay/commands_writer.py _write_command_log) is removed: the "sent"
# lifecycle row was redundant with the nui_commands row + nui_audit_log row written
# in the same txn, and the best-effort "failed" row (only on a total nui_commands
# INSERT failure) is retained in the relay log.warning. Migration 008 drops the
# table. Same fresh-initdb+alembic DB as the T-P2-13 gate. RED until 008 lands.
def test_p2_09_command_log_dropped(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-09 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )
    assert _psql(name, "SELECT to_regclass('public.command_log');") == "", (
        "command_log must be DROPPED by migration 008 (T-P2-09); its writer was "
        "removed (lifecycle covered by nui_commands + nui_audit_log)."
    )


# ── T-P2-08 table-removal gate (drop legacy commands) ─────────────────────────
# After `alembic upgrade head`, the legacy `commands` table must be GONE. The
# durable command bus is `nui_commands`; the legacy `commands` table (0 live rows,
# no live writer) had exactly two readers, both handled in the T-P2-08 change:
#   • nui/manager/background.py _reap_stale_pg_commands (UPDATE commands …) —
#     DELETED with its thread registration (the active nui_commands lease reaper
#     _run_command_reaper is a separate function, untouched).
#   • nui/manager/routers/strategies_2.py list_commands
#     (GET /strategies/{sid}/commands) — DELETED (dead route: 0-row table, no live
#     UI consumer; command history is served by /admin/command_metrics +
#     /commands/stuck over nui_commands).
# Migration 009 drops the table. Same fresh-initdb+alembic DB as the T-P2-13 gate.
# RED until 009 lands.
def test_p2_08_commands_dropped(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-08 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )
    assert _psql(name, "SELECT to_regclass('public.commands');") == "", (
        "legacy public.commands must be DROPPED by migration 009 (T-P2-08); its "
        "readers were repointed to nui_commands / removed."
    )


# ── T-P2-07 dead-cluster-removal gate (drop order_attempts + fills + the
#    execution_quality view) ────────────────────────────────────────────────
# After `alembic upgrade head`, the dead 01/11 cluster must be GONE:
#   • public.order_attempts — 0 live rows, no live writer (both repos + SDK swept);
#     the anchor of the drop.
#   • public.fills — 0 live rows, no live writer; FK order_attempt_id → order_attempts.
#   • VIEW public.execution_quality — reads order_attempts; would be silently
#     CASCADE-dropped by the table drop (dropped EXPLICITLY in migration 010).
# Both readers were removed in the T-P2-07 change (operator decisions Q-P2i=drop /
# Q-P2d=delete): GET /strategies/{sid}/execution_quality + its UI panel, and GET
# /strategies/{sid}/pnl_decomposition + pnl_decomposition.py (its only reader).
# Migration 010 drops all three. Same fresh-initdb+alembic DB as the T-P2-13 gate.
# RED until 010 lands.
def test_p2_07_order_attempts_cluster_dropped(fresh_initdb_container) -> None:
    name = fresh_initdb_container
    _require_manager_image()
    r = _alembic_upgrade_head(name)
    assert r.returncode == 0, (
        "alembic upgrade head failed (needed to reach the T-P2-07 end state):\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
    )
    assert _psql(name, "SELECT to_regclass('public.order_attempts');") == "", (
        "public.order_attempts must be DROPPED by migration 010 (T-P2-07); it was "
        "dead (0 rows, no writer)."
    )
    assert _psql(name, "SELECT to_regclass('public.fills');") == "", (
        "public.fills must be DROPPED by migration 010 (T-P2-07); it was dead "
        "(0 rows, no writer; its only reader /pnl_decomposition was deleted)."
    )
    assert _psql(name, "SELECT to_regclass('public.execution_quality');") == "", (
        "the execution_quality VIEW must be DROPPED by migration 010 (T-P2-07); its "
        "endpoint + UI panel were removed (Q-P2i=drop)."
    )


def test_position_capacity_downgrade_round_trips_only_when_quiescent(
    fresh_initdb_container,
) -> None:
    """014 can be removed on a quiescent disposable DB and reapplied cleanly."""
    name = fresh_initdb_container
    _require_manager_image()
    upgraded = _alembic_upgrade_head(name)
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr

    downgraded = _alembic_downgrade(name, "013_accounting_transfer_type")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    assert _psql(name, "SELECT version_num FROM public.alembic_version") == (
        "013_accounting_transfer_type"
    )
    assert _psql(
        name,
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='strategy_instrument_claims' "
        "AND column_name='claim_id'",
    ) == "0"
    assert _psql(
        name,
        "SELECT to_regprocedure("
        "'public.reserve_strategy_position_claim(text,uuid,text,text,text,text)')",
    ) == ""

    reapplied = _alembic_upgrade_head(name)
    assert reapplied.returncode == 0, reapplied.stdout + reapplied.stderr
    assert _psql(name, "SELECT version_num FROM public.alembic_version") == (
        "014_position_capacity_claims"
    )
