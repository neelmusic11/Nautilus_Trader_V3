"""T-P1-05 role-separation grants — static gate on scripts/role-separation-grants.sql.

CI-safe (no live DB): asserts the window-applied grant script carries exactly the
least-privilege top-ups the per-service coverage audit (2026-07-14) proved each
scoped role needs, so a silent edit that drops a grant (→ a service loses a
capability when repointed off the superuser) turns one assertion red.

The live drift gate (test_p1_least_privilege.py, expected_grants.yaml) flips to
the post-remediation baseline at the drain-checked window; this file guards the
SQL that produces that state.
"""
from pathlib import Path
import re

SQL = (Path(__file__).resolve().parents[1] / "scripts" / "role-separation-grants.sql").read_text()


def _norm(s: str) -> str:
    # collapse whitespace/newlines so multi-line GRANT ... TO role matches
    return re.sub(r"\s+", " ", s).lower()


NSQL = _norm(SQL)


def test_script_exists_and_is_transactional():
    assert SQL.strip(), "role-separation-grants.sql is empty"
    assert "begin;" in NSQL and "commit;" in NSQL, "grants must run in one transaction"


def test_strategy_user_topups():
    # boot-time dynamic-universe read + nui_logs ring-buffer trim (DELETE)
    assert "grant select on strategy_instrument_claims to strategy_user" in NSQL
    assert "grant delete on nui_logs to strategy_user" in NSQL


def test_strategy_accounting_topups_preserve_claim_read_and_revoke_financial_dml():
    assert "strategy_capital_allocations" in NSQL
    assert "strategy_inventory_lots" in NSQL
    assert "apply alembic revision 014 first" in NSQL
    assert "revoke all on strategy_capital_allocations from strategy_user" in NSQL
    assert "revoke all on strategy_inventory_lots from strategy_user" in NSQL
    assert "revoke update on order_events from strategy_user" in NSQL
    assert "grant select on strategy_instrument_claims to strategy_user" in NSQL
    assert "grant insert, update on strategy_capital_allocations to strategy_user" not in NSQL
    assert "grant insert, update on strategy_inventory_lots to strategy_user" not in NSQL


def test_marketdata_writer_topups():
    # instruments upsert (ON CONFLICT DO UPDATE) + backfill sentinel table
    assert "grant update on instruments to marketdata_writer" in NSQL
    assert "grant select, insert, update on initial_backfill_log to marketdata_writer" in NSQL


def test_relay_rw_created_guarded():
    # created NOLOGIN (LOGIN+password come from provision-db-credentials.sh)
    assert "relay_rw" in NSQL
    assert "create role relay_rw nologin" in NSQL
    assert "if not exists (select 1 from pg_roles where rolname = 'relay_rw')" in NSQL


def test_relay_rw_write_grants():
    # the relay writes commands/audit/events plus kill-switch watermarks in
    # metadata; relay_state and metadata both use ON CONFLICT updates.
    for tbl in ("nui_commands", "nui_audit_log", "events", "notification_events", "relay_state"):
        assert tbl in NSQL, f"relay_rw missing write table {tbl}"
    assert "grant insert on metadata to relay_rw" in NSQL
    assert "grant update on metadata to relay_rw" in NSQL
    assert "grant update on relay_state to relay_rw" in NSQL
    # BIGSERIAL sequences for the four INSERT tables (relay_state has TEXT PK)
    assert "grant usage on sequence" in NSQL
    for seq in ("nui_commands_id_seq", "nui_audit_log_id_seq",
                "notification_events_id_seq", "events_id_seq"):
        assert seq in NSQL, f"relay_rw missing sequence grant {seq}"


def test_relay_rw_terminal_state_grants_are_exact():
    assert (
        "grant select, insert, update on strategy_terminal_kill_latch to relay_rw"
        in NSQL
    )
    assert (
        "grant select, insert, update on strategy_restart_drawdown_events to relay_rw"
        in NSQL
    )
    assert "grant delete on strategy_terminal_kill_latch to relay_rw" not in NSQL
    assert "grant delete on strategy_restart_drawdown_events to relay_rw" not in NSQL


def test_relay_rw_read_grants_cover_the_eleven():
    read_grants = " ".join(
        match.group(1)
        for match in re.finditer(r"grant select on (.*?) to relay_rw", NSQL)
    )
    for tbl in ("live_trades", "equity_snapshots", "strategies", "metadata", "candles",
                "candles_5m", "market_caps", "funding_rates", "pair_locks",
                "relay_state", "nui_audit_log", "nui_commands"):
        assert tbl in read_grants, f"relay_rw missing read table {tbl}"


def test_no_grant_to_admin_or_superuser_role():
    # this script must never widen the admin role; only scoped roles appear as grantees
    assert "to nt_trading_ops" not in NSQL, "grants must target scoped roles, not the admin role"


def test_accounting_roles_use_capabilities_and_relay_gets_read_only_access():
    assert "grant accounting_ingest to accounting_coordinator" in NSQL
    assert "grant accounting_reader to accounting_coordinator" in NSQL
    assert "revoke accounting_reader from accounting_manager" in NSQL
    assert "grant connect on database nt_trading to accounting_coordinator, accounting_manager" in NSQL
    accounting_reads = " ".join(
        match.group(1)
        for match in re.finditer(r"grant select on (.*?) to relay_rw", NSQL)
    )
    for table in (
        "accounting_pools", "accounting_epochs", "venue_account_snapshots",
        "venue_account_events", "accounting_ingestion_watermarks",
    ):
        assert table in accounting_reads
    relay_mutations = [
        statement for statement in NSQL.split(";")
        if statement.strip().startswith(("grant insert", "grant update", "grant delete"))
        and "accounting_" in statement and "to relay_rw" in statement
    ]
    assert relay_mutations == []
