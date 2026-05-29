"""A3.T5-δ regression gates — legacy ``commands`` table fully retired.

These tests lock in the contract that init 37 drops the legacy PostgreSQL
``commands`` table and that no production code path resurrects it. They
are source-grep / regex assertions over the canonical files; no PG
container required so they run anywhere.

Coverage:
  * Forward migration file present + structured correctly.
  * Rollback file present + recreates the pre-α 9-column shape.
  * Forward migration has a runtime row-count guard (refuses to drop a
    non-empty table) and a DROP TABLE IF EXISTS clause.
  * Production code under nui/, ops/, scripts/ does not write or read
    the legacy table (SQLite ``commands`` table in nui/db/init_db.sql
    is a different table on a different DB and is out of scope).
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INIT_37 = REPO_ROOT / "postgres" / "init" / "37_drop_commands_table.sql"
ROLLBACK_37 = REPO_ROOT / "postgres" / "rollback" / "37_drop_commands_table.rollback.sql"


def _read(p: Path) -> str:
    return p.read_text()


# ─────────────────────────────────────────────────────────────────────────────
# Files exist
# ─────────────────────────────────────────────────────────────────────────────

def test_init_37_exists():
    """Forward migration must exist."""
    assert INIT_37.is_file(), (
        f"A3.T5-δ forward migration missing at {INIT_37}. "
        "δ ships postgres/init/37_drop_commands_table.sql to retire the "
        "legacy `commands` table."
    )


def test_rollback_37_exists():
    """Rollback must exist (also enforced by the broader rollback CI gate)."""
    assert ROLLBACK_37.is_file(), (
        f"A3.T5-δ rollback missing at {ROLLBACK_37}. "
        "Every init must have a matching rollback; the rollback restores "
        "the pre-α 9-column shape of the `commands` table."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Forward migration shape
# ─────────────────────────────────────────────────────────────────────────────

def test_init_37_has_rowcount_guard():
    """Forward migration must refuse to drop a non-empty table — fail loudly
    with the row count rather than silently destroying rows."""
    text = _read(INIT_37)
    # The guard pattern: a DO block + COUNT(*) FROM commands + RAISE EXCEPTION
    # if non-zero. Lock in the shape but not the exact wording.
    assert re.search(r"DO\s+\$\$", text), (
        "init 37 must wrap its row-count guard in a DO block."
    )
    assert re.search(r"COUNT\(\*\)\s+FROM\s+commands\b", text, re.IGNORECASE), (
        "init 37 must run `SELECT COUNT(*) FROM commands` as part of the "
        "pre-drop guard."
    )
    assert re.search(r"RAISE\s+EXCEPTION", text, re.IGNORECASE), (
        "init 37 must `RAISE EXCEPTION` when row count is non-zero so the "
        "operator sees a clear error before any destructive action."
    )


def test_init_37_drops_table():
    """The actual drop. Must be `DROP TABLE IF EXISTS commands` (the IF
    EXISTS form makes the migration idempotent)."""
    text = _read(INIT_37)
    assert re.search(
        r"DROP\s+TABLE\s+IF\s+EXISTS\s+commands\b", text, re.IGNORECASE
    ), (
        "init 37 must `DROP TABLE IF EXISTS commands` so re-applying after "
        "the table is gone is a no-op."
    )


def test_init_37_wrapped_in_transaction():
    """Forward migration must wrap the whole thing in BEGIN ... COMMIT so a
    mid-migration failure doesn't leave the schema half-changed."""
    text = _read(INIT_37)
    assert re.search(r"^\s*BEGIN\s*;", text, re.MULTILINE), (
        "init 37 must open with BEGIN;"
    )
    assert re.search(r"^\s*COMMIT\s*;", text, re.MULTILINE), (
        "init 37 must close with COMMIT;"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Rollback shape — restores the pre-α 9-column commands table
# ─────────────────────────────────────────────────────────────────────────────

def test_rollback_37_recreates_table():
    """Rollback must recreate the table with the canonical 9-column shape
    (the pre-α schema from postgres/init/11_trading_ops_schema.sql)."""
    text = _read(ROLLBACK_37)
    assert re.search(
        r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+commands\b", text, re.IGNORECASE
    ), "rollback 37 must `CREATE TABLE IF NOT EXISTS commands`."
    # The 9 canonical columns. Each must appear in the rollback DDL.
    expected_columns = [
        "id",
        "strategy_id",
        "action",
        "payload",
        "state",
        "lease_expires_ts",
        "created_ts",
        "processed_ts",
        "result_msg",
    ]
    for col in expected_columns:
        assert re.search(rf"\b{re.escape(col)}\b", text), (
            f"rollback 37 must declare column `{col}` — part of the "
            "pre-α 9-column shape per postgres/init/11_trading_ops_schema.sql."
        )


def test_rollback_37_recreates_partial_index():
    """The pre-α schema also carried the `idx_commands_pending` partial
    index — rollback must restore it so a δ-rollback puts the table back
    at the exact pre-α shape."""
    text = _read(ROLLBACK_37)
    assert re.search(
        r"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+idx_commands_pending\b",
        text,
        re.IGNORECASE,
    ), "rollback 37 must `CREATE INDEX IF NOT EXISTS idx_commands_pending`."
    assert re.search(
        r"WHERE\s+state\s*=\s*'PENDING'", text, re.IGNORECASE
    ), (
        "rollback 37's idx_commands_pending must be a partial index "
        "`WHERE state = 'PENDING'` — matches the pre-α DDL in init 11."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Production code does not reference the legacy table
# ─────────────────────────────────────────────────────────────────────────────

# Lines we expect to legitimately mention the word "commands" without
# actually reading or writing the legacy PG table (file paths, docstring
# context, comments referring to A3.T5 history, etc.).
_LEGITIMATE_PATTERNS = (
    re.compile(r"nui_commands"),                    # the canonical table
    re.compile(r"manager/commands\.py"),            # module file path
    re.compile(r"manager\.commands"),               # module import path
    re.compile(r"commands_writer"),                 # separate module
    re.compile(r"command_id\b"),                    # field name
    re.compile(r"\bcommand_result\b"),              # variable name
    re.compile(r"\bcommand_reaper\b"),              # function name
    re.compile(r"\b_queue_command\b"),              # function name
    re.compile(r"\bsubmit_command\b"),              # function name
    re.compile(r"\blist_commands\b"),               # function name
    re.compile(r"\benqueue_durable_command\b"),     # helper
    re.compile(r"^\s*from\s+commands\s+import\b"),  # Python import from nui.manager.commands module
    re.compile(r"^\s*from\s+\.?commands\s+import\b"),  # relative-form Python import
    re.compile(r"#.*commands"),                     # comments
    re.compile(r"--.*commands"),                    # SQL comments
)


def _is_legitimate_mention(line: str) -> bool:
    return any(p.search(line) for p in _LEGITIMATE_PATTERNS)


def test_no_production_code_writes_legacy_commands_table():
    """Grep production code under nui/, ops/, scripts/ for any pattern that
    would write to or read from the legacy PG `commands` table. Hits in the
    SQLite init_db.sql (`nui/db/init_db.sql`) are explicitly out of scope —
    that's a different table on a different DB.
    """
    write_or_read = re.compile(
        # Word boundary on "commands" so nui_commands / commands.py / etc. don't match.
        r"\b(?:INSERT\s+INTO|UPDATE|FROM|JOIN)\s+commands\b(?!_)",
        re.IGNORECASE,
    )
    hits: list[tuple[str, int, str]] = []
    for sub in ("nui", "ops", "scripts"):
        root = REPO_ROOT / sub
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in (".py", ".sh", ".sql"):
                continue
            # SQLite init is a different DB — out of scope for δ.
            if path == REPO_ROOT / "nui" / "db" / "init_db.sql":
                continue
            try:
                text = path.read_text()
            except (OSError, UnicodeDecodeError):
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if write_or_read.search(line) and not _is_legitimate_mention(line):
                    hits.append((str(path.relative_to(REPO_ROOT)), i, line.strip()))
    assert not hits, (
        "Production code still references the legacy PG `commands` table "
        "after A3.T5-δ. Migrate the call sites to `nui_commands` (via "
        "submit_command / enqueue_durable_command / list_commands) or "
        "remove them. Offending lines:\n"
        + "\n".join(f"  {p}:{n}: {l}" for p, n, l in hits)
    )


def test_no_commands_id_seq_reference():
    """The owning sequence `commands_id_seq` is dropped with the table.
    Any code that still references it by name will break."""
    seq = re.compile(r"\bcommands_id_seq\b")
    hits: list[tuple[str, int]] = []
    for sub in ("nui", "ops", "scripts"):
        root = REPO_ROOT / sub
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in (".py", ".sh", ".sql"):
                continue
            try:
                text = path.read_text()
            except (OSError, UnicodeDecodeError):
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if seq.search(line):
                    hits.append((str(path.relative_to(REPO_ROOT)), i))
    assert not hits, (
        "Production code still references `commands_id_seq` after A3.T5-δ "
        "(the sequence is dropped with the table). Offending lines: "
        + ", ".join(f"{p}:{n}" for p, n in hits)
    )
