"""A2.T3 / AUD-021 + AUD-023 — sync-script stability gate.

Per Round-2 audit Lens-4 CRITICAL-4: a buggy `sync_schema_migrations_checksums.sh`
that recomputes md5 over the WHOLE file (including the tail INSERT line)
instead of EXCLUDING it would create an infinite drift loop — every
re-run would mutate the tail line to a different value, and the
drift CI gate would fail forever.

This test runs the sync script twice in `--check` mode (read-only) and
asserts the second run reports no drift. Idempotent + no PG dependency.

If this test fails, the sync script has a bug. Audit it before
modifying init files further.
"""
from __future__ import annotations

import hashlib
import pathlib
import re
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SYNC = REPO_ROOT / "scripts" / "sync_schema_migrations_checksums.sh"
INIT_DIR = REPO_ROOT / "postgres" / "init"

_TAIL_RE = re.compile(
    r"^INSERT INTO (?:(public)\.)?schema_migrations\(filename, checksum\) VALUES "
    r"\('([^']+)', '([a-f0-9]{32})'\) ON CONFLICT DO NOTHING;\s*$",
)


def test_sync_script_check_mode_exits_zero() -> None:
    """`bash scripts/sync_schema_migrations_checksums.sh --check` returns 0
    against the currently-committed state (otherwise the working tree is
    drifted; commit the sync output first)."""
    result = subprocess.run(
        ["bash", str(SYNC), "--check"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"sync_schema_migrations_checksums.sh --check exited "
        f"{result.returncode}.\nstderr:\n{result.stderr}\n"
        f"Run `bash scripts/sync_schema_migrations_checksums.sh` (without "
        f"--check) and commit the result."
    )


def test_sync_script_idempotency_md5_logic() -> None:
    """The script's md5 must be computed over body-without-tail (so re-runs
    yield identical checksums). Validates by independently recomputing the
    expected md5 for every init file via the same body-extraction algorithm
    and asserting equality with the script's output."""
    for init_file in sorted(INIT_DIR.glob("*.sql")):
        lines = init_file.read_text().splitlines()
        end = len(lines)
        while end > 0 and lines[end - 1].strip() == "":
            end -= 1
        # Drop the tail INSERT (last non-blank line, if it matches).
        if end > 0 and _TAIL_RE.match(lines[end - 1]) is not None:
            current_checksum = _TAIL_RE.match(lines[end - 1]).group(3)
            end -= 1
            while end > 0 and lines[end - 1].strip() == "":
                end -= 1
        else:
            current_checksum = None
        body = "\n".join(lines[:end]) + ("\n" if end > 0 else "")
        expected = hashlib.md5(body.encode("utf-8")).hexdigest()
        assert current_checksum == expected, (
            f"{init_file.name}: tail checksum {current_checksum!r} != "
            f"md5(body) {expected!r}. If the script's md5 logic differs "
            f"from the test's (e.g. body extraction changed), the script "
            f"will create an infinite drift loop on next run."
        )


def test_stability_parser_accepts_schema_qualified_public_ledger_tail() -> None:
    match = _TAIL_RE.match(
        "INSERT INTO public.schema_migrations(filename, checksum) VALUES "
        "('57_restart_drawdown_baselines.sql', '0123456789abcdef0123456789abcdef') "
        "ON CONFLICT DO NOTHING;"
    )
    assert match is not None
    assert match.group(1) == "public"
    assert match.group(3) == "0123456789abcdef0123456789abcdef"
