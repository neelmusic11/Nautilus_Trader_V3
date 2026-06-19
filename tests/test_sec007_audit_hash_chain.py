"""SEC-007 — audit hash-chain v2 (binds id + version tag) and epoch-aware verifier.

Two layers:
  * STATIC (always run, no docker): the migration encodes the v2 formula with id
    + 'v2' tag + delimiters, ships verify_audit_chain(), the verifier's v1 branch
    mirrors migration 35's frozen formula, hash columns become NOT NULL, and the
    ledger checksum is real (not the authoring PLACEHOLDER).
  * BEHAVIORAL (docker + postgres image; loud-skip when unavailable, never a
    silent pass): boot a fresh PG from postgres/init/, insert real audit rows,
    prove the trigger and verify_audit_chain() AGREE (chain clean), cross-check a
    stored row_hash against an independent Python recompute, and prove the
    verifier actually CATCHES tampering (a stale-hash UPDATE turns it RED).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
INIT_47 = REPO / "postgres" / "init" / "47_audit_hash_includes_id.sql"
INIT_35 = REPO / "postgres" / "init" / "35_audit_log_immutability.sql"
INIT_DIR = REPO / "postgres" / "init"


# ── STATIC ────────────────────────────────────────────────────────────────

def test_v2_formula_binds_id_version_tag_and_full_row():
    body = INIT_47.read_text()
    helper = body.split("CREATE OR REPLACE FUNCTION audit_hash_v2(", 1)[1].split("$$;", 1)[0]
    assert "'v2'" in helper, "v2 hash must bind a version tag so hash_version can't be flipped"
    # full-row coverage: id + every content column incl. detail + command_id
    for arg in ("_id", "_detail", "_command_id", "_action", "_strategy",
                "_payload", "_result", "_actor", "_source", "_ts"):
        assert arg in helper, f"v2 hash must cover {arg}"
    # length-prefixed, injective encoding (not a raw separator)
    assert "octet_length" in helper and "':' ||" in helper, \
        "v2 fields must be length-prefixed (len:value), not raw-concatenated"
    # canonical ts (deterministic regardless of extra_float_digits)
    assert "numeric(20,6)" in helper, "ts must be hashed as canonical numeric, not bare DOUBLE::text"


def test_trigger_serializes_and_delegates_to_helper():
    body = INIT_47.read_text()
    fn = body.split("CREATE OR REPLACE FUNCTION compute_audit_hash()", 1)[1].split("$$;", 1)[0]
    assert "pg_advisory_xact_lock" in fn, "trigger must serialize appenders against chain forking"
    assert "NEW.hash_version := 2" in fn, "trigger must stamp hash_version=2"
    assert "audit_hash_v2(" in fn, "trigger must delegate to the single canonical v2 formula"
    assert "SET search_path" in body.split("compute_audit_hash() RETURNS trigger", 1)[1][:200], \
        "SECURITY DEFINER trigger must pin search_path"


def test_hash_version_column_not_null_default_1():
    body = INIT_47.read_text()
    assert re.search(
        r"ADD COLUMN IF NOT EXISTS hash_version SMALLINT NOT NULL DEFAULT 1",
        body,
    ), "hash_version must be NOT NULL DEFAULT 1 (backfills pre-existing rows to v1)"


def test_hash_columns_set_not_null():
    body = INIT_47.read_text()
    assert "ALTER COLUMN row_hash SET NOT NULL" in body
    assert "ALTER COLUMN prev_hash SET NOT NULL" in body


def test_ships_epoch_aware_verifier():
    body = INIT_47.read_text()
    assert "CREATE OR REPLACE FUNCTION verify_audit_chain()" in body
    # branches on hash_version; v2 branch reuses the SAME helper as the trigger
    # (so the two formulas can never drift)
    assert "hash_version = 2" in body
    vfn = body.split("CREATE OR REPLACE FUNCTION verify_audit_chain()", 1)[1].split("$$;", 1)[0]
    assert "audit_hash_v2(" in vfn, "verifier v2 branch must reuse the canonical helper"
    assert "REVOKE ALL ON FUNCTION verify_audit_chain() FROM PUBLIC" in body


def test_verifier_v1_branch_matches_migration_35_formula():
    """The verifier recomputes v1 rows; its v1 field set MUST match migration 35
    exactly or already-written v1 hashes will read as forged."""
    fields = ["prev_hash", "action", "strategy_id", "payload",
              "result", "actor", "source", "ts"]
    # migration 35's order is the source of truth
    m35 = INIT_35.read_text()
    m35_digest = m35.split("NEW.row_hash := encode(", 1)[1].split("'sha256'", 1)[0]
    for f in fields:
        assert f in m35_digest, f"sanity: {f} expected in migration 35 digest"
    # verifier v1 branch (the ELSE branch) must reference the same fields, in
    # the same order, with NO id and NO version tag.
    v1_branch = INIT_47.read_text().split("-- v1:", 1)[1].split("END IF;", 1)[0]
    assert "r.id" not in v1_branch, "v1 verifier branch must NOT include id"
    assert "'v1'" not in v1_branch and "'v2'" not in v1_branch, \
        "v1 verifier branch must NOT include a version tag"
    last = -1
    for f in fields:
        idx = v1_branch.find(f"r.{f}")
        assert idx > last, f"v1 verifier field order drifted at {f}"
        last = idx


def test_apply_runbook_documents_the_seal():
    body = INIT_47.read_text()
    assert "APPLY-GATED" in body
    assert "audit_hash_epoch_seal" in body, "live-apply runbook must seal the v1 epoch"
    assert "verify_audit_chain()" in body


def test_ledger_checksum_is_real():
    body = INIT_47.read_text()
    m = re.search(r"VALUES \('47_audit_hash_includes_id\.sql', '([0-9a-f]{32})'\)", body)
    assert m, "ledger INSERT must carry a synced 32-hex checksum (not PLACEHOLDER)"


# ── BEHAVIORAL ───────────────────────────────────────────────────────────

IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
_INIT_DONE_MARKER = "PostgreSQL init process complete"
_BOOT_TIMEOUT_S = 90


def _docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def _require_docker_and_image() -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker CLI not available — cannot run the SEC-007 chain gate")
    if _docker("version").returncode != 0:
        pytest.skip("docker daemon not reachable — cannot run the SEC-007 chain gate")
    if _docker("image", "inspect", IMAGE).returncode != 0:
        pytest.skip(f"postgres image {IMAGE!r} not present — build it to run the SEC-007 chain gate")


def _psql(name: str, sql: str) -> str:
    p = _docker("exec", name, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
                "-At", "-c", sql)
    assert p.returncode == 0, f"psql failed: {sql}\n{p.stderr}"
    return p.stdout.strip()


def test_chain_intact_crosscheck_and_tamper_detection() -> None:
    _require_docker_and_image()
    name = f"nt-sec007-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", name)
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "-e", "POSTGRES_DB=nt_trading",
            "-e", "POSTGRES_USER=nt_trading_ops",
            "-e", "POSTGRES_PASSWORD=sec007-gate",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
            IMAGE, "postgres", "-c", "wal_level=replica",
        )
        assert run.returncode == 0, f"docker run failed: {run.stderr}"

        ready = False
        while time.time() - start < _BOOT_TIMEOUT_S:
            status = _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip()
            if status == "exited":
                logs = (_docker("logs", name).stdout or "") + (_docker("logs", name).stderr or "")
                pytest.fail("PG container exited during init:\n" + "\n".join(logs.splitlines()[-40:]))
            if _docker("exec", name, "pg_isready", "-U", "nt_trading_ops",
                       "-d", "nt_trading").returncode == 0:
                logs = (_docker("logs", name).stdout or "") + (_docker("logs", name).stderr or "")
                if _INIT_DONE_MARKER in logs:
                    ready = True
                    break
            time.sleep(2)
        assert ready, "PG did not finish init within timeout"

        # Insert real audit rows (BEFORE INSERT trigger stamps v2 + hashes).
        # Rows 0-2 set EVERY hashed field (incl. strategy_id/detail/command_id)
        # so the Python cross-check below has no NULL-vs-empty fetch ambiguity;
        # row 3 leaves the nullable fields NULL to exercise the helper's NULL
        # branch via the trigger↔verifier self-agreement (verify==0).
        for i in range(3):
            _psql(name,
                  "INSERT INTO nui_audit_log "
                  "(source, actor, action, result, payload, strategy_id, detail, command_id) "
                  f"VALUES ('system','tester','test_action_{i}','ok','payload-{i}',"
                  f"'strat-{i}','detail-{i}',{100 + i});")
        _psql(name,
              "INSERT INTO nui_audit_log (source, actor, action, result, payload) "
              "VALUES ('system','tester','null_fields','ok','p');")

        # 1) trigger and verifier AGREE — clean chain returns zero defects.
        assert _psql(name, "SELECT count(*) FROM verify_audit_chain();") == "0", \
            "verify_audit_chain() flagged a clean freshly-built chain"

        # 2) every row is v2 and hashes are non-null.
        assert _psql(name, "SELECT count(*) FROM nui_audit_log WHERE hash_version <> 2;") == "0"
        assert _psql(name,
                     "SELECT count(*) FROM nui_audit_log "
                     "WHERE row_hash IS NULL OR prev_hash IS NULL;") == "0"

        # 3) independent cross-check: recompute row 1's hash in Python with the
        #    SAME length-prefixed encoding (ts as canonical numeric(20,6); all
        #    fields non-null on this row) and assert it equals the stored hash.
        #    Catches any drift between the SQL formula and its documented spec.
        #    (psql -At joins columns with '|'; none of this row's values contain
        #     '|', so the split is safe.)
        (rid, prev, action, sid, payload, result, actor, source,
         ts_txt, detail, cmd, stored) = _psql(name,
            "SELECT id::text, prev_hash, action, strategy_id, payload, result, "
            "actor, source, ts::numeric(20,6)::text, detail, command_id::text, "
            "row_hash FROM nui_audit_log WHERE action='test_action_0' LIMIT 1;"
        ).split("|")

        def lp(s: str) -> str:  # length-prefixed, matching the SQL helper
            return f"{len(s.encode())}:{s}"

        preimage = "v2" + "".join(lp(x) for x in
                                  [rid, prev, action, sid, payload, result,
                                   actor, source, ts_txt, detail, cmd])
        recomputed = hashlib.sha256(preimage.encode()).hexdigest()
        assert recomputed == stored, (
            "Python recompute of the v2 formula disagrees with the SQL trigger — "
            f"formula drift.\n recomputed={recomputed}\n stored    ={stored}"
        )

        # 4) tamper detection: the bootstrap superuser can UPDATE (no BEFORE
        #    UPDATE trigger → row_hash goes stale). The verifier must catch it.
        second_id = _psql(name, "SELECT id FROM nui_audit_log ORDER BY id ASC OFFSET 1 LIMIT 1;")
        _psql(name, f"UPDATE nui_audit_log SET payload='tampered' WHERE id={second_id};")
        defects = _psql(name, "SELECT bad_id, reason FROM verify_audit_chain();")
        assert defects, "verifier did NOT detect a tampered row — it is not actually verifying"
        assert second_id in defects and "row_hash mismatch" in defects, (
            f"verifier flagged the wrong defect for tampered id={second_id}: {defects!r}"
        )
    finally:
        _docker("rm", "-f", name)
