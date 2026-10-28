"""Static contract for Alembic 014's durable position-capacity claims.

These tests intentionally precede the migration.  They pin the additive,
forward-compatible shape without touching a database; the behavioral contract
is exercised against disposable PostgreSQL in ``test_position_capacity_claims_pg``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest

from tests.test_assert_alembic_head_messages import _revision_metadata


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic/versions/014_position_capacity_claims.py"


def _migration() -> str:
    assert MIGRATION.exists(), (
        "Alembic revision 014_position_capacity_claims has not been implemented"
    )
    return MIGRATION.read_text(encoding="utf-8")


def _compact(source: str) -> str:
    compact = re.sub(r"\s+", " ", source).lower()
    return re.sub(r"\s*([(),])\s*", r"\1", compact)


def _upgrade_node(source: str) -> ast.FunctionDef:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "upgrade":
            return node
    raise AssertionError("migration must define upgrade()")


def _added_column(source: str, column_name: str) -> str:
    """Return one concrete column declaration from upgrade(), not a comment."""
    upgrade = _upgrade_node(source)
    declarations: list[str] = []
    for node in ast.walk(upgrade):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, "attr", "") != "Column" or not node.args:
            continue
        if isinstance(node.args[0], ast.Constant) and node.args[0].value == column_name:
            segment = ast.get_source_segment(source, node)
            assert segment is not None
            declarations.append(_compact(segment))

    upgrade_source = "\n".join(
        source.splitlines()[upgrade.lineno - 1 : upgrade.end_lineno]
    )
    declarations.extend(
        _compact(declaration)
        for declaration in re.findall(
            rf"\badd\s+column(?:\s+if\s+not\s+exists)?\s+{column_name}\s+"
            rf"(.+?)(?=,\s*add\s+column|;|\n)",
            upgrade_source,
            re.IGNORECASE,
        )
    )
    assert len(declarations) == 1, (
        f"upgrade() must add {column_name!r} exactly once; got {declarations}"
    )
    return declarations[0]


def _upgrade_constraint_text(source: str) -> str:
    """Collect executable check expressions from upgrade() arguments/DDL."""
    upgrade = _upgrade_node(source)
    expressions: list[str] = []
    for node in ast.walk(upgrade):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in {
            "CheckConstraint",
            "create_check_constraint",
        }:
            expressions.extend(
                arg.value
                for arg in node.args
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "CHECK" in node.value.upper():
                expressions.append(node.value)
    return _compact(" ".join(expressions))


def _assert_allowed_values(expression: str, column: str, expected: set[str]) -> None:
    match = re.search(rf"\b{column}\s+in\s*\(([^)]+)\)", expression)
    assert match, f"missing executable {column} IN (...) check"
    assert set(re.findall(r"'([^']+)'", match.group(1))) == expected


def _assert_column_nullability(declaration: str, *, nullable: bool) -> None:
    """Accept SQL/SQLAlchemy defaults while rejecting the opposite contract."""
    normalized = declaration.lower()
    explicit_not_nullable = "nullable=false" in normalized
    sql_not_null = re.search(r"\bnot\s+null\b", normalized) is not None
    if nullable:
        assert not explicit_not_nullable and not sql_not_null, declaration
    else:
        assert explicit_not_nullable or sql_not_null, declaration


def _upgrade_function_definition(source: str, function_name: str) -> str:
    """Return executable CREATE FUNCTION DDL found inside upgrade()."""
    upgrade = _upgrade_node(source)
    definitions = [
        node.value
        for node in ast.walk(upgrade)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.search(
            rf"\bcreate\s+or\s+replace\s+function\s+"
            rf"(?:public\.)?{re.escape(function_name)}\b",
            node.value,
            re.IGNORECASE,
        )
    ]
    assert len(definitions) == 1, (
        f"upgrade() must execute exactly one definition for {function_name}; "
        f"found {len(definitions)}"
    )
    return _compact(definitions[0])


def _assert_pool_instrument_sha256_lock(function: str) -> None:
    assert "pg_advisory_xact_lock" in function
    assert re.search(
        r"pool_key[\s\S]{0,300}(?:chr\(31\)|\\x1f|\\037|\x1f)"
        r"[\s\S]{0,300}instrument_id",
        function,
    ), "lock preimage must be pool_key + an unambiguous separator + instrument_id"
    assert "digest(" in function and "sha256" in function
    assert re.search(r"substr(?:ing)?\(", function) and ",1,16)" in function
    assert "bit(64)" in function and "bigint" in function


def test_revision_contract_accepts_annotated_alembic_metadata(
    tmp_path: Path,
) -> None:
    migration = tmp_path / "014_position_capacity_claims.py"
    migration.write_text(
        'revision: str = "014_position_capacity_claims"\n'
        'down_revision: str | None = "013_accounting_transfer_type"\n',
        encoding="utf-8",
    )
    assert _revision_metadata(migration) == (
        "014_position_capacity_claims",
        ("013_accounting_transfer_type",),
    )


def test_nullable_column_parser_accepts_implicit_sqlalchemy_and_sql_defaults() -> None:
    sqlalchemy = '''
def upgrade():
    op.add_column("claims", sa.Column("optional_sa", sa.Text()))
'''
    raw_sql = '''
def upgrade():
    op.execute("ALTER TABLE claims ADD COLUMN optional_sql TEXT;")
'''
    _assert_column_nullability(_added_column(sqlalchemy, "optional_sa"), nullable=True)
    _assert_column_nullability(_added_column(raw_sql, "optional_sql"), nullable=True)

    with pytest.raises(AssertionError):
        _assert_column_nullability("optional TEXT NOT NULL", nullable=True)
    with pytest.raises(AssertionError):
        _assert_column_nullability("sa.Column('required', sa.Text())", nullable=False)


def test_revision_014_follows_accounting_transfer_type_without_a_parallel_table() -> None:
    source = _migration()
    assert _revision_metadata(MIGRATION) == (
        "014_position_capacity_claims",
        ("013_accounting_transfer_type",),
    )
    assert "strategy_instrument_claims" in source
    assert not re.search(
        r"(?:create_table|create\s+table)[\s\S]{0,120}strategy_position_claims",
        source,
        re.IGNORECASE,
    ), "014 must re-key strategy_instrument_claims, not create a second registry"


def test_revision_014_adds_stable_identity_lifecycle_and_exact_quantity_columns() -> None:
    source = _migration()
    contracts = {
        "claim_id": (r"(?:postgresql\.)?uuid(?:\(|\b)", False),
        "request_id": (r"(?:postgresql\.)?uuid(?:\(|\b)", False),
        "pool_key": (r"(?:(?:sa\.)?text\(|\btext\b)", False),
        "position_side": (r"(?:(?:sa\.)?text\(|\btext\b)", False),
        "venue_position_id": (r"(?:(?:sa\.)?text\(|\btext\b)", True),
        "client_order_id": (r"(?:(?:sa\.)?text\(|\btext\b)", True),
        "venue_order_id": (r"(?:(?:sa\.)?text\(|\btext\b)", True),
        "cumulative_filled_qty": (r"(?:sa\.)?numeric\(38,18\)", False),
        "remaining_qty": (r"(?:sa\.)?numeric\(38,18\)", False),
        "lifecycle_state": (r"(?:(?:sa\.)?text\(|\btext\b)", False),
        "created_at": (
            r"(?:(?:sa\.)?datetime\(timezone=true\)|\btimestamptz\b|"
            r"\btimestamp with time zone\b)",
            False,
        ),
        "terminal_at": (
            r"(?:(?:sa\.)?datetime\(timezone=true\)|\btimestamptz\b|"
            r"\btimestamp with time zone\b)",
            True,
        ),
    }
    for column, (type_pattern, nullable) in contracts.items():
        declaration = _added_column(source, column)
        assert re.search(type_pattern, declaration), (column, declaration)
        _assert_column_nullability(declaration, nullable=nullable)

    compact = _compact(source)
    assert re.search(
        r"(?:primarykeyconstraint\(['\"]claim_id['\"]\)|"
        r"create_primary_key\([^)]*\[['\"]claim_id['\"]\]|"
        r"primary\s+key\s*\(claim_id\))",
        compact,
    ), "claim_id must replace the legacy composite primary key"
    assert re.search(
        r"(?:uniqueconstraint\(['\"]request_id['\"]\)|"
        r"uniqueconstraint\(['\"]strategy_id['\"],['\"]request_id['\"]\)|"
        r"create_unique_constraint\([^)]*\[['\"]request_id['\"]\]|"
        r"create_unique_constraint\([^)]*\[['\"]strategy_id['\"],"
        r"['\"]request_id['\"]\]|"
        r"unique\s*\(request_id\)|"
        r"unique\s*\(strategy_id,request_id\)|"
        r"unique\s+index[\s\S]+?\((?:strategy_id,)?request_id\))",
        compact,
    ), "request_id must enforce request idempotency"


def test_revision_014_constrains_sides_lifecycle_and_legacy_active_projection() -> None:
    constraints = _upgrade_constraint_text(_migration())
    _assert_allowed_values(
        constraints,
        "position_side",
        {"long", "short", "both", "spot"},
    )
    _assert_allowed_values(
        constraints,
        "lifecycle_state",
        {
            "reserved",
            "submitted",
            "partial",
            "open",
            "exit_pending",
            "flat_retained",
            "released",
            "quarantined",
        },
    )
    active_equivalence = re.search(
        r"active\s*=\s*\(?lifecycle_state\s*(?:<>|!=)\s*'released'\)?",
        constraints,
    ) or re.search(
        r"active\s+is\s+true[\s\S]+lifecycle_state\s*(?:<>|!=)\s*'released'"
        r"[\s\S]+active\s+is\s+false[\s\S]+lifecycle_state\s*=\s*'released'",
        constraints,
    )
    assert active_equivalence, (
        "active must be true iff lifecycle_state is not RELEASED"
    )


def test_revision_014_quarantines_active_legacy_rows_without_losing_history() -> None:
    compact = _compact(_migration())
    assert "update" in compact and "strategy_instrument_claims" in compact
    assert "where active is true" in compact or "where active" in compact
    assert "quarantined" in compact
    assert "account_type" in compact and "spot" in compact and "both" in compact
    for preserved in (
        "strategy_id",
        "instrument_id",
        "account_type",
        "venue",
        "source",
        "active",
        "updated_at",
        "note",
    ):
        assert preserved in compact
    assert "where active is false" in compact or "not active" in compact


def test_revision_014_defines_only_the_five_narrow_strategy_apis() -> None:
    compact = _compact(_migration())
    signatures = (
        "reserve_strategy_position_claim(text,uuid,text,text,text,text)",
        "attach_strategy_position_claim_submission(text,uuid,text,text)",
        "advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text)",
        "read_strategy_position_claims(text,text)",
        "quarantine_strategy_position_claim(text,uuid,text)",
    )
    for signature in signatures:
        assert signature in compact, signature
        name = signature.split("(", 1)[0]
        assert _compact(
            f"revoke all on function public.{signature} from public"
        ) in compact
        assert _compact(
            f"grant execute on function public.{signature} to strategy_user"
        ) in compact
        assert _compact(
            f"alter function public.{signature} owner to nt_trading_ops"
        ) in compact
        function = re.search(
            rf"create\s+or\s+replace\s+function\s+(?:public\.)?{name}\b"
            rf"([\s\S]+?)(?=create\s+or\s+replace\s+function|def\s+downgrade|\Z)",
            compact,
        )
        assert function, name
        assert "security definer" in function.group(1), name
        assert _compact("set search_path = pg_catalog, public") in function.group(
            1
        ), name
    granted = set(
        re.findall(
            r"grant execute on function public\.([^ ]+\([^;]+?\))to strategy_user",
            compact,
        )
    )
    assert granted == set(signatures)


def test_revision_014_serializes_pool_instrument_ownership_and_audits_mutations() -> None:
    source = _migration()
    compact = _compact(source)
    reserve_function = _upgrade_function_definition(
        source,
        "reserve_strategy_position_claim",
    )
    _assert_pool_instrument_sha256_lock(reserve_function)
    assert "active is true" in reserve_function
    assert "position_capacity" in compact
    assert "insert into public.events" in compact or "insert into events" in compact
    assert "revoke insert,update,delete" in compact
    assert "strategy_instrument_claims" in compact
    assert "grant select" in compact and "strategy_user" in compact


def test_revision_014_uses_null_safe_cas_and_downgrade_preflight_locks() -> None:
    source = _migration()
    compact = _compact(source)
    advance_function = _upgrade_function_definition(
        source,
        "advance_strategy_position_claim",
    )
    assert "lifecycle_state is distinct from p_expected_state" in advance_function
    assert "p_expected_state is null" in advance_function
    assert "p_next_state is null" in advance_function
    downgrade = compact.split("def downgrade", 1)[1]
    strategies_lock = downgrade.index("lock table public.strategies in share mode")
    claims_lock = downgrade.index(
        "lock table public.strategy_instrument_claims in share mode"
    )
    status_read = downgrade.index("lower(s.status)in('online','paused')")
    lifecycle_read = downgrade.index(
        "lifecycle_state not in('quarantined','flat_retained','released')"
    )
    assert strategies_lock < status_read
    assert claims_lock < lifecycle_read
