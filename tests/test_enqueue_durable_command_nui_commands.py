"""Finding #17 closure regression — `enqueue_durable_command` writes to `nui_commands`.

Gates that `nui/manager/commands.py::enqueue_durable_command` retargeted at
the post-A3.T5 canonical `nui_commands` table. Without this, the helper
would crash post-A3.T5-δ-merge when the legacy `commands` table is
DROPped.

Per `PR_STACK_REVIEW_2026_05_28.md` finding #17 + audit memo §1.1 +
`A8_SPEC_REINTERPRETATION_2026_05_30.md`.

Verifies:

1. Zero `INSERT INTO commands`, `UPDATE commands`, `FROM commands` writes
   remain in `nui/manager/commands.py` outside doc/comment context.
2. The helper writes to `nui_commands` with the expected post-β.1
   column set (strategy_id, command, payload, issued_at, status) and
   uses the lowercase status vocabulary ('pending'/'failed') enforced by
   the init-36 CHECK constraint.
3. The UPDATE-on-mirror-failure path writes to `nui_commands` (not
   `commands`) and uses post-A3.T5 column names (completed_at,
   error_detail) not legacy ones (processed_ts, result_msg).
4. The docstring documents the migration history so a future reader
   can find the finding-#17 closure record.

Negative-path verifiable by re-introducing any of: `INSERT INTO commands`,
`UPDATE commands SET state=`, `processed_ts`, `result_msg`, `'PENDING'`
(uppercase).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
HELPER = REPO / "nui" / "manager" / "commands.py"


@pytest.fixture(scope="module")
def helper_src() -> str:
    return HELPER.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def helper_ast(helper_src: str) -> ast.Module:
    return ast.parse(helper_src)


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function {name!r} not found")


def _extract_sql_strings(func: ast.FunctionDef) -> list[str]:
    """Return every str literal in the function body that looks like SQL."""
    sql_strings = []
    for node in ast.walk(func):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(kw in node.value.upper() for kw in ("INSERT INTO", "UPDATE ", "DELETE FROM", "SELECT ")):
                sql_strings.append(node.value)
    return sql_strings


# -- Gate 1: zero legacy `commands` table writes anywhere in the helper ------

def test_zero_legacy_commands_table_writes(helper_src: str) -> None:
    """The legacy Sprint-0 `commands` table is DROPped by A3.T5-δ. Any
    helper write to it would crash post-merge."""
    forbidden_patterns = [
        r"INSERT INTO commands\b",
        r"UPDATE commands\b",
        r"FROM commands\b",
        r"DELETE FROM commands\b",
    ]
    offenders = []
    for line_no, line in enumerate(helper_src.splitlines(), start=1):
        # Allow occurrences inside comments + docstrings.
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
            continue
        for pat in forbidden_patterns:
            if re.search(pat, line):
                offenders.append(f"line {line_no}: {line.rstrip()}")
    assert not offenders, (
        "Helper still writes to legacy `commands` table (DROPped by A3.T5-δ):\n  "
        + "\n  ".join(offenders)
    )


# -- Gate 2: INSERT target + column set + status vocab ----------------------

def test_insert_targets_nui_commands_with_expected_columns(helper_ast: ast.Module) -> None:
    func = _find_function(helper_ast, "enqueue_durable_command")
    sql_strings = _extract_sql_strings(func)
    insert_sql = next(
        (s for s in sql_strings if "INSERT INTO nui_commands" in s),
        None,
    )
    assert insert_sql is not None, (
        "enqueue_durable_command must execute INSERT INTO nui_commands"
    )
    normalized = " ".join(insert_sql.split())
    # Column list and value vocabulary
    assert "strategy_id" in normalized
    assert "command" in normalized
    assert "payload" in normalized
    assert "issued_at" in normalized
    assert "status" in normalized
    assert "'pending'" in normalized, (
        "INSERT must use post-init-36 lowercase status 'pending'; uppercase "
        "'PENDING' would violate the CHECK constraint"
    )
    # Negative — the legacy `action` and `state` columns must be gone
    assert "action" not in normalized.lower().split(), (
        "INSERT must use `command` not legacy `action` column"
    )


# -- Gate 3: failure-path UPDATE targets nui_commands ----------------------

def test_failure_path_updates_nui_commands_with_post_a3t5_columns(helper_ast: ast.Module) -> None:
    func = _find_function(helper_ast, "enqueue_durable_command")
    sql_strings = _extract_sql_strings(func)
    update_sql = next(
        (s for s in sql_strings if "UPDATE nui_commands" in s),
        None,
    )
    assert update_sql is not None, (
        "enqueue_durable_command failure path must execute UPDATE nui_commands"
    )
    normalized = " ".join(update_sql.split())
    # Post-A3.T5 vocabulary
    assert "status='failed'" in normalized, (
        "UPDATE must use lowercase status='failed' per init-36 CHECK"
    )
    assert "completed_at" in normalized, (
        "UPDATE must use `completed_at` (nui_commands) not legacy `processed_ts` (commands)"
    )
    assert "error_detail" in normalized, (
        "UPDATE must use `error_detail` (nui_commands) not legacy `result_msg` (commands)"
    )
    # Negative — legacy columns must be gone
    assert "processed_ts" not in normalized
    assert "result_msg" not in normalized


# -- Gate 4: docstring documents finding-#17 migration ----------------------

def test_docstring_documents_finding_17_migration(helper_ast: ast.Module) -> None:
    func = _find_function(helper_ast, "enqueue_durable_command")
    docstring = ast.get_docstring(func) or ""
    assert "finding #17" in docstring.lower() or "finding 17" in docstring.lower() or "pr_stack_review" in docstring.lower(), (
        f"docstring must document the finding-#17 migration history. Current:\n{docstring[:500]}"
    )
    assert "nui_commands" in docstring, (
        "docstring must explicitly name the new target table"
    )


# -- Gate 5: caller return-shape stability ----------------------------------

def test_return_shape_preserves_public_api_vocabulary(helper_src: str) -> None:
    """Callers consume `state`, `command_id`, `durable`, `runtime_mirror`
    keys. The PG-canonical lowercase 'pending' must NOT leak into the
    response — the helper returns 'PENDING' uppercase for the public
    API regardless of how the row is stored."""
    # The return literals to look for
    assert '"state": "PENDING"' in helper_src, (
        "helper must return state='PENDING' (uppercase) for public API "
        "even though PG stores 'pending' (lowercase)"
    )
    assert '"command_id": cmd_id' in helper_src
    assert '"durable": True' in helper_src
    assert '"durable": False' in helper_src


# -- Gate 6: json.dumps on payload --------------------------------------

def test_payload_serialized_as_json_text(helper_src: str) -> None:
    """nui_commands.payload is TEXT, not JSONB — payload dict must be
    json-serialized before insertion. The legacy commands.payload was
    JSONB so psycopg2.extras.Json was the right adapter; nui_commands
    needs json.dumps."""
    assert "payload_json = json.dumps(payload)" in helper_src, (
        "payload must be json.dumps()'d to TEXT before insert into "
        "nui_commands.payload (TEXT column)"
    )
    # The legacy psycopg2.extras.Json adapter pattern must NOT appear
    # for the INSERT (JSONB was the old shape).
    assert "psycopg2.extras.Json(payload)" not in helper_src, (
        "psycopg2.extras.Json was for the JSONB legacy column; nui_commands "
        "uses TEXT so json.dumps is the right serialization"
    )
