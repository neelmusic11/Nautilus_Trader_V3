from __future__ import annotations

from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from tests.accounting.test_012_accounting_journal import (
    _capital_policy_metadata,
    _pool_epoch,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]


def _ledger():
    path = ROOT / "ops/accounting-coordinator/ledger.py"
    spec = importlib.util.spec_from_file_location("phase3_reset_ledger", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _config_hash(version: int, allocations: list[dict[str, str]]) -> str:
    payload = {
        "allocation_version": version,
        "allocations": sorted(allocations, key=lambda row: row["strategy_id"]),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _fixed_config_hash(version: int, targets: list[dict[str, str]]) -> str:
    payload = {
        "capital_version": version,
        "targets": sorted(targets, key=lambda row: row["strategy_id"]),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def test_opening_allocation_plan_truncates_strategies_and_keeps_exact_house_residual():
    ledger = _ledger()
    plan = ledger.opening_allocation_plan(
        Decimal("421.123456789012345678"),
        (("S3", Decimal("33.333333")), ("S8", Decimal("16.666667"))),
    )

    assert [(row.strategy_id, row.opening_amount) for row in plan.allocations] == [
        ("S3", Decimal("140.374")),
        ("S8", Decimal("70.187")),
    ]
    assert plan.allocation_total_pct == Decimal("50.000000")
    assert plan.house_reserve + sum(
        (row.opening_amount + row.rounding_residual for row in plan.allocations),
        Decimal("0"),
    ) == Decimal("421.123456789012345678")
    assert all(
        row.opening_amount.as_tuple().exponent >= -3 for row in plan.allocations
    )


@pytest.mark.parametrize(
    "allocations,match",
    [
        ((), "required"),
        ((("S3", Decimal("10")), ("S3", Decimal("20"))), "duplicate"),
        ((("S3", Decimal("-0.001")),), "negative"),
        ((("S3", Decimal("60")), ("S8", Decimal("40.000001"))), "100"),
    ],
)
def test_opening_allocation_plan_rejects_missing_duplicate_negative_and_overallocated(
    allocations, match,
):
    with pytest.raises(ValueError, match=match):
        _ledger().opening_allocation_plan(Decimal("100"), allocations)


def test_revision_014_installs_only_allocation_bound_reset_and_restores_legacy_grant():
    source = (ROOT / "alembic/versions/014_extend_strategy_accounting.py").read_text()
    compact = " ".join(source.lower().split())
    legacy = (
        "public.activate_accounting_reset( uuid,text,text,text,text,timestamptz,"
        "timestamptz,text,text,numeric,text, numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb )"
    )
    assert "allocation-bound clean reset" in compact
    assert "p_allocation_version bigint" in compact
    assert "p_allocation_config_hash text" in compact
    assert "p_allocations jsonb" in compact
    assert "house/reserve" in compact
    assert "house/rounding" in compact
    assert "strategy_capital_allocations" in compact
    assert "accounting_reset_succeeded" in compact
    assert "entry_authorization_enabled', false" in compact
    assert f"revoke execute on function {legacy}" in compact
    assert f"grant execute on function {legacy}" in compact.split("def downgrade()", 1)[1]


def test_fixed_capital_target_vector_is_canonical_and_sorted():
    from nui.manager.accounting_admin import canonical_capital_target_vector

    rows = [
        {"strategy_id": "S3", "target_realized_wallet": "30.000"},
        {"strategy_id": "S8", "target_realized_wallet": "20.000"},
    ]
    first = canonical_capital_target_vector(capital_version=1, targets=rows)
    assert first["capital_version"] == 1
    assert len(first["capital_hash"]) == 64
    assert first["targets"] == rows
    with pytest.raises(ValueError, match="canonical strategy order"):
        canonical_capital_target_vector(capital_version=1, targets=list(reversed(rows)))


def test_fixed_capital_target_vector_rejects_aliases_and_invalid_version():
    from nui.manager.accounting_admin import canonical_capital_target_vector

    with pytest.raises(ValueError, match="three-decimal"):
        canonical_capital_target_vector(
            capital_version=1,
            targets=[{"strategy_id": "S3", "target_realized_wallet": "10.0"}],
        )
    with pytest.raises(ValueError, match="ASCII"):
        canonical_capital_target_vector(
            capital_version=1,
            targets=[{"strategy_id": "策略-α", "target_realized_wallet": "10.000"}],
        )
    with pytest.raises(ValueError, match="capital_version"):
        canonical_capital_target_vector(
            capital_version=9223372036854775808,
            targets=[{"strategy_id": "S3", "target_realized_wallet": "10.000"}],
        )


@pytest.mark.parametrize(
    "suffix,allocations,hash_allocations",
    [
        (
            "decimal-alias",
            [{"strategy_id": "S3", "allocation_pct": "10.0"}],
            None,
        ),
        (
            "unicode-id",
            [{"strategy_id": "策略-α", "allocation_pct": "10"}],
            None,
        ),
        (
            "numeric-pct",
            [{"strategy_id": "S3", "allocation_pct": 10}],
            [{"strategy_id": "S3", "allocation_pct": "10"}],
        ),
        (
            "numeric-id",
            [{"strategy_id": 3, "allocation_pct": "10"}],
            [{"strategy_id": "3", "allocation_pct": "10"}],
        ),
        (
            "boolean-id",
            [{"strategy_id": True, "allocation_pct": "10"}],
            [{"strategy_id": "true", "allocation_pct": "10"}],
        ),
    ],
)
def test_live_reset_rejects_noncanonical_sql_allocation_aliases(
    accounting_journal_pg, suffix, allocations, hash_allocations,  # noqa: F811
):
    _, connection = accounting_journal_pg
    config_hash = _config_hash(1, hash_allocations or allocations)
    source_hash = "7" * 64
    with connection.cursor() as cursor:
        pool_key = f"canonical-reset-{suffix}"
        credential = f"acct-{pool_key}"
        pool_id, old_epoch = _pool_epoch(cursor, pool_key)
        audit = {
            "risk_timezone": "Asia/Dubai", "allocation_version": 1,
            "allocation_config_hash": config_hash, "allocations": allocations,
        }
        source_payload = {
            "credential_fingerprint": credential, "venue": "BINANCE",
            "account_uid": 991, "binance_environment": "demo",
            "account_evidence": {
                "wallet_balance": "100", "raw_payload_hash": "8" * 64,
            },
            "signed_balances": [], "symbol_universe": None,
        }
        activation_sql = (
            "SELECT public.activate_accounting_reset("
            "%s,'operator-a','canonical-token',%s,%s,clock_timestamp(),"
            "clock_timestamp(),'single_asset','hedge',100,'USDT',NULL,NULL,"
            "'[]'::jsonb,'[]'::jsonb,'null'::jsonb,%s::jsonb,%s::jsonb,"
            "1,%s,%s::jsonb)"
        )
        activation_params = (
            None, source_hash, credential,
            json.dumps(source_payload), json.dumps(audit), config_hash,
            json.dumps(allocations),
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cursor.execute(
            "SELECT public.create_accounting_reset_preview("
            "%s,'canonical-payload',%s,'operator-a','canonical-token',"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, source_hash, json.dumps(audit)),
        )
        preview_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'canonical-payload',%s,'operator-a','canonical-token','{}'::jsonb)",
            (preview_id, source_hash),
        )
        assert cursor.fetchone()[0] is True
        activation_params = (preview_id, *activation_params[1:])
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log WHERE source='accounting_manager' "
            "AND actor='operator-a'",
        )
        audit_count = cursor.fetchone()[0]
        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(
            Exception, match="permission denied for function activate_accounting_reset",
        ) as denied:
            cursor.execute(activation_sql, activation_params)
        assert getattr(denied.value, "pgcode", None) == "42501"
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_owner")
        with pytest.raises(Exception, match="not canonical") as raised:
            cursor.execute(activation_sql, activation_params)
        assert getattr(raised.value, "pgcode", None) == "23514"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cursor.fetchone() == ("EXECUTING",)
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log WHERE source='accounting_manager' "
            "AND actor='operator-a'",
        )
        assert cursor.fetchone()[0] == audit_count
        cursor.execute(
            "SELECT id,state FROM accounting_epochs WHERE pool_id=%s", (pool_id,),
        )
        assert cursor.fetchall() == [(old_epoch, "RECONSTRUCTING")]


def test_live_allocation_reset_rolls_back_each_insert_boundary_then_retries_once(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    targets = [
        {"strategy_id": "S3", "target_realized_wallet": "140.374"},
        {"strategy_id": "S8", "target_realized_wallet": "70.187"},
    ]
    config_hash = _fixed_config_hash(7, targets)
    source_hash = "a" * 64
    token_hash = "b" * 64
    payload_hash = "c" * 64
    baseline = Decimal("421.123456789012345678")
    with connection.cursor() as cursor:
        pool_key = "atomic-allocation-reset"
        pool_id, old_epoch = _pool_epoch(cursor, pool_key)
        for strategy_id in ("S3", "S8"):
            _capital_policy_metadata(cursor, strategy_id, pool_key)
        credential = f"acct-{pool_key}"
        cursor.execute("""
CREATE OR REPLACE FUNCTION public.test_fail_reset_allocation_ordinal()
RETURNS trigger LANGUAGE plpgsql AS $function$
DECLARE requested integer;
DECLARE inserted integer;
BEGIN
    requested := NULLIF(current_setting('test.fail_allocation_ordinal',true),'')::integer;
    SELECT count(*) INTO inserted FROM public.strategy_capital_allocations
     WHERE epoch_id=NEW.epoch_id AND activation_state='ACTIVE';
    IF requested IS NOT NULL AND requested > 0 AND inserted=requested THEN
        RAISE EXCEPTION 'injected allocation insert failure %',requested;
    END IF;
    RETURN NEW;
END
$function$;
CREATE TRIGGER zz_test_fail_reset_allocation_ordinal
AFTER INSERT ON public.strategy_capital_allocations
FOR EACH ROW EXECUTE FUNCTION public.test_fail_reset_allocation_ordinal();
CREATE OR REPLACE FUNCTION public.test_fail_reset_success_audit()
RETURNS trigger LANGUAGE plpgsql AS $function$
BEGIN
    IF NEW.action='accounting_reset_succeeded'
       AND current_setting('test.fail_reset_success_audit',true)='on' THEN
        RAISE EXCEPTION 'injected reset success audit failure';
    END IF;
    RETURN NEW;
END
$function$;
CREATE TRIGGER zz_test_fail_reset_success_audit
BEFORE INSERT ON public.nui_audit_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_reset_success_audit();
""")
        audit = {
            "reason": "atomic allocation reset",
            "risk_timezone": "Asia/Dubai",
            "capital_version": 7,
            "capital_hash": config_hash,
            "targets": targets,
        }
        source_payload = {
            "credential_fingerprint": credential,
            "venue": "BINANCE",
            "account_uid": 777,
            "binance_environment": "demo",
            "account_evidence": {
                "wallet_balance": format(baseline, "f"),
                "raw_payload_hash": "d" * 64,
            },
            "signed_balances": [],
            "symbol_universe": None,
        }
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cursor.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,%s,%s,'operator-a',%s,clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, payload_hash, source_hash, token_hash, json.dumps(audit)),
        )
        preview_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,%s,%s,'operator-a',%s,'{}'::jsonb)",
            (preview_id, payload_hash, source_hash, token_hash),
        )
        assert cursor.fetchone()[0] is True

        activation_sql = (
            "SELECT public.activate_fixed_accounting_reset("
            "%s,'operator-a',%s,%s,%s,clock_timestamp(),clock_timestamp(),"
            "'single_asset','hedge',%s,'USDT',NULL,NULL,'[]'::jsonb,'[]'::jsonb,"
            "'null'::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb)"
        )
        activation_params = (
            preview_id, token_hash, source_hash, credential, baseline,
            json.dumps(source_payload), json.dumps(audit), 7, config_hash,
            json.dumps(targets),
        )
        stale_hash = _fixed_config_hash(8, targets)
        stale_audit = {**audit, "capital_version": 8, "capital_hash": stale_hash}
        stale_params = (
            preview_id, token_hash, source_hash, credential, baseline,
            json.dumps(source_payload), json.dumps(stale_audit), 8, stale_hash,
            json.dumps(targets),
        )
        with pytest.raises(Exception, match="preview authority"):
            cursor.execute(activation_sql, stale_params)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO nui_audit_log(source,actor,action,payload,result,detail) "
            "VALUES('accounting_manager','operator-a','accounting_reset_previewed',"
            "%s,'previewed',%s)",
            (json.dumps(stale_audit), str(preview_id)),
        )
        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="preview authority"):
            cursor.execute(activation_sql, stale_params)
        for ordinal in range(1, len(targets) + 1):
            cursor.execute(
                "SELECT set_config('test.fail_allocation_ordinal',%s,false)",
                (str(ordinal),),
            )
            with pytest.raises(Exception, match=f"insert failure {ordinal}"):
                cursor.execute(activation_sql, activation_params)
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT id,state FROM accounting_epochs WHERE pool_id=%s",
                (pool_id,),
            )
            assert cursor.fetchall() == [(old_epoch, "RECONSTRUCTING")]
            cursor.execute(
                "SELECT count(*) FROM strategy_capital_allocations WHERE pool_id=%s",
                (pool_id,),
            )
            assert cursor.fetchone()[0] == 0
            cursor.execute("SET ROLE accounting_manager")

        cursor.execute(
            "SELECT set_config('test.fail_allocation_ordinal','0',false)"
        )
        cursor.execute(
            "SELECT set_config('test.fail_reset_success_audit','on',false)"
        )
        with pytest.raises(Exception, match="success audit failure"):
            cursor.execute(activation_sql, activation_params)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT id,state FROM accounting_epochs WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchall() == [(old_epoch, "RECONSTRUCTING")]
        cursor.execute(
            "SELECT count(*) FROM strategy_capital_allocations WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone()[0] == 0
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT set_config('test.fail_reset_success_audit','off',false)"
        )
        cursor.execute(activation_sql, activation_params)
        result = cursor.fetchone()[0]
        assert result["state"] == "ACTIVE"
        assert result["entry_authorization_enabled"] is False
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*),min(allocation_config_hash),count(allocation_pct) "
            "FROM strategy_capital_allocations WHERE epoch_id=%s",
            (result["epoch_id"],),
        )
        assert cursor.fetchone() == (2, config_hash, 0)
        cursor.execute(
            "SELECT allocation_config_hash,tie_out_evidence->>'capital_version' "
            "FROM accounting_epochs WHERE id=%s",
            (result["epoch_id"],),
        )
        assert cursor.fetchone() == (config_hash, "7")
        cursor.execute(
            "SELECT account_scope,account_key,sum(amount)::text "
            "FROM accounting_postings WHERE epoch_id=%s AND asset='USDT' "
            "GROUP BY account_scope,account_key ORDER BY account_scope,account_key",
            (result["epoch_id"],),
        )
        balances = {(scope, key): Decimal(amount) for scope, key, amount in cursor.fetchall()}
        assert balances[("HOUSE", "HOUSE/UNATTRIBUTED")] == 0
        assert sum(balances.values(), Decimal("0")) == baseline
        assert balances[("HOUSE", "HOUSE/RESERVE")] > 0
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log "
            "WHERE action='accounting_reset_succeeded' AND detail=%s",
            (result["epoch_id"],),
        )
        assert cursor.fetchone()[0] == 1


@pytest.mark.parametrize(
    "execution_reason",
    ["different reason", None, "", " "],
    ids=["different", "null", "empty", "blank"],
)
def test_live_fixed_reset_binds_execution_reason_to_preview(
    accounting_journal_pg, execution_reason,  # noqa: F811
):
    _, connection = accounting_journal_pg
    targets = [{"strategy_id": "S3", "target_realized_wallet": "10.000"}]
    config_hash = _fixed_config_hash(1, targets)
    source_hash = "e" * 64
    token_hash = "f" * 64
    baseline = Decimal("100")
    suffix = "null" if execution_reason is None else hashlib.sha256(
        execution_reason.encode(),
    ).hexdigest()[:8]
    with connection.cursor() as cursor:
        pool_key = f"reason-bound-reset-{suffix}"
        pool_id, old_epoch = _pool_epoch(cursor, pool_key)
        _capital_policy_metadata(cursor, "S3", pool_key)
        credential = f"acct-{pool_key}"
        approved_audit = {
            "reason": "approved reason",
            "risk_timezone": "Asia/Dubai",
            "capital_version": 1,
            "capital_hash": config_hash,
            "targets": targets,
        }
        source_payload = {
            "credential_fingerprint": credential,
            "venue": "BINANCE",
            "account_uid": 778,
            "binance_environment": "demo",
            "account_evidence": {
                "wallet_balance": format(baseline, "f"),
                "raw_payload_hash": "9" * 64,
            },
            "signed_balances": [],
            "symbol_universe": None,
        }
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cursor.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,'reason-payload',%s,'operator-a',%s,"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, source_hash, token_hash, json.dumps(approved_audit)),
        )
        preview_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'reason-payload',%s,'operator-a',%s,'{}'::jsonb)",
            (preview_id, source_hash, token_hash),
        )
        assert cursor.fetchone()[0] is True
        activation_sql = (
            "SELECT public.activate_fixed_accounting_reset("
            "%s,'operator-a',%s,%s,%s,clock_timestamp(),clock_timestamp(),"
            "'single_asset','hedge',%s,'USDT',NULL,NULL,'[]'::jsonb,"
            "'[]'::jsonb,'null'::jsonb,%s::jsonb,%s::jsonb,1,%s,%s::jsonb)"
        )
        attempted_audit = {**approved_audit, "reason": execution_reason}
        activation_params = (
            preview_id, token_hash, source_hash, credential, baseline,
            json.dumps(source_payload), json.dumps(attempted_audit),
            config_hash, json.dumps(targets),
        )

        with pytest.raises(Exception, match="reason differs from preview authority") as raised:
            cursor.execute(activation_sql, activation_params)
        assert getattr(raised.value, "pgcode", None) == "40001"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cursor.fetchone() == ("EXECUTING",)
        cursor.execute(
            "SELECT id,state FROM accounting_epochs WHERE pool_id=%s", (pool_id,),
        )
        assert cursor.fetchall() == [(old_epoch, "RECONSTRUCTING")]
        cursor.execute(
            "SELECT count(*) FROM accounting_journal_events event "
            "JOIN accounting_epochs epoch ON epoch.id=event.epoch_id "
            "WHERE epoch.pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone()[0] == 0
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log "
            "WHERE actor='operator-a' AND action='accounting_reset_succeeded'",
        )
        assert cursor.fetchone()[0] == 0

        cursor.execute("SET ROLE accounting_manager")
        exact_params = (
            preview_id, token_hash, source_hash, credential, baseline,
            json.dumps(source_payload), json.dumps(approved_audit),
            config_hash, json.dumps(targets),
        )
        cursor.execute(activation_sql, exact_params)
        result = cursor.fetchone()[0]
        assert result["state"] == "ACTIVE"
        assert result["allocation_basis"] == "FIXED_AMOUNT"


def test_live_spot_allocation_reset_keeps_non_usdt_inventory_in_house(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    targets = [{"strategy_id": "S11", "target_realized_wallet": "75.000"}]
    config_hash = _fixed_config_hash(3, targets)
    source_hash = "4" * 64
    credential = "acct-atomic-spot-reset"
    signed_balances = [
        {"asset": "USDT", "free": "99.5", "locked": "0.5", "total": "100.0"},
        {"asset": "BTC", "free": "0.01", "locked": "0.002", "total": "0.012"},
    ]
    inventory = [{"asset": "BTC", "amount": "0.012"}]
    universe = {
        "complete": True,
        "endpoint": "/api/v3/exchangeInfo",
        "markets": [{
            "symbol": "BTCUSDT", "base_asset": "BTC",
            "quote_asset": "USDT", "status": "TRADING",
        }],
        "provenance_hash": "5" * 64,
        "coverage_required_through": "2026-10-28T00:00:00+00:00",
    }
    source_payload = {
        "credential_fingerprint": credential,
        "venue": "BINANCE",
        "account_uid": 888,
        "binance_environment": "demo",
        "account_evidence": {
            "signed_balances": signed_balances,
            "raw_payload_hash": "6" * 64,
        },
        "signed_balances": signed_balances,
        "symbol_universe": universe,
    }
    audit = {
        "reason": "atomic spot reset",
        "risk_timezone": "Asia/Dubai",
        "capital_version": 3,
        "capital_hash": config_hash,
        "targets": targets,
    }
    with connection.cursor() as cursor:
        pool_id, _ = _pool_epoch(cursor, "atomic-spot-reset", kind="SPOT")
        _capital_policy_metadata(cursor, "S11", "atomic-spot-reset")
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cursor.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,'spot-payload',%s,'operator-a','spot-token',"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, source_hash, json.dumps(audit)),
        )
        preview_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'spot-payload',%s,'operator-a','spot-token','{}'::jsonb)",
            (preview_id, source_hash),
        )
        assert cursor.fetchone()[0] is True
        cursor.execute(
            "SELECT public.activate_fixed_accounting_reset("
            "%s,'operator-a','spot-token',%s,%s,'2026-10-28T00:00:00+00',"
            "clock_timestamp(),'cash',NULL,100.0,'USDT',99.5,0.5,%s::jsonb,%s::jsonb,"
            "%s::jsonb,%s::jsonb,%s::jsonb,3,%s,%s::jsonb)",
            (
                preview_id, source_hash, credential, json.dumps(inventory),
                json.dumps(signed_balances), json.dumps(universe),
                json.dumps(source_payload), json.dumps(audit), config_hash,
                json.dumps(targets),
            ),
        )
        result = cursor.fetchone()[0]
        assert result["entry_authorization_enabled"] is False
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT eligibility_state FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cursor.fetchone()[0] == "INELIGIBLE"
        cursor.execute(
            "SELECT strategy_id,activation_state,opening_allocation::text "
            "FROM strategy_capital_allocations WHERE epoch_id=%s",
            (result["epoch_id"],),
        )
        assert cursor.fetchone() == ("S11", "ACTIVE", "75.000000000000000000")
        cursor.execute(
            "SELECT account_key,asset,sum(amount)::text FROM accounting_postings "
            "WHERE epoch_id=%s AND asset='BTC' GROUP BY account_key,asset "
            "HAVING sum(amount)<>0",
            (result["epoch_id"],),
        )
        assert cursor.fetchall() == [
            ("HOUSE/UNALLOCATED_ASSETS", "BTC", "0.012000000000000000"),
        ]


def test_live_reset_role_can_only_execute_allocation_bound_overload(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    legacy = (
        "public.activate_accounting_reset(uuid,text,text,text,text,timestamp with time zone,"
        "timestamp with time zone,text,text,numeric,text,numeric,numeric,jsonb,jsonb,jsonb,"
        "jsonb,jsonb)"
    )
    allocated = legacy[:-1] + ",bigint,text,jsonb)"
    fixed = allocated.replace(
        "public.activate_accounting_reset", "public.activate_fixed_accounting_reset"
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_function_privilege('accounting_reset_intent',%s,'EXECUTE'),"
            "has_function_privilege('accounting_reset_intent',%s,'EXECUTE'),"
            "has_function_privilege('accounting_reset_intent',%s,'EXECUTE')",
            (legacy, allocated, fixed),
        )
        assert cursor.fetchone() == (False, False, True)
