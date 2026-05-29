"""A3.T5-β.1 regression gates — claim partition + reaper atomicity.

These tests lock in the contract introduced by
``PR_STACK_REVIEW_2026_05_28.md`` findings #1, #2, #5, #9, #10. They are
source-grep / regex assertions over the canonical files; no PG container
required so they run anywhere.

Each finding has one or more "if this regex stops matching, the β.1
invariant has been silently broken" tests. The matching NS counterparts
(findings #2, #4) ship in
``Nautilus_Strategies/tests/test_a3_t5_beta1_bridge_claim.py``.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_CLIENT = REPO_ROOT / "nui" / "sdk" / "client.py"
MANAGER_COMMANDS = REPO_ROOT / "nui" / "manager" / "commands.py"
INIT_36 = REPO_ROOT / "postgres" / "init" / "36_nui_commands_status_check.sql"
ROLLBACK_36 = (
    REPO_ROOT / "postgres" / "rollback" / "36_nui_commands_status_check.rollback.sql"
)


# ─────────────────────────────────────────────────────────────────────────────
# Finding #1 + #2 — SDK claim partition + status='pending' guard
# ─────────────────────────────────────────────────────────────────────────────


def _sdk_check_commands_block() -> str:
    """Return the SQL+Python block inside ``check_commands`` that does the
    SELECT-then-UPDATE claim. Bounded narrow so a future refactor doesn't
    silently pass the assertions by moving the SQL outside the window."""
    text = SDK_CLIENT.read_text()
    # Anchor on the SELECT — the only ``SELECT id, command, payload FROM
    # nui_commands`` in this file is the SDK claim site.
    sel_idx = text.find("SELECT id, command, payload FROM nui_commands")
    assert sel_idx >= 0, "SDK claim SELECT not found — file refactored?"
    # 80 lines of context after the SELECT is enough to cover the per-row
    # UPDATE + claimed_rows construction.
    end_idx = text.find("conn.commit()", sel_idx)
    assert end_idx > sel_idx, "could not bound the SDK claim block"
    return text[sel_idx : end_idx + len("conn.commit()")]


def test_sdk_select_excludes_kill_switch():
    """β.1 finding #1+#2: SDK SELECT must exclude bridge-owned 'kill_switch'.

    Bridge has self.cache access; SDK does not. If the SDK claims kill_switch,
    it dispatches to a non-existent handler and writes status='failed' even
    though the bridge already cancelled orders → operator UI lies.
    """
    block = _sdk_check_commands_block()
    # The NOT IN tuple must contain both 'recon_adopt' (pre-existing) and
    # 'kill_switch' (β.1 finding #2).
    not_in_match = re.search(
        r"command\s+NOT\s+IN\s*\(([^)]+)\)", block, re.IGNORECASE
    )
    assert not_in_match, "SDK SELECT no longer has a NOT IN exclusion list"
    excluded = {v.strip().strip("'\"") for v in not_in_match.group(1).split(",")}
    assert "recon_adopt" in excluded, (
        f"SDK SELECT must exclude 'recon_adopt' — got {excluded}"
    )
    assert "kill_switch" in excluded, (
        f"β.1 finding #2 broken — SDK SELECT must exclude 'kill_switch'; got {excluded}"
    )


def test_sdk_select_does_not_exclude_force_exit():
    """β.1 finding #2 (other half): SDK is the sole claimer of force_exit.

    The bridge claim filter drops force_exit on the NS side (matching commit
    in feat/a3-t5-beta1-bridge-cleanup). If the SDK also excludes it, NO
    poller claims force_exit and rows pile up PENDING forever.
    """
    block = _sdk_check_commands_block()
    not_in_match = re.search(
        r"command\s+NOT\s+IN\s*\(([^)]+)\)", block, re.IGNORECASE
    )
    excluded = {v.strip().strip("'\"") for v in not_in_match.group(1).split(",")}
    assert "force_exit" not in excluded, (
        f"β.1 finding #2 broken — SDK must NOT exclude 'force_exit' "
        f"(bridge already does); got excluded={excluded}"
    )


def test_sdk_per_row_update_has_status_pending_guard():
    """β.1 finding #1: the per-row UPDATE must filter WHERE status='pending'
    so a concurrent claim (reaper, etc.) returns rowcount=0 and the SDK
    skips that row instead of clobbering its lease.
    """
    block = _sdk_check_commands_block()
    # Look for the UPDATE → WHERE id=? AND status='pending' shape.
    update_match = re.search(
        r"UPDATE\s+nui_commands.*?WHERE\s+id=\?\s+AND\s+status=['\"]pending['\"]",
        block,
        re.IGNORECASE | re.DOTALL,
    )
    assert update_match, (
        "β.1 finding #1 broken — SDK per-row UPDATE must include "
        "`AND status='pending'` guard"
    )


def test_sdk_claim_returns_only_claimed_rows():
    """β.1 finding #1: only rows where rowcount==1 are returned. A row whose
    UPDATE failed (status no longer pending) must NOT be exposed to the
    caller as 'claimed by me'.
    """
    block = _sdk_check_commands_block()
    # rowcount check pattern: `(cur.rowcount or 0) == 1`
    assert re.search(r"\.rowcount\b.*==\s*1", block), (
        "β.1 finding #1 broken — SDK must gate on rowcount==1 before "
        "appending to claimed_rows"
    )
    # And the final `rows = claimed_rows` rebinding before commit.
    assert "rows = claimed_rows" in block, (
        "β.1 finding #1 broken — SDK must rebind `rows` to `claimed_rows` "
        "so the return list excludes unclaimed rows"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Finding #9 — init 36 pre-flight scan
# ─────────────────────────────────────────────────────────────────────────────


def test_init_36_has_preflight_scan():
    """β.1 finding #9: init 36 must scan for out-of-vocab status before
    running ALTER TABLE ... ADD CONSTRAINT. Without this, a single legacy
    row (e.g. status='expired') aborts the migration at COMMIT with a
    misleading PostgreSQL CHECK error.
    """
    text = INIT_36.read_text()
    # The pre-flight RAISE EXCEPTION sentinel.
    assert "RAISE EXCEPTION" in text, (
        "β.1 finding #9 broken — init 36 must RAISE on out-of-vocab rows"
    )
    # Must scan for both NOT IN (vocab) and NULL.
    assert re.search(
        r"status\s+NOT\s+IN\s*\(\s*'pending'\s*,\s*'processing'\s*,\s*'done'\s*,\s*'failed'\s*\)",
        text,
        re.IGNORECASE,
    ), "β.1 finding #9 broken — pre-flight vocab list drifted"
    assert "status IS NULL" in text, (
        "β.1 finding #9 broken — pre-flight must also reject NULL status"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Finding #5 — rollback ledger asymmetry
# ─────────────────────────────────────────────────────────────────────────────


def test_rollback_36_does_not_delete_from_schema_migrations():
    """β.1 finding #5: rollback must not try to DELETE from a ledger row that
    the forward migration never INSERTed. The ledger lives only on PR #5;
    this branch's forward migration is silent about it.
    """
    text = ROLLBACK_36.read_text()
    # Strip SQL comments before grepping — a comment explaining the absence
    # is fine; only an actual DELETE statement is a regression.
    code = re.sub(r"--[^\n]*", "", text)
    assert "DELETE FROM schema_migrations" not in code, (
        "β.1 finding #5 broken — rollback 36 must not DELETE from "
        "schema_migrations (forward never INSERTs there on this branch)"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Finding #10 — reaper reset via UPDATE…RETURNING
# ─────────────────────────────────────────────────────────────────────────────


def test_reaper_reset_uses_update_returning():
    """β.1 finding #10: the reaper reset path must derive reset_ids +
    reset_strategy_ids from UPDATE…RETURNING, not a pre-SELECT snapshot.
    Otherwise the NOTIFY list can include strategies whose rows did not
    actually flip (e.g. a delayed completion landed between SELECT and
    UPDATE).
    """
    text = MANAGER_COMMANDS.read_text()
    # Bound to the reaper function body.
    reaper_start = text.find("def _run_command_reaper(")
    assert reaper_start >= 0, "reaper function vanished — refactor broke this gate"
    # Stop at the next top-level def (rough but adequate).
    next_def = text.find("\ndef ", reaper_start + 1)
    block = text[reaper_start : next_def if next_def > 0 else len(text)]

    # The reset must be an UPDATE…RETURNING, not separate SELECT + UPDATE.
    update_returning = re.search(
        r"UPDATE\s+nui_commands.*?status='pending'.*?RETURNING\s+id,\s*strategy_id",
        block,
        re.IGNORECASE | re.DOTALL,
    )
    assert update_returning, (
        "β.1 finding #10 broken — reaper reset must use UPDATE…RETURNING "
        "to drive NOTIFY + audit-log from actually-flipped rows"
    )

    # Negative: the old pre-SELECT pattern must not coexist.
    # (A bare SELECT id, strategy_id FROM nui_commands WHERE status='processing'
    # AND retry_count < ? would indicate the SELECT-then-UPDATE pattern is back.)
    pre_select_pattern = re.search(
        r"SELECT\s+id,\s*strategy_id\s+FROM\s+nui_commands\s+WHERE\s+status='processing'",
        block,
        re.IGNORECASE,
    )
    assert pre_select_pattern is None, (
        "β.1 finding #10 regressed — pre-SELECT snapshot is back; the reset "
        "should derive reset_strategy_ids from UPDATE…RETURNING only"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Finding #11 — list_commands state→UI vocabulary mapping
# ─────────────────────────────────────────────────────────────────────────────


def test_list_commands_state_mapping_uses_explicit_dict():
    """β.1 finding #11: list_commands must map nui_commands status to the
    UI's expected ``state`` value via an explicit dict, not raw
    ``status.upper()``. The UI consumer (ui_assets.py) checks
    ``c.state === 'COMPLETED'`` for the green chip; raw upper produces
    'DONE' which never matches.
    """
    manager_text = MANAGER_COMMANDS.parent.parent.joinpath(
        "manager", "manager.py"
    ).read_text()
    # Anchor on the list_commands result-builder block.
    lc_idx = manager_text.find("def list_commands")
    assert lc_idx >= 0, "list_commands function not found"
    next_def = manager_text.find("\n@app.", lc_idx + 1)
    block = manager_text[lc_idx : next_def if next_def > 0 else lc_idx + 4000]

    # The explicit translation dict must exist.
    assert "_STATUS_TO_UI_STATE" in block, (
        "β.1 finding #11 broken — list_commands must use an explicit "
        "_STATUS_TO_UI_STATE dict rather than `status.upper()`"
    )
    # Specifically: 'done' → 'COMPLETED' (the canary for the UI fix).
    assert re.search(r'"done"\s*:\s*"COMPLETED"', block), (
        "β.1 finding #11 broken — _STATUS_TO_UI_STATE must map "
        "'done' -> 'COMPLETED' so the UI green chip renders"
    )
    # And the raw .upper() pattern (the pre-β.1 form) must NOT coexist
    # in the per-row result assembly.
    assert not re.search(
        r'"state"\s*:\s*\(r\["status"\]\s*or\s*""\)\.upper\(\)', block
    ), (
        "β.1 finding #11 regressed — pre-fix `(r['status'] or '').upper()` "
        "pattern is back; switch to the _STATUS_TO_UI_STATE dict lookup"
    )


def test_ui_consumer_checks_completed():
    """β.1 finding #11 (positive UI side): the UI consumer at
    ui_assets.py:3863 still checks `c.state === 'COMPLETED'`. If the UI
    ever stops checking this, the translator's special mapping is dead
    code and should be revisited."""
    ui_text = (REPO_ROOT / "nui" / "manager" / "ui_assets.py").read_text()
    assert (
        'c.state==="COMPLETED"' in ui_text
        or 'c.state === "COMPLETED"' in ui_text
    ), (
        "UI no longer checks `c.state === 'COMPLETED'` — either the UI was "
        "updated to read raw vocabulary (in which case revert finding #11) "
        "or the consumer site moved (update this test to match)"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Cross-cutting — partition completeness
# ─────────────────────────────────────────────────────────────────────────────


def test_partition_invariant_documented_in_review():
    """The PR_STACK_REVIEW_2026_05_28.md document is the source of truth for
    the verb partition. Confirm it's present and mentions both repos'
    β.1 fixes so a future reader can find the rationale.
    """
    review = REPO_ROOT / "docs" / "PR_STACK_REVIEW_2026_05_28.md"
    assert review.exists(), (
        "PR_STACK_REVIEW_2026_05_28.md missing — the test names cite "
        "finding numbers that resolve via that file"
    )
    text = review.read_text()
    assert "Finding #1" in text and "Finding #2" in text, (
        "PR_STACK_REVIEW is present but findings #1/#2 framing is gone"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
