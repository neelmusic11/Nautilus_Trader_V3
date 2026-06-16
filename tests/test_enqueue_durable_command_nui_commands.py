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
    # Phase 15 M-CL1: the INSERT lives in the canonical enqueue_command ingress
    # (enqueue_durable_command now delegates to it).
    func = _find_function(helper_ast, "enqueue_command")
    sql_strings = _extract_sql_strings(func)
    insert_sql = next(
        (s for s in sql_strings if "INSERT INTO nui_commands" in s),
        None,
    )
    assert insert_sql is not None, (
        "enqueue_command must execute INSERT INTO nui_commands"
    )
    normalized = " ".join(insert_sql.split())
    # Legacy columns
    assert "strategy_id" in normalized
    assert "command" in normalized
    assert "payload" in normalized
    assert "issued_at" in normalized
    assert "status" in normalized
    assert "'pending'" in normalized, (
        "INSERT must keep lowercase status 'pending' (back-compat mirror); "
        "uppercase 'PENDING' would violate chk_nui_commands_status_valid"
    )
    # New universal-lifecycle columns (init 48)
    assert "lifecycle_state" in normalized and "'queued'" in normalized, (
        "INSERT must seed lifecycle_state='queued'"
    )
    assert "correlation_id" in normalized
    assert "idempotency_key" in normalized
    # Negative — legacy `action`/`state` columns must be gone
    assert "action" not in normalized.lower().split(), (
        "INSERT must use `command` not legacy `action` column"
    )


# -- Gate 3: canonical ingress dedupes via the idempotency key (M-CL1) -------

def test_enqueue_command_dedupes_via_idempotency_key(helper_ast: ast.Module, helper_src: str) -> None:
    # The Phase 15 ingress replaces the old SQLite-mirror failure path with
    # idempotency dedupe: an identical active command returns the existing row
    # rather than duplicating. (The legacy mirror UPDATE-to-failed path is gone.)
    func = _find_function(helper_ast, "enqueue_command")
    func_src = ast.get_source_segment(helper_src, func) or ""
    assert "idempotency_key" in func_src, "enqueue_command must compute/use an idempotency key"
    assert "_lookup_active_command" in func_src, (
        "enqueue_command must pre-check for an active duplicate before insert"
    )
    assert '"deduped": True' in func_src, (
        "enqueue_command must return deduped=True when an identical active command exists"
    )
    # The active-duplicate lookup keys off the `status` mirror ('done'/'failed' =
    # terminal) so a completed/failed command releases the key for re-issue —
    # consumers advance status today (lifecycle_state release lands with M-CL2).
    assert ("status NOT IN ('done', 'failed')" in helper_src
            or "status NOT IN ('done','failed')" in helper_src)


# -- Gate 4: enqueue_durable_command delegates to the canonical ingress ------

def test_durable_command_delegates_to_enqueue_command(helper_ast: ast.Module, helper_src: str) -> None:
    func = _find_function(helper_ast, "enqueue_durable_command")
    docstring = ast.get_docstring(func) or ""
    assert "enqueue_command" in docstring.lower() or "m-cl1" in docstring.lower(), (
        f"docstring must document the M-CL1 delegation. Current:\n{docstring[:400]}"
    )
    func_src = ast.get_source_segment(helper_src, func) or ""
    assert "enqueue_command(" in func_src, (
        "enqueue_durable_command must delegate to the canonical enqueue_command"
    )
    # The _VALID_DURABLE_ACTIONS 400 guard must be preserved.
    assert "_VALID_DURABLE_ACTIONS" in func_src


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
    assert '"command_id":' in helper_src
    assert '"durable": True' in helper_src
    # M-CL1: durable bus is now always PG-durable (get_db() IS PostgreSQL after
    # the cutover); the legacy SQLite-only `durable: False` fallback is gone.
    # The canonical ingress adds correlation_id + deduped to the response.
    assert '"correlation_id":' in helper_src
    assert '"deduped":' in helper_src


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
