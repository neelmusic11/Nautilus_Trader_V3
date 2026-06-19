"""SEC-007 follow-up — scheduled audit-chain verification + external head anchor.

Closes the two deferred residual bullets in
`postgres/init/47_audit_hash_includes_id.sql` §RESIDUAL LIMITS:
  1. verify_audit_chain() was never run on a schedule → tamper-evidence latent.
  2. tail-truncation leaves an internally-valid shorter chain the in-DB walk
     reports clean → needs an external/append-only head anchor.

`scripts/audit-chain-verify.sh` runs nightly from the scheduler crontab, alerts
on any verify_audit_chain() bad row, then records/compares the chain head via
`scripts/_audit_chain_anchor.py`.

Three layers:
  * structural — the wiring (script shape, crontab line, scheduler-run wrapper);
  * anchor behaviour — the REAL checker as a subprocess (exactly how the shell
    invokes it): append on clean, trip on truncation / row-deletion / re-chain /
    delete-and-refill (continuity) / corrupt anchor tail;
  * shell behaviour — the REAL audit-chain-verify.sh run against a stubbed
    `docker`/`psql` on PATH, asserting exit 0/1/2/3 and that an alert is emitted.
No Postgres needed. The live nightly-run proof is the cron firing in production.
"""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "audit-chain-verify.sh"
ANCHOR = REPO / "scripts" / "_audit_chain_anchor.py"
CRONTAB = REPO / "postgres" / "scheduler" / "crontab"


def _load_anchor_module():
    spec = importlib.util.spec_from_file_location("_audit_chain_anchor", ANCHOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── Structural ───────────────────────────────────────────────────────────────
def test_verifier_script_exists_and_executable():
    assert SCRIPT.is_file()
    assert SCRIPT.stat().st_mode & 0o111, "audit-chain-verify.sh must be executable"


def test_verifier_script_shape():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "set -euo pipefail" in src
    assert "verify_audit_chain()" in src
    assert "telegram_alert" in src and "exit 1" in src
    # M3: numeric-validate guard present.
    assert '=~ ^[0-9]+$' in src
    # L2: checker existence guard.
    assert '! -r "$ANCHOR_CHECK"' in src
    # M1: continuity query wired.
    assert "--prev-id-hash-now" in src and "--print-prev-max-id" in src
    # Distinct exit codes.
    assert "exit 2" in src and 'exit "$rc"' in src


def test_anchor_checker_exists_and_executable():
    assert ANCHOR.is_file()
    assert ANCHOR.stat().st_mode & 0o111


def test_crontab_has_audit_chain_line():
    lines = [
        ln for ln in CRONTAB.read_text(encoding="utf-8").splitlines()
        if "audit-chain-verify" in ln and not ln.lstrip().startswith("#")
    ]
    assert len(lines) == 1
    line = lines[0]
    assert "/opt/scheduler-run.sh audit-chain-verify" in line
    assert "DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375" in line
    assert "/opt/nt-v3/scripts/audit-chain-verify.sh" in line
    assert line.split()[0:5] == ["15", "4", "*", "*", "*"]


# ── Anchor checker behaviour (subprocess, as the shell calls it) ─────────────
def _run(anchor, max_id=None, row_count=None, head_hash="", prev_id_hash_now=None,
         update=True, print_prev=False):
    args = [sys.executable, str(ANCHOR), "--anchor-file", str(anchor)]
    if print_prev:
        args.append("--print-prev-max-id")
    else:
        args += ["--max-id", str(max_id), "--row-count", str(row_count),
                 "--head-hash", head_hash, "--ts", "2026-06-19T00:00:00Z"]
        if prev_id_hash_now is not None:
            args += ["--prev-id-hash-now", prev_id_hash_now]
        if update:
            args.append("--update")
    return subprocess.run(args, capture_output=True, text=True)


def test_first_run_ok_and_appends(tmp_path):
    a = tmp_path / "anchor.jsonl"
    r = _run(a, 100, 100, "abc")
    assert r.returncode == 0, r.stderr
    recs = [json.loads(ln) for ln in a.read_text().splitlines() if ln.strip()]
    assert recs == [{"ts": "2026-06-19T00:00:00Z", "max_id": 100, "row_count": 100, "head_hash": "abc"}]


def test_growth_ok(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 100, 100, "abc").returncode == 0
    assert _run(a, 150, 150, "def", prev_id_hash_now="abc").returncode == 0  # row 100 still has "abc"
    assert len(a.read_text().splitlines()) == 2


def test_tail_truncation_trips(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 200, 200, "h200").returncode == 0
    r = _run(a, 180, 180, "h180")
    assert r.returncode == 3 and "tail-truncation" in r.stderr
    assert len(a.read_text().splitlines()) == 1  # violation does not append


def test_row_deletion_trips(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 200, 200, "h").returncode == 0
    r = _run(a, 200, 199, "h")
    assert r.returncode == 3 and "row deletion" in r.stderr


def test_same_head_rechain_trips(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 200, 200, "orig").returncode == 0
    r = _run(a, 200, 200, "rewritten")
    assert r.returncode == 3 and "head rewrite/re-chain" in r.stderr


def test_delete_and_refill_caught_by_continuity(tmp_path):
    """M1: delete the tail then let new rows advance max_id+count back up — the
    in-DB chain stays valid, but the row at the PREVIOUS anchored max_id is gone,
    so the continuity check (prev_id_hash_now='') must trip."""
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 200, 200, "h200").returncode == 0
    # Next run: max_id advanced to 230, count back to 205, but the old head row
    # (id 200) was deleted → its current hash is '' .
    r = _run(a, 230, 205, "h230", prev_id_hash_now="")
    assert r.returncode == 3 and "continuity break" in r.stderr


def test_old_head_inplace_rewrite_caught_by_continuity(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 200, 200, "h200").returncode == 0
    r = _run(a, 230, 230, "h230", prev_id_hash_now="tampered")  # id 200 hash changed
    assert r.returncode == 3 and "continuity break" in r.stderr


def test_corrupt_tail_alerts_not_regress(tmp_path):
    """H2: a corrupt/half-written FINAL line must alert (exit 3), NOT silently
    fall back to an older anchor (which would weaken monotonicity)."""
    a = tmp_path / "anchor.jsonl"
    assert _run(a, 100, 100, "good").returncode == 0
    with a.open("a") as f:
        f.write('{"ts":"x","max_id":150,"row_co')  # torn line
    r = _run(a, 120, 120, "next")
    assert r.returncode == 3 and "corrupt" in r.stderr.lower()
    # print-prev-max-id must ALSO refuse on a corrupt tail.
    rp = _run(a, print_prev=True)
    assert rp.returncode == 3


def test_print_prev_max_id(tmp_path):
    a = tmp_path / "anchor.jsonl"
    assert _run(a, print_prev=True).stdout.strip() == ""  # no anchor yet
    assert _run(a, 42, 42, "h").returncode == 0
    assert _run(a, print_prev=True).stdout.strip() == "42"


def test_module_contract(tmp_path):
    mod = _load_anchor_module()
    assert mod.read_last_anchor(tmp_path / "nope.jsonl") == (None, False)
    ok, reason = mod.check(None, 1, 1, "h")
    assert ok and reason == ""
    # last-line reader returns the trailing record without reading whole file
    a = tmp_path / "x.jsonl"
    for i in range(1, 6):
        mod.append_anchor(a, "t", i * 10, i * 10, f"hash{i}")
    rec, corrupt = mod.read_last_anchor(a)
    assert not corrupt and rec["max_id"] == 50 and rec["head_hash"] == "hash5"


def test_reader_handles_record_larger_than_old_block(tmp_path):
    """R2 MEDIUM regression: the previous reverse-reader truncated a final
    record longer than its 4096-byte block when followed by a newline. The
    tail-read must return the full final line regardless of size."""
    mod = _load_anchor_module()
    a = tmp_path / "big.jsonl"
    mod.append_anchor(a, "t", 1, 1, "h1")
    big_hash = "Z" * 5000  # larger than the old 4096 block
    mod.append_anchor(a, "t", 2, 2, big_hash)  # writer always adds trailing \n
    rec, corrupt = mod.read_last_anchor(a)
    assert not corrupt, "full final record must parse"
    assert rec["max_id"] == 2 and rec["head_hash"] == big_hash


# ── Shell behaviour: real script against a stubbed docker/psql on PATH ───────
@pytest.fixture
def stub_docker(tmp_path):
    """Put a fake `docker` on PATH that answers the script's psql queries from
    env vars, so audit-chain-verify.sh runs end-to-end without Postgres."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "docker"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        # args: exec <container> psql -U <u> -d <db> -tAc <SQL>; SQL is last arg.
        'SQL="${!#}"\n'
        'case "$SQL" in\n'
        '  *"count(*) FROM verify_audit_chain"*) echo "${FAKE_BAD_COUNT:-0}";;\n'
        '  *"string_agg"*) echo "1:bad linkage";;\n'
        '  *"WITH h AS"*) echo "${FAKE_HEAD:-100|100|hh}";;\n'
        '  *"WHERE id ="*) echo "${FAKE_PREV_HASH:-}";;\n'
        '  *) echo "";;\n'
        'esac\n'
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC | stat.S_IRWXU)
    env = dict(os.environ)
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["AUDIT_CHAIN_VERIFY_TELEGRAM"] = "0"  # no network in tests
    env["AUDIT_CHAIN_ANCHOR_FILE"] = str(tmp_path / "anchor.jsonl")
    return env


def _sh(env):
    return subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env)


def test_shell_clean_chain_exits_0_and_anchors(stub_docker):
    stub_docker["FAKE_BAD_COUNT"] = "0"
    stub_docker["FAKE_HEAD"] = "189|189|abc123"
    r = _sh(stub_docker)
    assert r.returncode == 0, r.stderr
    assert "ok: chain clean" in r.stdout
    assert Path(stub_docker["AUDIT_CHAIN_ANCHOR_FILE"]).exists()


def test_shell_tamper_exits_1(stub_docker):
    stub_docker["FAKE_BAD_COUNT"] = "1"
    stub_docker["FAKE_HEAD"] = "189|189|abc123"
    r = _sh(stub_docker)
    assert r.returncode == 1
    assert "TAMPER DETECTED" in r.stderr


def test_shell_nonnumeric_result_exits_2(stub_docker):
    stub_docker["FAKE_BAD_COUNT"] = "ERROR: permission denied"
    r = _sh(stub_docker)
    assert r.returncode == 2
    assert "non-numeric" in r.stderr


def test_shell_missing_checker_exits_2(stub_docker):
    stub_docker["AUDIT_CHAIN_ANCHOR_CHECK"] = "/nonexistent/_anchor.py"
    stub_docker["FAKE_BAD_COUNT"] = "0"
    r = _sh(stub_docker)
    assert r.returncode == 2
    assert "anchor checker not found" in r.stderr


def test_shell_truncation_exits_3(stub_docker):
    """First run anchors at 189; second run reports a lower max_id → exit 3."""
    stub_docker["FAKE_BAD_COUNT"] = "0"
    stub_docker["FAKE_HEAD"] = "189|189|abc123"
    assert _sh(stub_docker).returncode == 0
    stub_docker["FAKE_HEAD"] = "150|150|xyz"  # truncated
    stub_docker["FAKE_PREV_HASH"] = ""  # row 189 gone
    r = _sh(stub_docker)
    assert r.returncode == 3
    assert "VIOLATION" in r.stderr
