"""Real-PostgreSQL replay coverage for identity-repair ledger invariants.

This gate uses the project-standard throwaway fresh-initdb image.  It proves
the migration's database behaviour rather than relying solely on source-text
assertions: receipt recurrence does not advance material version, changed proof
does, stale fingerprints are rejected, and the paired rollback executes after
terminal resolution without leaving dependent functions/triggers behind.
"""
from __future__ import annotations

import os
import json
import threading
import time
import uuid

import pytest

from tests.test_initdb_replay import (
    IMAGE,
    INIT_DIR,
    _BOOT_TIMEOUT_S,
    _INIT_DONE_MARKER,
    _docker,
    _logs,
    _require_docker_and_image,
)


_USER = "nt_trading_ops"
_DB = "nt_trading"
_PW = "identity-repair-gate"


def _mapped_port(name: str) -> str:
    return _docker(
        "inspect", "-f",
        "{{(index (index .NetworkSettings.Ports \"5432/tcp\") 0).HostPort}}", name,
    ).stdout.strip()


@pytest.fixture
def pg_conn():
    _require_docker_and_image()
    psycopg2 = pytest.importorskip("psycopg2")
    name = f"nt-identity-repair-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", "-v", name)
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "--label", "codex.identity-repair-test=true",
            "-e", f"POSTGRES_DB={_DB}",
            "-e", f"POSTGRES_USER={_USER}",
            "-e", f"POSTGRES_PASSWORD={_PW}",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",
            "-p", "127.0.0.1::5432",
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
            IMAGE, "postgres",
        )
        assert run.returncode == 0, f"docker run failed: {run.stderr}"
        outcome = "timeout"
        while time.time() - start < _BOOT_TIMEOUT_S:
            status = _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip()
            if status == "exited":
                outcome = "exited"
                break
            ready = _docker(
                "exec", name, "pg_isready", "-U", _USER, "-d", _DB,
            ).returncode == 0
            if ready and _INIT_DONE_MARKER in _logs(name):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", (
            f"throwaway PG did not init cleanly (outcome={outcome}).\n"
            + "\n".join(_logs(name).splitlines()[-30:])
        )
        port = _mapped_port(name)
        assert port, "no published host port for the throwaway PG"
        conn = psycopg2.connect(
            f"postgresql://{_USER}:{_PW}@127.0.0.1:{port}/{_DB}", connect_timeout=10,
        )
        conn.autocommit = True
        yield conn
        conn.close()
    finally:
        _docker("rm", "-f", "-v", name)


def _insert_live_trade(
    conn,
    *,
    strategy_id: str = "S8",
    account_id: str = "acct-a",
    current_position_id: str = "journal-old-1",
    symbol: str = "BTC",
    instrument_id: str = "BTCUSDT-PERP.BINANCE",
    opening_order_id: str = "O-20261015-000001-NT-S8-1",
    position_mode_source: str = "runner_config",
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO strategies (id, display_name, status, mode)
            VALUES (%s, %s, 'offline', 'dry')
            ON CONFLICT (id) DO NOTHING
            """,
            (strategy_id, strategy_id),
        )
        cur.execute(
            """
            INSERT INTO live_trades (
                strategy_id, symbol, venue, side, pos_dir, direction,
                entry_price, qty, status, nt_position_id, opening_order_id,
                venue_order_id, account_id, declared_position_mode,
                position_mode_source, nt_strategy_id, instrument_id
            ) VALUES (
                %s, %s, 'BINANCE', 'buy', 1, 'long',
                100.0, 1.0, 'open', %s, %s,
                'venue-order-1', %s, 'HEDGING',
                %s, 'S8-NT', %s
            ) RETURNING id, identity_revision
            """,
            (
                strategy_id,
                symbol,
                current_position_id,
                opening_order_id,
                account_id,
                position_mode_source,
                instrument_id,
            ),
        )
        trade_id, revision = cur.fetchone()
        assert revision == 1
        return trade_id


def _insert_candidate(
    conn,
    *,
    strategy_id: str = "S8",
    account_id: str = "acct-a",
    current_position_id: str = "journal-old-1",
    proposed_position_id: str = "reported-1",
    symbol: str = "BTC",
    instrument_id: str = "BTCUSDT-PERP.BINANCE",
    opening_order_id: str = "O-20261015-000001-NT-S8-1",
    evidence_hash: str = "hash-1",
    fingerprint: str = "fingerprint-1",
    position_mode_source: str = "runner_config",
) -> int:
    trade_id = _insert_live_trade(
        conn,
        strategy_id=strategy_id,
        account_id=account_id,
        current_position_id=current_position_id,
        symbol=symbol,
        instrument_id=instrument_id,
        opening_order_id=opening_order_id,
        position_mode_source=position_mode_source,
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO reconciliation_identity_repairs (
                manager_strategy_id, nt_strategy_id, venue, account_id,
                position_mode, readiness_client_id, cache_position_id,
                cache_opening_client_order_id, reported_position_id,
                cache_instrument_id, cache_direction, cache_quantity,
                reported_quantity, reported_position_side,
                cache_entry_price, reported_entry_price,
                readiness_evidence_received_at,
                journal_trade_id, journal_cache_position_id,
                journal_declared_position_mode, journal_position_mode_source,
                journal_opening_client_order_id, journal_opening_venue_order_id,
                journal_direction, journal_quantity, journal_entry_price,
                journal_identity_revision,
                evidence_snapshot, evidence_snapshot_hash, candidate_fingerprint,
                readiness_receipt,
                first_evidence_snapshot, first_evidence_snapshot_hash,
                first_candidate_fingerprint, first_readiness_receipt,
                first_evidence_received_at,
                evidence_checks, scope_complete, automated_decision,
                decision_reason_codes, lifecycle_state
            ) VALUES (
                %s, 'S8-NT', 'BINANCE', %s, 'HEDGING', 'BINANCE', %s,
                %s, %s, %s, %s, 1.0,
                1.0, 'LONG', 100.0, 100.0, '2026-10-07T00:00:00Z',
                %s, %s, 'HEDGING', %s,
                %s, 'venue-order-1', 'LONG', 1.0, 100.0, 1,
                '{"reported_position_id":"reported-1"}', %s, %s,
                '{"request_id":"fixture-1"}',
                '{"reported_position_id":"reported-1"}', %s, %s,
                '{"request_id":"fixture-1"}',
                '2026-10-07T00:00:00Z', '{"raw_native":true}', TRUE,
                'needs_decision', ARRAY['automatic_enqueue_disabled'], 'detected'
            ) RETURNING id
            """,
            (
                strategy_id,
                account_id,
                proposed_position_id,
                opening_order_id,
                proposed_position_id,
                instrument_id,
                "LONG",
                trade_id,
                current_position_id,
                position_mode_source,
                opening_order_id,
                evidence_hash,
                fingerprint,
                evidence_hash,
                fingerprint,
            ),
        )
        repair_id = cur.fetchone()[0]
        cur.execute(
            """
            SELECT transition_reconciliation_identity_repair_lifecycle(
                %s, 1, 'detected', 'needs_decision', 'test:fixture'
            )
            """,
            (repair_id,),
        )
        return repair_id


def _fresh_observation_request(**overrides):
    from nui.sdk.identity_repair_observation import IdentityRepairObservationRequest

    received = time.time_ns()
    values = {
        "manager_strategy_id": "S8",
        "nt_strategy_id": "S8-NT",
        "venue": "BINANCE",
        "account_id": "acct-a",
        "position_mode": "HEDGING",
        "readiness_client_id": "BINANCE",
        "cache_position_id": "reported-observation-1",
        "cache_opening_client_order_id": "O-20261015-000001-NT-S8-1",
        "reported_position_id": "reported-observation-1",
        "cache_instrument_id": "BTCUSDT-PERP.BINANCE",
        "cache_direction": "LONG",
        "cache_quantity": "1",
        "reported_quantity": "1",
        "reported_position_side": "LONG",
        "cache_entry_price": "100",
        "reported_entry_price": "100",
        "outcome": "COMPLETE",
        "health": "HEALTHY",
        "provenance": ("NATIVE",),
        "request_id": str(uuid.uuid4()),
        "request_generation": 1,
        "mode_source_generation": 1,
        "mode_source_timestamp_ns": received - 3_000_000,
        "requested_at_ns": received - 4_000_000,
        "reported_observed_at_ns": received - 2_000_000,
        "completed_at_ns": received - 1_000_000,
        "readiness_evidence_received_at_ns": received,
        "deadline_ns": received + 5_000_000_000,
        "freshness_ns": 5_000_000_000,
        "journal_trade_id": 1,
        "journal_cache_position_id": "journal-observation-1",
        "journal_declared_position_mode": "HEDGING",
        "journal_position_mode_source": "runner_config",
        "journal_opening_client_order_id": "O-20261015-000001-NT-S8-1",
        "journal_opening_venue_order_id": "venue-order-1",
        "journal_direction": "LONG",
        "journal_quantity": "1",
        "journal_entry_price": "100",
        "journal_identity_revision": 1,
    }
    values.update(overrides)
    return IdentityRepairObservationRequest(**values)


def test_observation_api_upserts_recurrence_and_material_change_without_enqueuing(pg_conn):
    from nui.sdk.identity_repair_observation import record_identity_repair_observation

    psycopg2 = pytest.importorskip("psycopg2")
    trade_id = _insert_live_trade(
        pg_conn,
        current_position_id="journal-observation-1",
    )
    connection_dsn = (
        f"postgresql://{_USER}:{_PW}@{pg_conn.info.host}:"
        f"{pg_conn.info.port}/{pg_conn.info.dbname}"
    )
    observation_conn = psycopg2.connect(connection_dsn, connect_timeout=10)
    observation_conn.autocommit = False
    try:
        with observation_conn.cursor() as cur:
            cur.execute("SET ROLE strategy_user")
        first_request = _fresh_observation_request(journal_trade_id=trade_id)
        first = record_identity_repair_observation(observation_conn, first_request)
        assert first["candidate_version"] == 1
        assert first["observation_sequence"] == 1
        assert first["lifecycle_state"] == "detected"

        second_seed = _fresh_observation_request(
            journal_trade_id=trade_id,
            request_generation=2,
            mode_source_generation=2,
        )
        repeated = record_identity_repair_observation(observation_conn, second_seed)
        assert repeated["repair_id"] == first["repair_id"]
        assert repeated["candidate_version"] == 1
        assert repeated["observation_sequence"] == 2
        assert repeated["occurrence_count"] == 2

        changed_seed = _fresh_observation_request(
            journal_trade_id=trade_id,
            cache_quantity="1.1",
            reported_quantity="1.1",
            request_generation=3,
            mode_source_generation=3,
        )
        changed = record_identity_repair_observation(observation_conn, changed_seed)
        assert changed["candidate_version"] == 2
        assert changed["observation_sequence"] == 3
        assert changed["evidence_snapshot_hash"] != first["evidence_snapshot_hash"]

        with observation_conn.cursor() as cur:
            cur.execute("RESET ROLE")
            cur.execute(
                "SELECT count(*), max(automated_decision) "
                "FROM reconciliation_identity_repairs WHERE id = %s",
                (first["repair_id"],),
            )
            assert cur.fetchone() == (1, "hard_block")
            cur.execute(
                "SELECT decision_reason_codes "
                "FROM reconciliation_identity_repairs WHERE id = %s",
                (first["repair_id"],),
            )
            assert cur.fetchone()[0] == ["quantity_conflict"]
            cur.execute(
                "SELECT count(*) FROM reconciliation_identity_repair_observations "
                "WHERE repair_id = %s",
                (first["repair_id"],),
            )
            assert cur.fetchone()[0] == 3
            cur.execute("SELECT count(*) FROM nui_commands WHERE command = 'rebind_position_identity'")
            assert cur.fetchone()[0] == 0
    finally:
        observation_conn.close()


def test_observation_api_rejects_malformed_numeric_shape_before_any_cast_or_write(pg_conn):
    psycopg2 = pytest.importorskip("psycopg2")
    connection_dsn = (
        f"postgresql://{_USER}:{_PW}@{pg_conn.info.host}:"
        f"{pg_conn.info.port}/{pg_conn.info.dbname}"
    )
    observation_conn = psycopg2.connect(connection_dsn, connect_timeout=10)
    observation_conn.autocommit = False
    try:
        cases = (
            ("readiness_receipt", "mode_source_timestamp_ns", "not-a-number"),
            ("evidence_snapshot", "journal_trade_id", 2**63),
            ("evidence_snapshot", "cache_quantity", "1000000000000000000"),
            ("evidence_snapshot", "reported_entry_price", "1.1234567890123"),
        )
        for section, key, value in cases:
            payload = _fresh_observation_request().to_database_payload()
            payload[section][key] = value
            with observation_conn.cursor() as cur:
                cur.execute("SET ROLE strategy_user")
                with pytest.raises(psycopg2.Error) as exc_info:
                    cur.execute(
                        "SELECT public.record_reconciliation_identity_repair_observation(%s::jsonb)",
                        (json.dumps(payload),),
                    )
            assert exc_info.value.pgcode == "22023"
            observation_conn.rollback()
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM reconciliation_identity_repairs")
            assert cur.fetchone()[0] == 0
            cur.execute("SELECT count(*) FROM reconciliation_identity_repair_observations")
            assert cur.fetchone()[0] == 0
    finally:
        observation_conn.close()


def test_non_authoritative_mode_source_is_quarantine_only(pg_conn) -> None:
    with pytest.raises(Exception):
        _insert_candidate(
            pg_conn,
            position_mode_source="cache_inference",
        )

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM reconciliation_identity_repairs "
            "WHERE journal_position_mode_source = 'cache_inference'",
        )
        assert cur.fetchone()[0] == 0


def _candidate_state(conn, repair_id: int) -> tuple[int, int, int, str, str, str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT candidate_version, observation_sequence, occurrence_count,
                   candidate_fingerprint, evidence_snapshot_hash, reported_position_id
              FROM reconciliation_identity_repairs
             WHERE id = %s
            """,
            (repair_id,),
        )
        return cur.fetchone()


def test_sdk_mutators_require_one_complete_opening_identity(pg_conn):
    from nui.sdk.pg_trade_writer import PgTradeWriter

    # The SDK's numeric-companion migration is outside the fresh-initdb bundle
    # used by this identity-repair fixture. Add only those telemetry columns in
    # this disposable database so the test reaches the identity predicates.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            ALTER TABLE live_trades
              ADD COLUMN IF NOT EXISTS entry_price_num NUMERIC(20, 8),
              ADD COLUMN IF NOT EXISTS qty_num NUMERIC(20, 8),
              ADD COLUMN IF NOT EXISTS current_price_num NUMERIC(20, 8),
              ADD COLUMN IF NOT EXISTS upnl_usdt_num NUMERIC(20, 8)
            """,
        )

    first_id = _insert_live_trade(
        pg_conn,
        current_position_id="shared-pid",
        opening_order_id="O-20261016-000001-NT-S8-1",
    )
    second_id = _insert_live_trade(
        pg_conn,
        current_position_id="shared-pid",
        opening_order_id="O-20261016-000002-NT-S8-2",
    )
    writer = PgTradeWriter(strategy_id="S8", venue="BINANCE")
    writer._conn = pg_conn
    route = {
        "nt_position_id": "shared-pid",
        "account_id": "acct-a",
        "declared_position_mode": "HEDGING",
        "position_mode_source": "runner_config",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "nt_strategy_id": "S8-NT",
    }

    writer.update_open_upnl([{**route, "current_price": 105.0, "upnl_usdt": 5.0}])
    writer.ensure_open_row_completeness([{**route, "entry_price": 101.0, "qty": 3.0}])
    writer.log_trade_close(
        symbol="BTC",
        entry_time_ns=1,
        exit_price=110.0,
        exit_time_ns=2,
        exit_reason="test",
        pnl_pct=0.1,
        **route,
    )
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT id, status, current_price, qty FROM live_trades "
            "WHERE id IN (%s, %s) ORDER BY id",
            (first_id, second_id),
        )
        assert cur.fetchall() == [
            (first_id, "open", None, 1.0),
            (second_id, "open", None, 1.0),
        ]

    opening_order_id = "O-20261016-000001-NT-S8-1"
    writer.update_open_upnl([{
        **route,
        "opening_order_id": opening_order_id,
        "current_price": 105.0,
        "upnl_usdt": 5.0,
    }])
    writer.ensure_open_row_completeness([{
        **route,
        "opening_order_id": opening_order_id,
        "entry_price": 101.0,
        "qty": 3.0,
    }])
    writer.log_trade_close(
        symbol="BTC",
        entry_time_ns=1,
        exit_price=110.0,
        exit_time_ns=2,
        exit_reason="test",
        pnl_pct=0.1,
        opening_order_id=opening_order_id,
        **route,
    )
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT id, status, current_price, qty FROM live_trades "
            "WHERE id IN (%s, %s) ORDER BY id",
            (first_id, second_id),
        )
        assert cur.fetchall() == [
            (first_id, "closed", 105.0, 3.0),
            (second_id, "open", None, 1.0),
        ]


def _fresh_receipt(
    *,
    proposed_position_id: str,
    account_id: str = "acct-a",
    evidence_hash: str = "hash-1",
) -> dict[str, object]:
    now_ns = time.time_ns()
    return {
        "request_id": str(uuid.uuid4()),
        "client_id": "BINANCE",
        "account_id": account_id,
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "position_mode": "HEDGING",
        "outcome": "COMPLETE",
        "health": "HEALTHY",
        "provenance": ["NATIVE"],
        "reported_position_id": proposed_position_id,
        "position_side": "LONG",
        "quantity": "1.0",
        "reported_entry_price": "100.0",
        "request_generation": 7,
        "mode_source_generation": 11,
        "mode_source_timestamp_ns": now_ns - 500_000_000,
        "report_observed_at_ns": now_ns - 400_000_000,
        # A coalesced late joiner may request after the sampled mode/report.
        "requested_at_ns": now_ns - 300_000_000,
        "completed_at_ns": now_ns - 200_000_000,
        "received_at_ns": now_ns - 100_000_000,
        "deadline_ns": now_ns + 5_000_000_000,
        "freshness_ns": 5_000_000_000,
        "evidence_snapshot_hash": evidence_hash,
    }


def _prepare_apply_case(
    conn,
    *,
    account_id: str = "acct-a",
    current_position_id: str = "journal-old-apply",
    proposed_position_id: str = "journal-new-apply",
    lease_seconds: float = 30.0,
    evidence_hash: str = "hash-1",
    fingerprint: str = "fingerprint-1",
) -> dict[str, object]:
    repair_id = _insert_candidate(
        conn,
        account_id=account_id,
        current_position_id=current_position_id,
        proposed_position_id=proposed_position_id,
        evidence_hash=evidence_hash,
        fingerprint=fingerprint,
    )
    lease_id = uuid.uuid4().hex
    with conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_intent")
        try:
            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            command_id = cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")
        cur.execute("SET ROLE identity_repair_executor")
        try:
            cur.execute(
                "SELECT claim_reconciliation_identity_repair_command(%s, %s, %s)",
                (command_id, lease_id, lease_seconds),
            )
            claim = cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")
    assert claim["actor"] == "operator:alice"
    assert claim["actor_principal"] == _USER
    return {
        "repair_id": repair_id,
        "command_id": command_id,
        "lease_id": lease_id,
        "current_position_id": current_position_id,
        "proposed_position_id": proposed_position_id,
        "receipt": _fresh_receipt(
            proposed_position_id=proposed_position_id,
            account_id=account_id,
            evidence_hash=evidence_hash,
        ),
        "evidence_hash": evidence_hash,
        "fingerprint": fingerprint,
    }


def _apply_case(conn, case: dict[str, object]) -> dict[str, object]:
    with conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_executor")
        try:
            cur.execute(
                """
                SELECT apply_reconciliation_identity_repair(
                    %s, 1, %s, %s, 1,
                    %s, %s, 'operator:alice', %s, %s, %s::jsonb
                )
                """,
                (
                    case["repair_id"],
                    case["evidence_hash"],
                    case["fingerprint"],
                    case["current_position_id"],
                    case["proposed_position_id"],
                    case["command_id"],
                    case["lease_id"],
                    json.dumps(case["receipt"], sort_keys=True),
                ),
            )
            return cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")


def _verified_receipt(case: dict[str, object]) -> dict[str, object]:
    """Return one fresh, exact native receipt for the applied identity."""
    now_ns = time.time_ns()
    mode_timestamp_ns = now_ns - 6_000_000
    report_timestamp_ns = now_ns - 4_000_000
    return {
        "request_id": str(uuid.uuid4()),
        "client_id": "BINANCE",
        "account_id": "acct-a",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "manager_strategy_id": "S8",
        "nt_strategy_id": "S8-NT",
        "venue": "BINANCE",
        "opening_order_id": "O-20261015-000001-NT-S8-1",
        "position_mode": "HEDGING",
        "reported_position_mode": "HEDGING",
        "position_side": "LONG",
        "outcome": "COMPLETE",
        "health": "HEALTHY",
        "provenance": ["NATIVE"],
        "raw_reports": [{
            "account_id": "acct-a",
            "instrument_id": "BTCUSDT-PERP.BINANCE",
            "position_side": "LONG",
            "quantity": "1.0",
            "venue_position_id": case["proposed_position_id"],
            "ts_last": report_timestamp_ns,
            "ts_init": now_ns - 3_000_000,
        }],
        "reported_position_id": case["proposed_position_id"],
        "quantity": "1.0",
        "same_side_report_ids": [case["proposed_position_id"]],
        "committed_position_id": case["proposed_position_id"],
        "request_generation": 1,
        "mode_source_generation": 1,
        "mode_source_timestamp_ns": mode_timestamp_ns,
        "report_observed_at_ns": report_timestamp_ns,
        "completed_at_ns": now_ns - 2_000_000,
        "received_at_ns": now_ns - 1_000_000,
        "requested_at_ns": now_ns - 5_000_000,
        "deadline_ns": now_ns + 5_000_000_000,
        "freshness_ns": 5_000_000_000,
    }


def _claim_verification(
    conn,
    command_id: int,
    lease_id: str,
    lease_seconds: float,
) -> dict[str, object]:
    with conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_executor")
        try:
            cur.execute(
                "SELECT claim_reconciliation_identity_repair_verification(%s, %s, %s)",
                (command_id, lease_id, lease_seconds),
            )
            return cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")


def _finalize_verified_verification(
    conn,
    *,
    command_id: int,
    lease_id: str,
    verification_attempt: int,
    receipt: dict[str, object],
) -> dict[str, object]:
    with conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_executor")
        try:
            cur.execute(
                """
                SELECT finalize_reconciliation_identity_repair_verification(
                    %s, %s, %s, 'verified', '', %s::jsonb
                )
                """,
                (
                    command_id,
                    lease_id,
                    verification_attempt,
                    json.dumps(receipt, sort_keys=True),
                ),
            )
            return cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")


def _connection_dsn(conn) -> str:
    return (
        f"postgresql://{_USER}:{_PW}@{conn.info.host}:"
        f"{conn.info.port}/{conn.info.dbname}"
    )


def test_manager_intent_and_bridge_execution_are_separate_capabilities(pg_conn) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    repair_id = _insert_candidate(
        pg_conn,
        current_position_id="role-old",
        proposed_position_id="role-new",
    )
    with pg_conn.cursor() as cur:
        cur.execute("CREATE ROLE ir_manager_test LOGIN PASSWORD 'manager-test-password'")
        cur.execute("GRANT identity_repair_intent TO ir_manager_test")
        cur.execute("CREATE ROLE ir_bridge_test LOGIN PASSWORD 'bridge-test-password'")
        cur.execute("GRANT identity_repair_executor TO ir_bridge_test")

    manager = psycopg2.connect(
        host=pg_conn.info.host,
        port=pg_conn.info.port,
        dbname=pg_conn.info.dbname,
        user="ir_manager_test",
        password="manager-test-password",
        connect_timeout=10,
    )
    bridge = psycopg2.connect(
        host=pg_conn.info.host,
        port=pg_conn.info.port,
        dbname=pg_conn.info.dbname,
        user="ir_bridge_test",
        password="bridge-test-password",
        connect_timeout=10,
    )
    manager.autocommit = True
    bridge.autocommit = True
    try:
        with manager.cursor() as cur:
            cur.execute("SET ROLE identity_repair_intent")
            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            command_id = cur.fetchone()[0]
            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            assert cur.fetchone()[0] == command_id
            with pytest.raises(Exception, match="permission denied"):
                cur.execute(
                    "SELECT claim_reconciliation_identity_repair_command(%s, 'bad', 30)",
                    (command_id,),
                )
            with pytest.raises(Exception, match="immutable intent"):
                cur.execute(
                    "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                    (repair_id, "operator:bob"),
                )

        lease_id = uuid.uuid4().hex
        with bridge.cursor() as cur:
            cur.execute("SET ROLE identity_repair_executor")
            with pytest.raises(Exception, match="permission denied"):
                cur.execute(
                    "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                    (repair_id, "operator:alice"),
                )
            cur.execute(
                "SELECT claim_reconciliation_identity_repair_command(%s, %s, 30)",
                (command_id, lease_id),
            )
            claim = cur.fetchone()[0]
            assert claim["actor_principal"] == "ir_bridge_test"

        case = {
            "repair_id": repair_id,
            "command_id": command_id,
            "lease_id": lease_id,
            "current_position_id": "role-old",
            "proposed_position_id": "role-new",
            "receipt": _fresh_receipt(proposed_position_id="role-new"),
            "evidence_hash": "hash-1",
            "fingerprint": "fingerprint-1",
        }
        result = _apply_case(bridge, case)
        assert result["cache_position_id"] == "role-new"
    finally:
        manager.close()
        bridge.close()


def test_scope_complete_cannot_hide_a_null_journal_revision(pg_conn) -> None:
    repair_id = _insert_candidate(
        pg_conn,
        current_position_id="null-revision-old",
        proposed_position_id="null-revision-new",
    )
    with pytest.raises(Exception):
        with pg_conn.cursor() as cur:
            cur.execute(
                "UPDATE reconciliation_identity_repairs "
                "SET journal_identity_revision = NULL WHERE id = %s",
                (repair_id,),
            )


def test_apply_rejects_noncanonical_receipt_shape_before_mutation(pg_conn) -> None:
    lowercase_side = _prepare_apply_case(
        pg_conn,
        account_id="acct-side",
        current_position_id="side-old",
        proposed_position_id="side-new",
    )
    lowercase_side["receipt"] = dict(lowercase_side["receipt"], position_side="long")
    with pytest.raises(Exception, match="malformed"):
        _apply_case(pg_conn, lowercase_side)

    numeric_hash = _prepare_apply_case(
        pg_conn,
        account_id="acct-hash",
        current_position_id="hash-old",
        proposed_position_id="hash-new",
        evidence_hash="7",
    )
    numeric_hash["receipt"] = dict(numeric_hash["receipt"], evidence_snapshot_hash=7)
    with pytest.raises(Exception, match="malformed"):
        _apply_case(pg_conn, numeric_hash)


def test_expired_claim_is_reclaimed_and_old_lease_cannot_apply(pg_conn) -> None:
    case = _prepare_apply_case(
        pg_conn,
        current_position_id="reclaim-old",
        proposed_position_id="reclaim-new",
        lease_seconds=0.05,
    )
    old_lease = case["lease_id"]
    time.sleep(0.1)
    replacement_lease = uuid.uuid4().hex
    with pg_conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_executor")
        try:
            cur.execute(
                "SELECT claim_reconciliation_identity_repair_command(%s, %s, 30)",
                (case["command_id"], replacement_lease),
            )
            claim = cur.fetchone()[0]
        finally:
            cur.execute("RESET ROLE")
    assert claim["lease_id"] == replacement_lease

    with pytest.raises(Exception, match="matching claimed"):
        _apply_case(pg_conn, case)

    case["lease_id"] = replacement_lease
    result = _apply_case(pg_conn, case)
    assert result["cache_position_id"] == "reclaim-new"
    with pg_conn.cursor() as cur:
        cur.execute("SELECT retry_count FROM nui_commands WHERE id = %s", (case["command_id"],))
        assert cur.fetchone()[0] == 2
    assert old_lease != replacement_lease


def test_apply_is_db_owned_exactly_once_and_replayable(pg_conn) -> None:
    case = _prepare_apply_case(pg_conn)

    # The historical strategy role keeps ordinary telemetry writes, but the
    # database—not application convention—owns semantic identity and repair
    # command creation/mutation.
    with pg_conn.cursor() as cur:
        cur.execute("SET ROLE strategy_user")
        try:
            cur.execute(
                "UPDATE live_trades SET current_price = 101 WHERE nt_position_id = %s",
                (case["current_position_id"],),
            )
            assert cur.rowcount == 1
            with pytest.raises(Exception, match="identity-repair owner"):
                cur.execute(
                    "UPDATE live_trades SET nt_position_id = 'forged' "
                    "WHERE nt_position_id = %s",
                    (case["current_position_id"],),
                )
            with pytest.raises(Exception, match="identity-repair commands"):
                cur.execute(
                    """
                    INSERT INTO nui_commands (
                        strategy_id, command, issued_at, status, lifecycle_state,
                        identity_repair_id, identity_repair_version
                    ) VALUES ('S8', 'rebind_position_identity', 1, 'pending',
                              'queued', %s, 1)
                    """,
                    (case["repair_id"],),
                )
            with pytest.raises(Exception, match="identity-repair commands"):
                cur.execute(
                    "UPDATE nui_commands SET payload = '{}' WHERE id = %s",
                    (case["command_id"],),
                )
        finally:
            cur.execute("RESET ROLE")

    first = _apply_case(pg_conn, case)
    second = _apply_case(pg_conn, case)
    assert second == first
    assert first == {
        "repair_id": case["repair_id"],
        "journal_trade_id": first["journal_trade_id"],
        "previous_cache_position_id": case["current_position_id"],
        "cache_position_id": case["proposed_position_id"],
        "identity_revision": 2,
        "candidate_version": 1,
        "evidence_snapshot_hash": "hash-1",
        "lifecycle_state": "pending_verification",
    }

    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT nt_position_id, identity_revision, qty
              FROM live_trades
             WHERE id = %s
            """,
            (first["journal_trade_id"],),
        )
        assert cur.fetchone() == (case["proposed_position_id"], 2, 1.0)
        cur.execute(
            """
            SELECT lifecycle_state, repair_readiness_receipt
              FROM reconciliation_identity_repairs
             WHERE id = %s
            """,
            (case["repair_id"],),
        )
        assert cur.fetchone() == ("pending_verification", case["receipt"])
        cur.execute(
            """
            SELECT status, lifecycle_state, completed_at,
                   pg_typeof(completed_at)::text, lease_expires_ts
              FROM nui_commands
             WHERE id = %s
            """,
            (case["command_id"],),
        )
        status, lifecycle, completed_at, completed_type, lease_expires = cur.fetchone()
        assert (status, lifecycle, completed_type, lease_expires) == (
            "done", "completed", "double precision", None,
        )
        assert isinstance(completed_at, float) and completed_at > 0
        cur.execute(
            """
            SELECT count(*)
              FROM reconciliation_identity_repair_audit
             WHERE repair_id = %s
               AND event_type = 'identity_rebind_committed'
            """,
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == 1


def test_apply_rejects_expired_command_lease_without_mutation(pg_conn) -> None:
    case = _prepare_apply_case(pg_conn, lease_seconds=0.05)
    time.sleep(0.1)

    with pytest.raises(Exception, match="lease expired"):
        _apply_case(pg_conn, case)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT nt_position_id, identity_revision FROM live_trades "
            "WHERE nt_position_id = %s",
            (case["current_position_id"],),
        )
        assert cur.fetchone() == (case["current_position_id"], 1)
        cur.execute(
            "SELECT lifecycle_state FROM reconciliation_identity_repairs WHERE id = %s",
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == "needs_decision"
        cur.execute(
            """
            SELECT count(*)
              FROM reconciliation_identity_repair_audit
             WHERE repair_id = %s
               AND event_type = 'identity_rebind_committed'
            """,
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == 0


def test_apply_rechecks_receipt_and_lease_after_scope_lock_wait(pg_conn) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    case = _prepare_apply_case(pg_conn, lease_seconds=1.0)
    case["receipt"]["freshness_ns"] = 1_000_000_000
    blocker = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
    blocker.autocommit = False
    worker_started = threading.Event()
    errors: list[Exception] = []
    results: list[dict[str, object]] = []

    with blocker.cursor() as cur:
        cur.execute(
            "SELECT lock_reconciliation_identity_repair_scope(%s, %s, %s, %s, %s)",
            (
                "S8",
                "BINANCE",
                "acct-a",
                "HEDGING",
                case["proposed_position_id"],
            ),
        )

    def _run() -> None:
        conn = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
        conn.autocommit = True
        try:
            worker_started.set()
            results.append(_apply_case(conn, case))
        except Exception as exc:  # expected post-lock expiry rejection
            errors.append(exc)
        finally:
            conn.close()

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    assert worker_started.wait(timeout=2)
    time.sleep(1.2)
    blocker.commit()
    blocker.close()
    worker.join(timeout=5)

    assert not worker.is_alive(), "identity apply remained blocked after scope release"
    assert results == []
    assert len(errors) == 1
    assert "stale" in str(errors[0]).lower() or "lease expired" in str(errors[0]).lower()
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT nt_position_id, identity_revision FROM live_trades "
            "WHERE nt_position_id = %s",
            (case["current_position_id"],),
        )
        assert cur.fetchone() == (case["current_position_id"], 1)
        cur.execute(
            "SELECT lifecycle_state FROM reconciliation_identity_repairs WHERE id = %s",
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == "needs_decision"


def test_concurrent_apply_converges_on_one_commit_and_one_replay(pg_conn) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    case = _prepare_apply_case(pg_conn)
    barrier = threading.Barrier(2)
    results: list[dict[str, object]] = []
    errors: list[Exception] = []

    def _run() -> None:
        conn = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
        conn.autocommit = True
        try:
            barrier.wait(timeout=5)
            results.append(_apply_case(conn, case))
        except Exception as exc:  # pragma: no cover - asserted below
            errors.append(exc)
        finally:
            conn.close()

    workers = [threading.Thread(target=_run, daemon=True) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
        assert not worker.is_alive(), "concurrent apply did not finish"

    assert errors == []
    assert len(results) == 2
    assert results[0] == results[1]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT nt_position_id, identity_revision FROM live_trades WHERE id = %s",
            (results[0]["journal_trade_id"],),
        )
        assert cur.fetchone() == (case["proposed_position_id"], 2)
        cur.execute(
            """
            SELECT count(*)
              FROM reconciliation_identity_repair_audit
             WHERE repair_id = %s
               AND event_type = 'identity_rebind_committed'
            """,
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == 1


def test_committed_result_replays_after_database_reconnect(pg_conn) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    case = _prepare_apply_case(pg_conn)
    first = _apply_case(pg_conn, case)

    reconnected = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
    reconnected.autocommit = True
    try:
        assert _apply_case(reconnected, case) == first
    finally:
        reconnected.close()


def test_verified_repair_finalizes_once_and_replays_exactly_after_reconnect(pg_conn) -> None:
    """The post-commit verifier owns one durable, exact terminal decision."""
    psycopg2 = pytest.importorskip("psycopg2")
    case = _prepare_apply_case(pg_conn)
    _apply_case(pg_conn, case)

    verification_lease = uuid.uuid4().hex
    claim = _claim_verification(
        pg_conn,
        case["command_id"],
        verification_lease,
        30,
    )
    assert claim["verification_attempt"] == 1
    assert claim["lease_id"] == verification_lease

    receipt = _verified_receipt(case)
    first = _finalize_verified_verification(
        pg_conn,
        command_id=case["command_id"],
        lease_id=verification_lease,
        verification_attempt=claim["verification_attempt"],
        receipt=receipt,
    )
    assert first["lifecycle_state"] == "operator_repaired"
    assert first["verification_state"] == "verified"

    reconnected = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
    reconnected.autocommit = True
    try:
        assert _finalize_verified_verification(
            reconnected,
            command_id=case["command_id"],
            lease_id=verification_lease,
            verification_attempt=claim["verification_attempt"],
            receipt=receipt,
        ) == first
    finally:
        reconnected.close()

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT lifecycle_state FROM reconciliation_identity_repairs WHERE id = %s",
            (case["repair_id"],),
        )
        assert cur.fetchone()[0] == "operator_repaired"
        cur.execute(
            """
            SELECT status, lifecycle_state, identity_repair_verification_state
              FROM nui_commands
             WHERE id = %s
            """,
            (case["command_id"],),
        )
        assert cur.fetchone() == ("done", "completed", "verified")
        cur.execute(
            """
            SELECT event_type, count(*)
              FROM reconciliation_identity_repair_audit
             WHERE repair_id = %s
               AND event_type IN ('identity_rebind_committed', 'verification_verified')
             GROUP BY event_type
             ORDER BY event_type
            """,
            (case["repair_id"],),
        )
        assert cur.fetchall() == [
            ("identity_rebind_committed", 1),
            ("verification_verified", 1),
        ]


def test_expired_verification_lease_is_reclaimed_and_old_finalizer_is_rejected(pg_conn) -> None:
    """A reclaimed verification keeps its durable command/outbox linkage intact."""
    psycopg2 = pytest.importorskip("psycopg2")
    case = _prepare_apply_case(pg_conn)
    _apply_case(pg_conn, case)
    old_lease = uuid.uuid4().hex
    first_claim = _claim_verification(pg_conn, case["command_id"], old_lease, 0.05)

    # The retry scheduler normally waits before retrying.  Move only the
    # disposable row's retry eligibility into the past so this test exercises
    # lease reclamation without sleeping through the production backoff.
    with pg_conn.cursor() as cur:
        cur.execute(
            "ALTER TABLE nui_commands DISABLE TRIGGER "
            "trg_nui_commands_00_identity_repair_owner",
        )
        cur.execute(
            """
            UPDATE nui_commands
               SET identity_repair_verification_next_attempt_ts =
                   extract(epoch FROM clock_timestamp()) - 1
             WHERE id = %s
            """,
            (case["command_id"],),
        )
        cur.execute(
            "ALTER TABLE nui_commands ENABLE TRIGGER "
            "trg_nui_commands_00_identity_repair_owner",
        )
    time.sleep(0.1)

    replacement_lease = uuid.uuid4().hex
    replacement_claim = _claim_verification(
        pg_conn,
        case["command_id"],
        replacement_lease,
        30,
    )
    assert replacement_claim["verification_attempt"] == 2
    assert replacement_claim["lease_id"] == replacement_lease

    with pytest.raises(psycopg2.Error, match="lease or scope changed"):
        _finalize_verified_verification(
            pg_conn,
            command_id=case["command_id"],
            lease_id=old_lease,
            verification_attempt=first_claim["verification_attempt"],
            receipt=_verified_receipt(case),
        )

    reconnected = psycopg2.connect(_connection_dsn(pg_conn), connect_timeout=10)
    reconnected.autocommit = True
    try:
        with reconnected.cursor() as cur:
            cur.execute(
                """
                SELECT status, lifecycle_state, identity_repair_id,
                       identity_repair_version, identity_repair_verification_state,
                       identity_repair_verification_lease_id,
                       identity_repair_verification_attempts
                  FROM nui_commands
                 WHERE id = %s
                """,
                (case["command_id"],),
            )
            assert cur.fetchone() == (
                "done", "completed", case["repair_id"], 1, "claimed",
                replacement_lease, 2,
            )
            cur.execute(
                """
                SELECT lifecycle_state
                  FROM reconciliation_identity_repairs
                 WHERE id = %s
                """,
                (case["repair_id"],),
            )
            assert cur.fetchone()[0] == "pending_verification"
            cur.execute(
                """
                SELECT count(*)
                  FROM nui_commands
                 WHERE command = 'rebind_position_identity'
                   AND identity_repair_id = %s
                """,
                (case["repair_id"],),
            )
            assert cur.fetchone()[0] == 1
    finally:
        reconnected.close()


def test_identity_repair_manager_login_is_limited_to_read_model_and_versioned_intent(pg_conn) -> None:
    """The provisioned manager principal gets no ambient table or executor access."""
    psycopg2 = pytest.importorskip("psycopg2")
    repair_id = _insert_candidate(pg_conn)
    password = "manager-login-gate-password"
    with pg_conn.cursor() as cur:
        cur.execute("ALTER ROLE identity_repair_manager LOGIN PASSWORD %s", (password,))

    manager = psycopg2.connect(
        host=pg_conn.info.host,
        port=pg_conn.info.port,
        dbname=pg_conn.info.dbname,
        user="identity_repair_manager",
        password=password,
        connect_timeout=10,
    )
    manager.autocommit = True
    try:
        with manager.cursor() as cur:
            cur.execute(
                "SELECT read_reconciliation_identity_repair_model(%s, 10, 0)",
                (repair_id,),
            )
            model = cur.fetchone()[0]
            assert model["contract_version"] == 1
            assert model["auto_enqueue_enabled"] is False
            assert model["repair"]["repair_id"] == repair_id
            assert model["command"] is None

            for protected_relation in (
                "reconciliation_identity_repairs",
                "reconciliation_identity_repair_audit",
                "live_trades",
                "nui_commands",
            ):
                with pytest.raises(psycopg2.Error, match="permission denied"):
                    cur.execute(f"SELECT count(*) FROM {protected_relation}")

            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute(
                    "SELECT claim_reconciliation_identity_repair_command(1, 'forged', 30)",
                )

            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            command_id = cur.fetchone()[0]
            assert isinstance(command_id, int) and command_id > 0
    finally:
        manager.close()
        with pg_conn.cursor() as cur:
            cur.execute("ALTER ROLE identity_repair_manager NOLOGIN PASSWORD NULL")


def test_rollback_refuses_repaired_candidate_without_verified_terminal_audit(pg_conn) -> None:
    """Rollback must not discard a rebind commit whose verification proof is absent."""
    case = _prepare_apply_case(pg_conn)
    _apply_case(pg_conn, case)
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET lifecycle_state = 'operator_repaired'
             WHERE id = %s
            """,
            (case["repair_id"],),
        )

    with pytest.raises(Exception, match="repaired candidate audit chain is incomplete or ambiguous"):
        with pg_conn.cursor() as cur:
            cur.execute(
                (INIT_DIR.parent / "rollback" / "58_reconciliation_identity_repair.rollback.sql").read_text(),
            )
    with pg_conn.cursor() as cur:
        cur.execute("ROLLBACK")


def test_rollback_accepts_fully_verified_operator_repair_audit_chain(pg_conn) -> None:
    """A real committed-and-verified terminal chain remains rollback-safe."""
    case = _prepare_apply_case(pg_conn)
    _apply_case(pg_conn, case)
    claim = _claim_verification(pg_conn, case["command_id"], uuid.uuid4().hex, 30)
    result = _finalize_verified_verification(
        pg_conn,
        command_id=case["command_id"],
        lease_id=claim["lease_id"],
        verification_attempt=claim["verification_attempt"],
        receipt=_verified_receipt(case),
    )
    assert result["lifecycle_state"] == "operator_repaired"

    with pg_conn.cursor() as cur:
        cur.execute(
            (INIT_DIR.parent / "rollback" / "58_reconciliation_identity_repair.rollback.sql").read_text(),
        )
        cur.execute("SELECT to_regclass('reconciliation_identity_repairs')")
        assert cur.fetchone()[0] is None


def test_rollback_refuses_legacy_open_scope_collision_then_succeeds(pg_conn) -> None:
    first_id = _insert_live_trade(
        pg_conn,
        account_id="acct-a",
        current_position_id="position-a",
        opening_order_id="O-20261015-000001-NT-S8-1",
    )
    second_id = _insert_live_trade(
        pg_conn,
        account_id="acct-b",
        current_position_id="position-b",
        opening_order_id="O-20261015-000002-NT-S8-2",
    )
    rollback_sql = (
        INIT_DIR.parent / "rollback" / "58_reconciliation_identity_repair.rollback.sql"
    ).read_text()

    with pytest.raises(Exception, match="legacy open-trade uniqueness would collide"):
        with pg_conn.cursor() as cur:
            cur.execute(rollback_sql)
    # The rollback artifact owns an explicit transaction, so clear its aborted
    # transaction with SQL even though the fixture connection is autocommit.
    with pg_conn.cursor() as cur:
        cur.execute("ROLLBACK")

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE live_trades SET status = 'closed' WHERE id = %s", (second_id,))
        assert cur.rowcount == 1
        cur.execute(rollback_sql)
        cur.execute("SELECT to_regclass('reconciliation_identity_repairs')")
        assert cur.fetchone()[0] is None
        cur.execute("SELECT status FROM live_trades WHERE id IN (%s, %s) ORDER BY id", (first_id, second_id))
        assert cur.fetchall() == [("open",), ("closed",)]


def test_recurrence_material_version_and_rollback_replay(pg_conn) -> None:
    repair_id = _insert_candidate(pg_conn)
    assert _candidate_state(pg_conn, repair_id) == (1, 1, 1, "fingerprint-1", "hash-1", "reported-1")

    # Fresh receipt, unchanged material proof: exactly one recurrence increment,
    # never a candidate-version change.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET readiness_evidence_received_at = '2026-10-07T00:01:00Z',
                   readiness_receipt = '{"request_id":"fixture-2"}',
                   observation_sequence = 2,
                   occurrence_count = 2,
                   last_seen_at = '2026-10-07T00:01:00Z'
             WHERE id = %s
            """,
            (repair_id,),
        )
    assert _candidate_state(pg_conn, repair_id) == (1, 2, 2, "fingerprint-1", "hash-1", "reported-1")

    # Changed immutable ownership proof needs a new current fingerprint/snapshot
    # and exactly one material version step, alongside one new receipt.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET reported_position_id = 'reported-2',
                   readiness_evidence_received_at = '2026-10-07T00:02:00Z',
                   readiness_receipt = '{"request_id":"fixture-3"}',
                   evidence_snapshot = '{"reported_position_id":"reported-2"}',
                   evidence_snapshot_hash = 'hash-2',
                   candidate_fingerprint = 'fingerprint-2',
                   candidate_version = 2,
                   observation_sequence = 3,
                   occurrence_count = 3,
                   last_seen_at = '2026-10-07T00:02:00Z'
             WHERE id = %s
            """,
            (repair_id,),
        )
    assert _candidate_state(pg_conn, repair_id) == (2, 3, 3, "fingerprint-2", "hash-2", "reported-2")

    # No stale identity may accompany a changed position.  This protects
    # candidate+version command idempotency from being bypassed.
    with pytest.raises(Exception):
        with pg_conn.cursor() as cur:
            cur.execute(
                """
                UPDATE reconciliation_identity_repairs
                   SET reported_position_id = 'reported-3', candidate_version = 3
                 WHERE id = %s
                """,
                (repair_id,),
            )

    # Candidate must be terminal before fail-closed rollback can remove the
    # ledger.  The script is run as a whole, which also proves drop ordering.
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE reconciliation_identity_repairs
               SET lifecycle_state = 'resolved_without_rebind'
             WHERE id = %s
            """,
            (repair_id,),
        )
        cur.execute(
            (INIT_DIR.parent / "rollback" / "58_reconciliation_identity_repair.rollback.sql").read_text()
        )
        cur.execute("SELECT to_regclass('reconciliation_identity_repairs')")
        assert cur.fetchone()[0] is None
        cur.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'enforce_reconciliation_identity_repair_predecessor'"
        )
        assert cur.fetchone()[0] == 0


def test_terminal_transition_serializes_null_predecessor_successor_insert(pg_conn) -> None:
    """A successor cannot observe a scope before its prior row is terminal.

    This reproduces the dangerous interleaving directly with two PostgreSQL
    connections.  The terminal update holds the exact scope lock until commit;
    a concurrent NULL-predecessor insert must then re-read the committed scope
    and be rejected, rather than slipping through after the active partial key
    releases.
    """
    psycopg2 = pytest.importorskip("psycopg2")
    connection_dsn = (
        f"postgresql://{_USER}:{_PW}@{pg_conn.info.host}:"
        f"{pg_conn.info.port}/{pg_conn.info.dbname}"
    )
    repair_id = _insert_candidate(pg_conn)
    terminal_conn = psycopg2.connect(connection_dsn, connect_timeout=10)
    terminal_conn.autocommit = False
    result: dict[str, object] = {}
    started = threading.Event()
    finished = threading.Event()

    def _insert_without_predecessor() -> None:
        successor_conn = psycopg2.connect(connection_dsn, connect_timeout=10)
        successor_conn.autocommit = False
        try:
            with successor_conn.cursor() as cur:
                started.set()
                cur.execute(
                    """
                    INSERT INTO reconciliation_identity_repairs (
                        manager_strategy_id, nt_strategy_id, venue, account_id,
                        position_mode, readiness_client_id, cache_position_id,
                        cache_opening_client_order_id, reported_position_id,
                        cache_instrument_id, cache_direction, cache_quantity,
                        reported_quantity, reported_position_side,
                        cache_entry_price, reported_entry_price,
                        readiness_evidence_received_at,
                        journal_trade_id, journal_cache_position_id,
                        journal_declared_position_mode, journal_position_mode_source,
                        journal_opening_client_order_id, journal_opening_venue_order_id,
                        journal_direction, journal_quantity, journal_entry_price,
                        journal_identity_revision,
                        evidence_snapshot, evidence_snapshot_hash, candidate_fingerprint,
                        readiness_receipt,
                        first_evidence_snapshot, first_evidence_snapshot_hash,
                        first_candidate_fingerprint, first_readiness_receipt,
                        first_evidence_received_at,
                        evidence_checks, scope_complete, automated_decision,
                        decision_reason_codes, lifecycle_state
                    ) SELECT
                        manager_strategy_id, nt_strategy_id, venue, account_id,
                        position_mode, readiness_client_id, cache_position_id,
                        cache_opening_client_order_id, reported_position_id,
                        cache_instrument_id, cache_direction, cache_quantity,
                        reported_quantity, reported_position_side,
                        cache_entry_price, reported_entry_price,
                        '2026-10-07T00:01:00Z',
                        journal_trade_id, journal_cache_position_id,
                        journal_declared_position_mode, journal_position_mode_source,
                        journal_opening_client_order_id, journal_opening_venue_order_id,
                        journal_direction, journal_quantity, journal_entry_price,
                        journal_identity_revision,
                        '{"reported_position_id":"reported-2"}', 'hash-2', 'fingerprint-2',
                        '{"request_id":"fixture-2"}',
                        '{"reported_position_id":"reported-2"}', 'hash-2', 'fingerprint-2',
                        '{"request_id":"fixture-2"}',
                        '2026-10-07T00:01:00Z', evidence_checks, scope_complete,
                        automated_decision, decision_reason_codes, 'detected'
                      FROM reconciliation_identity_repairs
                     WHERE id = %s
                    """,
                    (repair_id,),
                )
                successor_conn.commit()
                result["outcome"] = "unexpectedly_inserted"
        except Exception as exc:  # expected integrity rejection after re-read
            successor_conn.rollback()
            result["error"] = exc
        finally:
            successor_conn.close()
            finished.set()

    try:
        with terminal_conn.cursor() as cur:
            cur.execute(
                """
                SELECT transition_reconciliation_identity_repair_lifecycle(
                    %s, 1, 'needs_decision', 'resolved_without_rebind',
                    'operator:alice'
                )
                """,
                (repair_id,),
            )

        worker = threading.Thread(target=_insert_without_predecessor, daemon=True)
        worker.start()
        assert started.wait(timeout=2), "concurrent insert did not start"
        # It must be blocked by the terminal transition's scope serialization,
        # rather than checking predecessor state before the transition commits.
        assert not finished.wait(timeout=0.25)
        terminal_conn.commit()
        assert finished.wait(timeout=5), "concurrent insert did not finish"
        worker.join(timeout=1)
        assert "error" in result
        assert "unexpectedly_inserted" not in result
    finally:
        terminal_conn.rollback()
        terminal_conn.close()


def test_manager_intent_cannot_disposition_an_active_repair_command(pg_conn) -> None:
    repair_id = _insert_candidate(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SET ROLE identity_repair_intent")
        try:
            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            command_id = cur.fetchone()[0]
            with pytest.raises(
                Exception,
                match="permission denied",
            ):
                cur.execute(
                    """
                    SELECT transition_reconciliation_identity_repair_lifecycle(
                        %s, 1, 'needs_decision', 'superseded', 'operator:alice'
                    )
                    """,
                    (repair_id,),
                )
        finally:
            cur.execute("RESET ROLE")

        cur.execute(
            "SELECT lifecycle_state FROM reconciliation_identity_repairs WHERE id = %s",
            (repair_id,),
        )
        assert cur.fetchone()[0] == "needs_decision"
        cur.execute(
            "SELECT status, lifecycle_state FROM nui_commands WHERE id = %s",
            (command_id,),
        )
        assert cur.fetchone() == ("pending", "queued")


def test_concurrent_command_creation_blocks_owner_disposition(pg_conn) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    connection_dsn = (
        f"postgresql://{_USER}:{_PW}@{pg_conn.info.host}:"
        f"{pg_conn.info.port}/{pg_conn.info.dbname}"
    )
    repair_id = _insert_candidate(pg_conn)
    creator = psycopg2.connect(connection_dsn, connect_timeout=10)
    creator.autocommit = False
    result: dict[str, object] = {}
    started = threading.Event()
    finished = threading.Event()

    def _dispose_candidate() -> None:
        manager = psycopg2.connect(connection_dsn, connect_timeout=10)
        manager.autocommit = False
        try:
            with manager.cursor() as cur:
                started.set()
                cur.execute(
                    """
                    SELECT transition_reconciliation_identity_repair_lifecycle(
                        %s, 1, 'needs_decision', 'superseded', 'operator:bob'
                    )
                    """,
                    (repair_id,),
                )
            manager.commit()
            result["outcome"] = "unexpectedly_disposed"
        except Exception as exc:
            manager.rollback()
            result["error"] = exc
        finally:
            manager.close()
            finished.set()

    try:
        with creator.cursor() as cur:
            cur.execute("SET ROLE identity_repair_intent")
            cur.execute(
                "SELECT create_reconciliation_identity_repair_command(%s, 1, %s)",
                (repair_id, "operator:alice"),
            )
            command_id = cur.fetchone()[0]

        worker = threading.Thread(target=_dispose_candidate, daemon=True)
        worker.start()
        assert started.wait(timeout=2), "concurrent disposition did not start"
        assert not finished.wait(timeout=0.25)
        creator.commit()
        assert finished.wait(timeout=5), "concurrent disposition did not finish"
        worker.join(timeout=1)
        assert "error" in result
        assert "active reconciliation identity-repair command" in str(result["error"])
        assert "unexpectedly_disposed" not in result

        with pg_conn.cursor() as cur:
            cur.execute(
                "SELECT lifecycle_state FROM reconciliation_identity_repairs WHERE id = %s",
                (repair_id,),
            )
            assert cur.fetchone()[0] == "needs_decision"
            cur.execute("SELECT status FROM nui_commands WHERE id = %s", (command_id,))
            assert cur.fetchone()[0] == "pending"
    finally:
        creator.rollback()
        creator.close()
