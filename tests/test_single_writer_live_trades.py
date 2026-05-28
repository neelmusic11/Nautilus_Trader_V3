"""A3.T2 / AUD-019 + AUD-024 — single-writer enforcement CI gate.

Per ``COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`` §4.4.2:

    Bridge sole writer; SDK/manager/healer queue via nui_commands (LD-11).

This test is the lint-enforced allowlist (LD-6) that flags any NT-V3 Python
module writing to ``live_trades`` outside the canonical NS-side bridge
(``strategies/shared/nui_bridge_actor.py``, which is not in this repo).

Test logic
----------

Find every line in NT-V3 .py files matching ``(INSERT|UPDATE|DELETE)
... live_trades``.  Each hit must either:

  1. Be on a line that also contains the allowlist marker
     ``# OK: writer:<short-reason>``, OR
  2. Have an immediately-preceding comment line within 5 lines above
     containing the same marker, OR
  3. Be inside a test file (these test fixtures don't count as real
     writers; we never call them from production code paths).

Allowlist marker grammar:

    # OK: writer:<reason-slug>      [optional free text]

The ``<reason-slug>`` is for human review.  Suggested vocabulary:

  * ``operator-orphan-cleanup``     — admin orphan mark-closed / purge
  * ``operator-venue-verified-close`` — trades/reconcile_closed
  * ``sdk-strategy-bridge``         — pg_trade_writer (pending migration)
  * ``sdk-healer``                  — pg_healer (pending migration)
  * ``bridge-canonical``            — only valid inside NS bridge
  * ``test-fixture``                — explicit test-fixture writer

What this test does NOT do
--------------------------

  * Does not scan the NS-canonical bridge at
    ``Nautilus_Strategies/strategies/shared/nui_bridge_actor.py``
    (~24 writes there; that's the legitimate sole-writer in production
    and lives in a separate repo not always available at CI time).
  * Does not scan the orphan ``strategy_actor/`` tree on branches that
    haven't yet picked up PR #5's A2.T1 deletion — the directory is
    explicitly excluded below.
  * Does not enforce zero unallowlisted writers — instead, this test
    locks in the *current* set and flags any NEW unallowlisted writer.

When this test fails
--------------------

If a new commit adds an untagged ``INSERT/UPDATE/DELETE live_trades`` write
outside the bridge, this test fails with a list of offending file:line refs.
The committer must either:

  * Migrate the write to a ``nui_commands`` producer (A3.T2 target state), OR
  * Add the ``# OK: writer:<reason>`` marker with a justification.

Migration roadmap
-----------------

A3.T2 will progressively shrink the allowlist:

  * **A3.T2.0** (this commit): allowlist all current non-bridge NT-V3
    writers with explicit reasons so the gate passes today.
  * **A3.T2.1** (5 d-d in a separate PR with 24h soak): migrate
    `nui/sdk/pg_trade_writer.py` to a `nui_commands` producer; remove
    the ``sdk-strategy-bridge`` allowlist.
  * **A3.T2.2** (bundled): migrate `nui/sdk/pg_healer.py`; remove
    ``sdk-healer`` allowlist.
  * **A3.T2.3** (operator-controlled): convert admin orphan handlers +
    trades/reconcile_closed to producer pattern; remove
    ``operator-*`` allowlists.

LD-29 cancel rule applies to A3.T2.1+ only (not this scaffold commit):
if 24h soak shows fill-latency p95 regression >1σ, defer remaining
migrations to Phase B; the scaffold + grep gate stay shipped.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

# Files / directories to skip entirely.
_EXCLUDE_PATHS = (
    ".git",
    "tests",                # test fixtures don't count
    "__pycache__",
    ".pytest_cache",
    "alembic/versions",     # migration scripts may legitimately touch live_trades
    "strategy_actor",       # orphan tree; removed by PR #5 (A2.T1).  Branches
                            # not yet stacked on PR #5 still have it.
    "postgres/init",        # SQL files, not Python — would never be greppable
                            # but kept here as a defensive exclude.
    # Vendored NT-core sources etc.
    "Nautilus_Trader_V2",
    "Nautilus_Trader_V3",   # No subrepo here, but defensive.
    "nautilus_core",
)

# What counts as a write.
_WRITE_PATTERN = re.compile(
    r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+live_trades\b",
    re.IGNORECASE,
)

# The allowlist marker (per-site).  Must appear in a Python comment (#).
_ALLOW_MARKER = re.compile(r"#\s*OK:\s*writer:[a-z0-9_\-]+", re.IGNORECASE)

# Module-level allowlist: a marker anywhere in the first 60 lines of the file
# allowlists EVERY live_trades writer in that module under one shared reason.
# Used for files like nui/sdk/pg_trade_writer.py where the entire module is a
# legitimate writer that will migrate as a unit in a later A3.T2 sub-task.
# Marker can appear inside the module docstring (no `#` prefix required).
_MODULE_ALLOW_MARKER = re.compile(
    r"A3\.T2(\.0a)?:\s*writer-allowlist:[a-z0-9_\-]+",
    re.IGNORECASE,
)
_MODULE_MARKER_LOOKAHEAD = 60

# How many lines above a per-site hit to check for the per-site marker.
# Generous enough for a 5-line comment block + a blank line + the
# `cur.execute(` opener before the SQL string.
_LOOKBACK_LINES = 8


def _python_files() -> list[Path]:
    """Enumerate all *.py files in NT-V3 excluding the skip-list."""
    out: list[Path] = []
    for p in REPO_ROOT.rglob("*.py"):
        rel = p.relative_to(REPO_ROOT)
        # Cheap exclude: any parent dir name matches?
        parts = rel.parts
        if any(part in _EXCLUDE_PATHS for part in parts):
            continue
        # Also catch path prefixes (e.g. "alembic/versions")
        rel_str = str(rel).replace("\\", "/")
        if any(rel_str.startswith(ex + "/") for ex in _EXCLUDE_PATHS):
            continue
        out.append(p)
    return out


def _is_allowlisted(lines: list[str], hit_idx: int) -> bool:
    """True if the hit line OR a line within LOOKBACK_LINES above carries
    the allowlist marker."""
    # Check the hit line itself first (inline tag).
    if _ALLOW_MARKER.search(lines[hit_idx]):
        return True
    # Check the preceding lines.
    start = max(0, hit_idx - _LOOKBACK_LINES)
    for i in range(start, hit_idx):
        if _ALLOW_MARKER.search(lines[i]):
            return True
    return False


def _module_allowlisted(lines: list[str]) -> bool:
    """True if a module-level allowlist marker appears in the file's first
    _MODULE_MARKER_LOOKAHEAD lines.  Used to allowlist every writer in a
    module under a shared reason (e.g. sdk-strategy-bridge)."""
    for line in lines[:_MODULE_MARKER_LOOKAHEAD]:
        if _MODULE_ALLOW_MARKER.search(line):
            return True
    return False


def test_single_writer_live_trades_grep_gate():
    """The CI gate: every NT-V3 live_trades writer must be allowlisted."""
    offenders: list[str] = []
    for path in _python_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not _WRITE_PATTERN.search(text):
            continue
        lines = text.splitlines()
        # Module-level allowlist short-circuits the per-site check.
        if _module_allowlisted(lines):
            continue
        for idx, line in enumerate(lines):
            if not _WRITE_PATTERN.search(line):
                continue
            if not _is_allowlisted(lines, idx):
                offenders.append(
                    f"{path.relative_to(REPO_ROOT)}:{idx + 1}: {line.strip()}"
                )

    if offenders:
        msg = (
            f"\n\nA3.T2 single-writer gate found {len(offenders)} untagged "
            f"live_trades writer(s):\n  "
            + "\n  ".join(offenders)
            + (
                "\n\nEach must be migrated to a nui_commands producer OR "
                "tagged with `# OK: writer:<reason>` on the same line or "
                f"within {_LOOKBACK_LINES} lines above.  See test docstring "
                "for the allowlist marker grammar + migration roadmap."
            )
        )
        pytest.fail(msg)


def test_single_writer_gate_finds_expected_writers():
    """Sanity-check: the test machinery actually finds the 4 known NT-V3
    writers on the current branch (admin orphans GET-2 + trades reconcile +
    sdk pg_trade_writer + sdk pg_healer).  Catches accidental changes to
    _EXCLUDE_PATHS that would silently allow all writes."""
    found_files: set[str] = set()
    for path in _python_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if _WRITE_PATTERN.search(text):
            found_files.add(str(path.relative_to(REPO_ROOT)))

    # Order-independent assertion: we expect these specific files.
    # If a future commit removes one (e.g. A3.T2.1 migrates pg_trade_writer)
    # update this set.
    expected_subset = {
        "nui/manager/routers/admin.py",
        "nui/manager/routers/trades.py",
        "nui/sdk/pg_trade_writer.py",
        "nui/sdk/pg_healer.py",
    }
    missing = expected_subset - found_files
    assert not missing, (
        f"Expected to find live_trades writes in {sorted(expected_subset)} "
        f"but missed {sorted(missing)} — _EXCLUDE_PATHS may be over-broad "
        f"or these writers may have been migrated to nui_commands producers "
        f"(in which case, update expected_subset)."
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
