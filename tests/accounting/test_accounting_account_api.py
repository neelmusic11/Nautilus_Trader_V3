from __future__ import annotations

import importlib
import asyncio
import json
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI


ROOT = Path(__file__).resolve().parents[2]
RELAY_DIR = ROOT / "ops" / "telegram-relay"


def _row(**overrides):
    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    row = {
        "pool_id": "pool-1",
        "pool_key": "binance-demo-futures-usdt",
        "pool_kind": "FUTURES",
        "venue": "BINANCE",
        "asset": "USDT",
        "pool_account_mode": "SINGLE_ASSET",
        "eligibility_state": "ELIGIBLE",
        "ineligibility_reason": None,
        "epoch_id": "epoch-1",
        "epoch_state": "ACTIVE",
        "cutoff_at": now - timedelta(days=5),
        "is_reconstructed": False,
        "reconstruction_method": "SIGNED_BASELINE",
        "snapshot_id": 41,
        "source_endpoint": "/fapi/v2/account",
        "source_event_time": now - timedelta(seconds=4),
        "fetched_at": now - timedelta(seconds=3),
        "snapshot_account_mode": "SINGLE_ASSET",
        "snapshot_asset": "USDT",
        "position_mode": "HEDGE",
        "freshness_state": "FRESH",
        "wallet_balance": Decimal("421.000000000000000000"),
        "total_margin_balance": Decimal("425.500000000000000000"),
        "available_balance": Decimal("389.250000000000000000"),
        "total_unrealized_profit": Decimal("4.500000000000000000"),
        "realized_pnl": Decimal("-12.125000000000000000"),
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "fresh"),
        ({"fetched_at": datetime(2026, 10, 27, 11, 59, tzinfo=timezone.utc)}, "stale"),
        ({"eligibility_state": "STALE"}, "stale"),
        ({"epoch_state": "BLOCKED"}, "stale"),
        ({"epoch_state": "PREPARING"}, "reconstructing"),
        ({"epoch_state": "RECONSTRUCTING", "freshness_state": "RECONSTRUCTING"}, "reconstructing"),
        ({"eligibility_state": "RECONSTRUCTING"}, "reconstructing"),
        ({"epoch_id": None}, "reconstructing"),
        ({"snapshot_id": None, "fetched_at": None, "source_event_time": None}, "missing"),
        ({"eligibility_state": "INELIGIBLE"}, "invalid_mode"),
        ({"snapshot_account_mode": "MULTI_ASSET", "freshness_state": "INVALID_MODE"}, "invalid_mode"),
        ({"snapshot_asset": "BUSD"}, "invalid_mode"),
        ({"epoch_id": None, "eligibility_state": "INELIGIBLE"}, "invalid_mode"),
        ({"epoch_id": None, "snapshot_account_mode": "MULTI_ASSET"}, "invalid_mode"),
        ({"epoch_id": None, "eligibility_state": "STALE"}, "stale"),
        ({"epoch_id": None, "freshness_state": "STALE"}, "stale"),
        ({
            "epoch_id": None,
            "fetched_at": datetime(2026, 10, 27, 11, 59, tzinfo=timezone.utc),
        }, "stale"),
    ],
)
def test_manager_read_model_exposes_explicit_accounting_states(overrides, expected):
    from nui.manager.routers.diagnostics import _build_accounting_account_model

    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    result = _build_accounting_account_model(
        _row(**overrides), now=now, accounting_mode="display"
    )

    assert result["status"] == expected
    assert result["freshness"]["state"] == expected
    assert result["display_authoritative"] is (expected == "fresh")
    assert result["source"] == "binance_futures_signed_account"
    if overrides.get("epoch_id", "epoch-1") is None:
        assert result["epoch"] is None
    else:
        assert result["epoch"]["id"] == "epoch-1"
    if expected != "fresh":
        assert result["realized_pnl"] is None


@pytest.mark.parametrize(
    "missing_field",
    (
        "wallet_balance",
        "total_margin_balance",
        "total_unrealized_profit",
        "available_balance",
    ),
)
def test_each_missing_required_money_field_blocks_authority(missing_field):
    from nui.manager.routers.diagnostics import _build_accounting_account_model

    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    result = _build_accounting_account_model(
        _row(**{missing_field: None}), now=now, accounting_mode="display"
    )

    assert result["status"] == "missing"
    assert result["display_authoritative"] is False
    assert result["realized_pnl"] is None


def test_valid_zero_is_authoritative_and_never_truthiness_falls_back():
    from nui.manager.routers.diagnostics import _build_accounting_account_model

    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    zero = Decimal("0E-18")
    result = _build_accounting_account_model(
        _row(
            wallet_balance=zero,
            total_margin_balance=zero,
            available_balance=zero,
            total_unrealized_profit=zero,
            realized_pnl=zero,
        ),
        now=now,
        accounting_mode="display",
    )

    assert result["status"] == "fresh"
    assert result["display_authoritative"] is True
    assert result["wallet_balance"] == "0.000000000000000000"
    assert result["realized_pnl"] == "0.000000000000000000"
    assert result["unrealized_pnl"] == "0.000000000000000000"


def test_legacy_numeric_projection_remains_intact():
    from nui.manager.routers.diagnostics import _float_or_none

    assert _float_or_none("12.5") == 12.5
    assert _float_or_none(None) is None


class _Cursor:
    def __init__(self, row):
        self.row = row
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.row


def test_futures_realized_is_signed_active_epoch_income_only():
    from nui.manager.routers.diagnostics import _read_accounting_account_model

    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    cursor = _Cursor(_row())
    result = _read_accounting_account_model(
        cursor, now=now, accounting_mode="display"
    )
    sql, params = cursor.calls[0]

    assert result["realized_pnl"] == "-12.125000000000000000"
    assert "read_accounting_manager_account_model" in sql
    assert params is None
    assert "nt_core_portfolio_snapshots" not in sql
    assert "live_trades" not in sql


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "fresh"),
        ({"eligibility_state": "STALE"}, "stale"),
        ({"epoch_state": "PREPARING"}, "reconstructing"),
        ({"epoch_state": "BLOCKED"}, "stale"),
        ({"wallet_balance": None}, "missing"),
        ({"epoch_id": None, "eligibility_state": "INELIGIBLE"}, "invalid_mode"),
        ({"epoch_id": None, "freshness_state": "STALE"}, "stale"),
        ({
            "wallet_balance": Decimal("0"),
            "total_margin_balance": Decimal("0"),
            "total_unrealized_profit": Decimal("0"),
            "available_balance": Decimal("0"),
            "realized_pnl": Decimal("0"),
        }, "fresh"),
    ],
)
def test_manager_and_relay_sql_readers_have_canonical_parity(monkeypatch, overrides, expected):
    from nui.manager.routers.diagnostics import _read_accounting_account_model

    monkeypatch.syspath_prepend(str(RELAY_DIR))
    sys.modules.pop("queries", None)
    relay_queries = importlib.import_module("queries")
    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    manager_cursor = _Cursor(_row(**overrides))
    relay_cursor = _Cursor(_row(**overrides))

    manager = _read_accounting_account_model(
        manager_cursor, now=now, accounting_mode="display"
    )
    relay = relay_queries._read_accounting_account_model(
        relay_cursor, now=now, accounting_mode="display"
    )

    assert manager == relay
    assert manager["status"] == expected
    assert "read_accounting_manager_account_model" in manager_cursor.calls[0][0]
    assert "epoch.state = 'ACTIVE'" in relay_cursor.calls[0][0]


def test_relay_read_model_has_manager_parity_for_values_status_and_provenance(monkeypatch):
    from nui.manager.routers.diagnostics import _build_accounting_account_model

    monkeypatch.syspath_prepend(str(RELAY_DIR))
    sys.modules.pop("queries", None)
    relay_queries = importlib.import_module("queries")
    now = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    manager = _build_accounting_account_model(_row(), now=now, accounting_mode="display")
    relay = relay_queries._build_accounting_account_model(
        _row(), now=now, accounting_mode="display"
    )

    parity_fields = (
        "pool",
        "source",
        "epoch",
        "status",
        "freshness",
        "wallet_balance",
        "margin_balance",
        "available_balance",
        "realized_pnl",
        "unrealized_pnl",
        "source_event_time",
        "fetched_at",
        "reconstruction",
        "display_authoritative",
    )
    assert {key: manager[key] for key in parity_fields} == {
        key: relay[key] for key in parity_fields
    }


def test_existing_routes_and_telegram_label_legacy_rows_non_authoritative():
    diagnostics = (ROOT / "nui/manager/routers/diagnostics.py").read_text()
    reports = (ROOT / "nui/manager/routers/reports.py").read_text()
    relay = (ROOT / "ops/telegram-relay/bot_handler.py").read_text()
    label = "legacy journal estimate — not account authority"

    assert 'router.get("/account-state")' in diagnostics
    assert 'router.get("/reports/capital-summary")' in reports
    assert label in diagnostics
    assert label in reports
    assert "get_accounting_account_summary" in relay
    assert "Binance account" in relay


def test_ui_uses_presence_checks_for_authoritative_zero_and_explicit_states():
    data = (ROOT / "nui/manager/static/v3/data/nt_data.js").read_text()
    account = (ROOT / "nui/manager/static/v3/components/v3_ext.jsx").read_text()
    portfolio = (ROOT / "nui/manager/static/v3/components/v3_app.jsx").read_text()

    assert "display_authoritative" in data
    assert "NTDecimal.string(resp.wallet_balance)" in data
    assert "wallet_balance ||" not in data
    for state in ("fresh", "stale", "reconstructing", "missing", "invalid_mode"):
        assert state in account
    assert "legacy journal estimate — not account authority" in account
    assert "legacy journal estimate — not account authority" in portfolio
    assert 'capNum("unrealized_pnl") ||' not in portfolio
    assert 'capNum("allocated_capital") ||' not in portfolio
    assert "if (!allocUsed && !allocFree)" not in portfolio
    assert "NTData._runnerAccountState = d" in data
    assert "window.NTStore.account = _transformAccount(d)" not in data[
        data.index('_sseSource.addEventListener("account_state"'):
        data.index('_sseSource.addEventListener("funding_rate"')
    ]
    assert "walletSeen" not in portfolio
    assert "walletTotal>0" not in portfolio
    assert "const walletAvailable = account.displayAuthoritative === true" in portfolio
    assert 'data-testid="account-wallet-balance"' in account
    authoritative_block = data[
        data.index("if (resp && resp.display_authoritative === true)"):
        data.index("var total = 0, free = 0;")
    ]
    for field in (
        "resp.wallet_balance",
        "resp.margin_balance",
        "resp.available_balance",
        "resp.realized_pnl",
        "resp.unrealized_pnl",
    ):
        assert f"Number({field})" not in authoritative_block
    assert "window.NTDecimal" in data
    assert "$fmt.usd(v, 2)" not in account[account.index("function AccountReport"):
                                               account.index("// INT-005")]
    assert "Number(account.total)" not in portfolio


def test_telegram_formats_authoritative_decimal_without_float_rounding(monkeypatch):
    monkeypatch.syspath_prepend(str(RELAY_DIR))
    sys.modules.pop("bot_handler", None)
    bot_handler = importlib.import_module("bot_handler")

    assert bot_handler._fmt_usdt("9007199254740993.126") == "$+9,007,199,254,740,993.13"
    assert bot_handler._fmt_usdt("0.000000000000000000") == "$+0.00"


def test_accounting_playwright_recreates_screenshot_dirs_and_rejects_stale_errors():
    source = (ROOT / "tests/ui/accounting_headline_manager.spec.js").read_text()

    assert "fs.rmSync(shots, {recursive: true, force: true})" in source
    assert "name.includes(\"_error_\")" in source


def test_shared_manager_fixture_applies_head_and_provisions_both_read_roles():
    fixture = ROOT / "tests/ui/manager_db_fixture_server.py"
    assert fixture.exists()
    assert not (ROOT / "tests/ui/identity_repair_db_fixture_server.py").exists()
    source = fixture.read_text()

    assert "alembic" in source and "upgrade" in source and "head" in source
    assert "ALTER ROLE identity_repair_manager LOGIN PASSWORD" in source
    assert "ALTER ROLE accounting_manager LOGIN PASSWORD" in source
    assert "manager_module._pg_accounting_conn = _FixturePool(accounting_dsn)" in source
    assert "diagnostics_router.router" in source
    assert "reports_router.router" in source
    assert "__fixture/accounting/{scenario}" in source


async def _asgi_get(app: FastAPI, path: str) -> tuple[int, dict]:
    messages = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("127.0.0.1", 50000),
            "server": ("test", 80),
        },
        receive,
        send,
    )
    start = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return start["status"], json.loads(body)


class _RouteCursor:
    def __init__(self, pool=None):
        self.pool = pool
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, _params=None):
        if self.pool is not None:
            self.pool.calls.append(sql)
        if "to_regclass" in sql:
            self.result = {"core_table": None}
        elif "capital_summary_trade_date_override" in sql:
            self.result = None
        elif "strategy_capital_pnl_summary" in sql:
            self.result = list(getattr(self.pool, "legacy_rows", []))
        else:
            self.result = []

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result


class _RouteConnection:
    def __init__(self, pool=None):
        self.pool = pool

    def cursor(self, **_kwargs):
        return _RouteCursor(self.pool)


class _RoutePool:
    def __init__(self, name="pool", legacy_rows=None):
        self.name = name
        self.calls = []
        self.legacy_rows = list(legacy_rows or [])

    @contextmanager
    def connection(self):
        yield _RouteConnection(self)


@pytest.mark.parametrize("status", ["fresh", "stale", "reconstructing", "missing", "invalid_mode"])
def test_account_state_http_route_exposes_each_canonical_state(monkeypatch, status):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics
    from nui.sdk import settings

    app = FastAPI()
    app.include_router(diagnostics.router)
    app.dependency_overrides[diagnostics._require_authed_local] = lambda: None
    monkeypatch.setattr(manager_module, "_pg_conn", _RoutePool())
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", _RoutePool("accounting"))
    monkeypatch.setattr(diagnostics, "_legacy_account_state", lambda: {"source": "test", "strategies": {}})
    model = diagnostics._build_accounting_account_model(
        _row(
            freshness_state=status.upper(),
            epoch_state="RECONSTRUCTING" if status == "reconstructing" else "ACTIVE",
            snapshot_id=None if status == "missing" else 41,
            fetched_at=None if status == "missing" else _row()["fetched_at"],
            snapshot_account_mode="MULTI_ASSET" if status == "invalid_mode" else "SINGLE_ASSET",
        ),
        now=datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc),
        accounting_mode="display",
    )
    monkeypatch.setattr(diagnostics, "_read_accounting_account_model", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    code, body = asyncio.run(_asgi_get(app, "/api/v1/account-state"))

    assert code == 200
    assert body["status"] == status
    assert body["legacy_diagnostics"]["authority"] == "diagnostic_only"


def test_account_state_http_route_preserves_authoritative_zero(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics
    from nui.sdk import settings

    app = FastAPI()
    app.include_router(diagnostics.router)
    app.dependency_overrides[diagnostics._require_authed_local] = lambda: None
    monkeypatch.setattr(manager_module, "_pg_conn", _RoutePool())
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", _RoutePool("accounting"))
    monkeypatch.setattr(diagnostics, "_legacy_account_state", lambda: {"source": "test", "strategies": {}})
    zero = Decimal("0")
    model = diagnostics._build_accounting_account_model(
        _row(wallet_balance=zero, available_balance=zero, total_margin_balance=zero,
             total_unrealized_profit=zero, realized_pnl=zero),
        now=datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc),
        accounting_mode="display",
    )
    monkeypatch.setattr(diagnostics, "_read_accounting_account_model", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    code, body = asyncio.run(_asgi_get(app, "/api/v1/account-state"))

    assert code == 200
    assert body["display_authoritative"] is True
    assert body["wallet_balance"] == "0.000000000000000000"


def test_capital_summary_http_route_embeds_same_account_model(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics, reports
    from nui.sdk import settings

    app = FastAPI()
    app.include_router(reports.router)
    app.dependency_overrides[reports._require_authed_local] = lambda: None
    monkeypatch.setattr(manager_module, "_pg_conn", _RoutePool())
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", _RoutePool("accounting"))
    model = diagnostics._build_accounting_account_model(
        _row(), now=datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc), accounting_mode="display"
    )
    monkeypatch.setattr(diagnostics, "_read_accounting_account_model", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    code, body = asyncio.run(_asgi_get(app, "/api/v1/reports/capital-summary"))

    assert code == 200
    assert body["account_headline"] == json.loads(json.dumps(model, default=str))
    assert body["legacy_diagnostics"]["label"] == "legacy journal estimate — not account authority"


def test_capital_summary_unknowns_do_not_change_independent_account_headline(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics, reports
    from nui.sdk import settings

    legacy_row = {
        "row_kind": "STRATEGY",
        "strategy_id": "S1",
        "strategy_name": "Strategy 1",
        "allocated_capital": Decimal("100.000000000000000000"),
        "capital_deployed": Decimal("20.000000000000000000"),
        "open_reserved_entry_capital": Decimal("18.000000000000000000"),
        "open_mark_notional": Decimal("22.000000000000000000"),
        "realized_pnl": None,
        "trade_realized_pnl": Decimal("12.345678900000000000"),
        "unrealized_pnl": Decimal("4.000000000000000000"),
        "net_pnl": None,
        "pnl_7d": None,
        "current_capital": None,
        "marked_equity": None,
        "capital_available": None,
        "closed_total_count": 2,
        "closed_verified_count": 1,
        "closed_unknown_count": 1,
        "pnl_7d_unknown_count": 1,
        "accounting_source": "live_trades_strategy_owned",
        "coverage_status": "INCOMPLETE",
        "projection_unavailable_reason": "strategy-owned PnL is incomplete",
        "diagnostic_core_realized_pnl": Decimal("500.000000000000000000"),
        "diagnostic_core_unrealized_pnl": Decimal("NaN"),
        "diagnostic_core_net_exposure": Decimal("80.000000000000000000"),
        "diagnostic_core_source": "nt_core_portfolio",
        "core_scope_status": "UNSCOPED",
        "core_consistency_status": "NOT_COMPARABLE",
        "attribution_conflict": False,
    }
    app = FastAPI()
    app.include_router(reports.router)
    app.dependency_overrides[reports._require_authed_local] = lambda: None
    monkeypatch.setattr(
        manager_module, "_pg_conn", _RoutePool("legacy", legacy_rows=[legacy_row])
    )
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", _RoutePool("accounting"))
    account_model = diagnostics._build_accounting_account_model(
        _row(),
        now=datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc),
        accounting_mode="display",
    )
    monkeypatch.setattr(
        diagnostics, "_read_accounting_account_model", lambda *_args, **_kwargs: account_model
    )
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    code, payload = asyncio.run(_asgi_get(app, "/api/v1/reports/capital-summary"))

    assert code == 200
    assert payload["strategies"][0]["realized_pnl"] is None
    assert payload["strategies"][0]["known_realized_pnl"] == 12.3456789
    assert payload["summary"]["realized_pnl"] is None
    assert payload["summary"]["capital_available"] is None
    assert payload["summary"]["status"] == "unavailable"
    assert payload["strategies"][0]["consistency"]["core_unrealized_pnl"] is None
    assert payload["account_headline"] == json.loads(json.dumps(account_model, default=str))


def test_capital_summary_http_route_survives_accounting_read_failure(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics, reports
    from nui.sdk import settings

    app = FastAPI()
    app.include_router(reports.router)
    app.dependency_overrides[reports._require_authed_local] = lambda: None
    monkeypatch.setattr(manager_module, "_pg_conn", _RoutePool())
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", _RoutePool("accounting"))
    monkeypatch.setattr(
        diagnostics,
        "_read_accounting_account_model",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("account read failed")),
    )
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    code, body = asyncio.run(_asgi_get(app, "/api/v1/reports/capital-summary"))

    assert code == 200
    assert body["account_headline"]["status"] == "missing"
    empty_summary = body["legacy_diagnostics"]["summary"]
    assert empty_summary["allocated_capital"] is None
    assert empty_summary["status"] == "unavailable"
    assert empty_summary["coverage_status"] == "INCOMPLETE"


def test_account_state_uses_accounting_pool_without_redirecting_legacy_diagnostics(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics
    from nui.sdk import settings

    legacy_pool = _RoutePool("legacy")
    accounting_pool = _RoutePool("accounting")
    monkeypatch.setattr(manager_module, "_pg_conn", legacy_pool)
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", accounting_pool)
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))

    observed = {}

    def read_accounting(cur, **_kwargs):
        observed["accounting_pool"] = cur.pool.name
        return diagnostics._build_accounting_account_model(None, accounting_mode="display")

    def read_legacy():
        observed["legacy_pool"] = manager_module._pg_conn.name
        return {"source": "test", "strategies": {"legacy": {"equity": 7}}}

    monkeypatch.setattr(diagnostics, "_read_accounting_account_model", read_accounting)
    monkeypatch.setattr(diagnostics, "_legacy_account_state", read_legacy)
    app = FastAPI()
    app.include_router(diagnostics.router)
    app.dependency_overrides[diagnostics._require_authed_local] = lambda: None

    code, body = asyncio.run(_asgi_get(app, "/api/v1/account-state"))

    assert code == 200
    assert observed == {"accounting_pool": "accounting", "legacy_pool": "legacy"}
    assert body["strategies"] == {"legacy": {"equity": 7}}


def test_capital_summary_uses_separate_legacy_and_accounting_pools(monkeypatch):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics, reports
    from nui.sdk import settings

    legacy_pool = _RoutePool("legacy")
    accounting_pool = _RoutePool("accounting")
    monkeypatch.setattr(manager_module, "_pg_conn", legacy_pool)
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", accounting_pool)
    monkeypatch.setattr(
        settings,
        "get_settings",
        lambda: SimpleNamespace(
            accounting_mode="display", strategy_accounting_mode="shadow"
        ),
    )
    observed = []

    def read_accounting(cur, **_kwargs):
        observed.append(cur.pool.name)
        return diagnostics._build_accounting_account_model(None, accounting_mode="display")

    monkeypatch.setattr(diagnostics, "_read_accounting_account_model", read_accounting)
    app = FastAPI()
    app.include_router(reports.router)
    app.dependency_overrides[reports._require_authed_local] = lambda: None

    code, body = asyncio.run(_asgi_get(app, "/api/v1/reports/capital-summary"))

    assert code == 200
    assert observed == ["accounting"]
    assert any(
        "strategy_capital_pnl_summary" in sql and ",false)" in sql
        for sql in legacy_pool.calls
    )
    assert any(
        "strategy_capital_pnl_summary" in sql and ",true)" in sql
        for sql in accounting_pool.calls
    )
    empty_summary = body["legacy_diagnostics"]["summary"]
    assert empty_summary["allocated_capital"] is None
    assert empty_summary["status"] == "unavailable"
    assert empty_summary["coverage_status"] == "INCOMPLETE"


@pytest.mark.parametrize(
    ("path", "router_module", "dependency"),
    [
        ("/api/v1/account-state", "diagnostics", "_require_authed_local"),
        ("/api/v1/reports/capital-summary", "reports", "_require_authed_local"),
    ],
)
def test_missing_accounting_pool_is_explicit_without_breaking_legacy_response(
    monkeypatch, path, router_module, dependency
):
    from nui.manager import manager as manager_module
    from nui.manager.routers import diagnostics, reports
    from nui.sdk import settings

    module = diagnostics if router_module == "diagnostics" else reports
    monkeypatch.setattr(manager_module, "_pg_conn", _RoutePool("legacy"))
    monkeypatch.setattr(manager_module, "_pg_accounting_conn", None)
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(accounting_mode="display"))
    monkeypatch.setattr(
        diagnostics,
        "_legacy_account_state",
        lambda: {"source": "test", "strategies": {"legacy": {"equity": 7}}},
    )
    monkeypatch.setattr(
        diagnostics,
        "_read_accounting_account_model",
        lambda *_args, **_kwargs: pytest.fail("accounting reader must not use the legacy pool"),
    )
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[getattr(module, dependency)] = lambda: None

    code, body = asyncio.run(_asgi_get(app, path))

    assert code == 200
    headline = body if router_module == "diagnostics" else body["account_headline"]
    assert headline["status"] == "missing"
    assert headline["display_authoritative"] is False
    if router_module == "diagnostics":
        assert body["strategies"] == {"legacy": {"equity": 7}}
    else:
        empty_summary = body["legacy_diagnostics"]["summary"]
        assert empty_summary["allocated_capital"] is None
        assert empty_summary["status"] == "unavailable"
        assert empty_summary["coverage_status"] == "INCOMPLETE"
