"""Static contract for Alembic 014's durable position-capacity claims.

These tests intentionally precede the migration.  They pin the additive,
forward-compatible shape without touching a database; the behavioral contract
is exercised against disposable PostgreSQL in ``test_position_capacity_claims_pg``.
"""
from __future__ import annotations

from pathlib import Path
import re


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


def test_revision_014_follows_accounting_transfer_type_without_a_parallel_table() -> None:
    source = _migration()
    assert 'revision = "014_position_capacity_claims"' in source
    assert 'down_revision = "013_accounting_transfer_type"' in source
    assert "strategy_instrument_claims" in source
    assert not re.search(
        r"(?:create_table|create\s+table)[\s\S]{0,120}strategy_position_claims",
        source,
        re.IGNORECASE,
    ), "014 must re-key strategy_instrument_claims, not create a second registry"


def test_revision_014_adds_stable_identity_lifecycle_and_exact_quantity_columns() -> None:
    compact = _compact(_migration())
    for column in (
        "claim_id",
        "request_id",
        "pool_key",
        "position_side",
        "venue_position_id",
        "client_order_id",
        "venue_order_id",
        "cumulative_filled_qty",
        "remaining_qty",
        "lifecycle_state",
        "created_at",
        "updated_at",
        "terminal_at",
    ):
        assert column in compact, column
    assert "numeric(38, 18)" in compact or "numeric(38,18)" in compact
    assert "unique" in compact and "request_id" in compact


def test_revision_014_constrains_sides_lifecycle_and_legacy_active_projection() -> None:
    compact = _compact(_migration())
    for side in ("long", "short", "both", "spot"):
        assert f"'{side}'" in compact
    for state in (
        "reserved",
        "submitted",
        "partial",
        "open",
        "exit_pending",
        "flat_retained",
        "released",
        "quarantined",
    ):
        assert f"'{state}'" in compact
    assert "check" in compact
    assert "active" in compact
    assert "released" in compact
    assert "position_side" in compact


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
        assert f"revoke all on function public.{signature} from public" in compact
        assert f"grant execute on function public.{signature} to strategy_user" in compact
        assert f"alter function public.{signature} owner to nt_trading_ops" in compact
        function = re.search(
            rf"create\s+or\s+replace\s+function\s+(?:public\.)?{name}\b"
            rf"([\s\S]+?)(?=create\s+or\s+replace\s+function|def\s+downgrade|\Z)",
            compact,
        )
        assert function, name
        assert "security definer" in function.group(1), name
        assert "set search_path = pg_catalog, public" in function.group(1), name


def test_revision_014_serializes_pool_instrument_ownership_and_audits_mutations() -> None:
    compact = _compact(_migration())
    assert "pg_advisory_xact_lock" in compact
    assert "sha256" in compact or "digest(" in compact
    assert "pool_key" in compact and "instrument_id" in compact
    assert "position_capacity" in compact
    assert "insert into public.events" in compact or "insert into events" in compact
    assert "revoke insert,update,delete" in compact
    assert "strategy_instrument_claims" in compact
    assert "grant select" in compact and "strategy_user" in compact
