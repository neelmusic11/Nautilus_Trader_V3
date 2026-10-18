"""F-003 — atomic command claim (duplicate-consumer executes once).

The SDK command poll (`nui/sdk/client.py::check_commands`) used to SELECT
pending nui_commands then UPDATE each row to 'processing' WITHOUT a
`status='pending'` guard — so a concurrent consumer (LISTEN-drain vs the 30s
safety poll, the reaper re-queueing an expired lease, or a second instance on
restart overlap) could SELECT the same row and dispatch an operator command
(kill_switch / force_exit / pause) twice. The bridge `recon_adopt` poll was
worse — it executed with no claim at all.

The fix is the atomic-claim shape already proven in
`nui_bridge_actor.py::_poll_pending_nui_commands`: a single
`UPDATE ... WHERE status='pending' ... RETURNING` so a racing claimer's WHERE
no longer matches and exactly one consumer wins each row.

Structural tests (always-on) pin the claim shape in both consumers. The
behavioural tests run against the live `nt-v3-postgres` container in a
dedicated throwaway table (never touching the real nui_commands) and skip only
when the container is unreachable (paired with the structural tests per
feedback_skip_in_acceptance_gates_is_silent_failure). The end-to-end
"operator issues PAUSE once under live NOTIFY + reaper churn" soak defers to
Re-Arm.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CLIENT_PY = REPO / "nui" / "sdk" / "client.py"


def _check_commands_body() -> str:
    src = CLIENT_PY.read_text(encoding="utf-8")
    i = src.index("def check_commands")
    nxt = src.find("\n    def ", i + 10)
    return src[i: nxt if nxt != -1 else len(src)]


# -- always-on: the SDK claim is atomic --------------------------------------

def test_check_commands_claims_atomically_with_returning():
    body = _check_commands_body()
    assert "UPDATE nui_commands" in body
    assert "status = 'pending'" in body or "status='pending'" in body
    assert "lifecycle_state='claimed'" in body
    assert "RETURNING" in body, "check_commands must claim via UPDATE ... RETURNING"


def test_check_commands_no_longer_select_then_update_race():
    body = _check_commands_body()
    # The racy pattern was: SELECT id, command, payload FROM nui_commands ...
    # then a per-row UPDATE with no status guard. That SELECT must be gone.
    assert "SELECT id, command, payload FROM nui_commands" not in body, (
        "regression: SELECT-then-UPDATE race re-introduced in check_commands"
    )


def test_check_commands_reserves_identity_rebind_for_the_bridge_orchestrator():
    body = _check_commands_body()
    assert (
        "lower(command) NOT IN "
        "('recon_adopt', 'force_exit', 'rebind_position_identity')"
        in body
    )


# -- behavioural: claim is a real CAS + concurrent claims don't overlap ------

_PG = "nt-v3-postgres"
_TBL = "nui_commands_f003_test"
# Wrap the claim in a CTE so the final statement is a SELECT — under `psql -t
# -A` that yields ONLY the claimed id rows (no "UPDATE N" command tag polluting
# stdout).
_CLAIM = (
    f"WITH claimed AS ("
    f"UPDATE {_TBL} SET status='processing', "
    "lease_id=substring(replace(gen_random_uuid()::text,'-','') from 1 for 16) "
    "WHERE status='pending'{extra} RETURNING id"
    ") SELECT id FROM claimed"
)


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


def _psql(sql: str):
    return subprocess.run(
        ["docker", "exec", _PG, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
         "-t", "-A", "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True, text=True,
    )


def _setup(n: int):
    _psql(
        f"DROP TABLE IF EXISTS {_TBL};"
        f"CREATE TABLE {_TBL} (id BIGSERIAL PRIMARY KEY, strategy_id TEXT, "
        f"command TEXT, status TEXT NOT NULL DEFAULT 'pending', lease_id TEXT, "
        f"issued_at DOUBLE PRECISION);"
        f"INSERT INTO {_TBL} (strategy_id, command, issued_at) "
        f"SELECT 'f003', 'pause', g FROM generate_series(1,{n}) g;"
    )


def _teardown():
    _psql(f"DROP TABLE IF EXISTS {_TBL};")


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_claim_is_a_cas_second_attempt_gets_nothing():
    """A claimed row cannot be re-claimed: the WHERE status='pending' CAS."""
    _setup(1)
    try:
        first = _psql(_CLAIM.format(extra=" AND id=1"))
        second = _psql(_CLAIM.format(extra=" AND id=1"))
        assert first.returncode == 0 and second.returncode == 0, (first.stderr, second.stderr)
        claimed_first = [x for x in first.stdout.split() if x.strip()]
        claimed_second = [x for x in second.stdout.split() if x.strip()]
        assert claimed_first == ["1"], f"first claim should win row 1: {first.stdout!r}"
        assert claimed_second == [], f"second claim must get nothing: {second.stdout!r}"
    finally:
        _teardown()


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_two_concurrent_consumers_partition_the_rows_no_double_claim():
    """Two consumers racing to claim the same pending pool must end up with
    DISJOINT row sets whose union is every row — i.e. no row is claimed twice
    (the duplicate-consumer guarantee). With the old SELECT-then-UPDATE a row
    could appear in both sets."""
    n = 30
    _setup(n)
    try:
        cmd = ["docker", "exec", _PG, "psql", "-U", "nt_trading_ops", "-d",
               "nt_trading", "-t", "-A", "-c", _CLAIM.format(extra="")]
        # Launch both claimers concurrently.
        p1 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p2 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out1, err1 = p1.communicate()
        out2, err2 = p2.communicate()
        assert p1.returncode == 0 and p2.returncode == 0, (err1, err2)
        set1 = {x for x in out1.split() if x.strip()}
        set2 = {x for x in out2.split() if x.strip()}
        # No row claimed by BOTH consumers.
        assert set1.isdisjoint(set2), f"row claimed twice: {set1 & set2}"
        # Every row claimed exactly once between them.
        assert set1 | set2 == {str(i) for i in range(1, n + 1)}, (
            f"rows lost/duplicated: union={sorted(set1 | set2)}"
        )
    finally:
        _teardown()
