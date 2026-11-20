"""Executable contracts for revision 015's fail-closed PnL projection."""
from __future__ import annotations

import asyncio
import csv
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import urlsplit
import uuid

import pytest

from tests.accounting.test_012_accounting_journal import (
    _database_at_accounting_observation,
    _manager_alembic,
    _mapped_port,
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/015_fix_nui_pnl_misattribution.py"
REVISION_014 = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
INIT_55 = ROOT / "postgres/init/55_strategy_capital_pnl_summary.sql"

REVISION_014_HASH = "b0435d02eaaa342c4d9f142be551a86600712fab"
INIT_55_HASH = "6189002137c9a714b94a6194fdb2e3f0919f03b3"

REVISION_014_COLUMNS = (
    "strategy_id", "strategy_name", "allocated_capital", "capital_deployed",
    "open_reserved_entry_capital", "open_mark_notional", "realized_pnl",
    "unrealized_pnl", "net_pnl", "pnl_7d", "realized_capital",
    "current_capital", "marked_equity", "capital_available", "unknown_pnl_rows",
    "closed_verified_count", "closed_unknown_count", "closed_total_count",
    "open_count", "open_priced_count", "open_unpriced_count", "accounting_source",
    "report_currency", "capital_currency", "row_kind", "pool_key", "pool_kind",
    "epoch_id", "epoch_state", "pool_eligibility", "allocation_version",
    "allocation_config_hash", "allocation_state", "allocation_pct",
    "opening_allocation", "capital_transfers", "frozen_allocated_budget",
    "trade_realized_pnl", "fee_pnl", "funding_pnl", "correction_pnl",
    "realized_wallet", "unattributed_balance", "rounding_balance",
    "loss_contribution", "loss_contribution_rank", "coverage_status",
    "projection_display_ready", "projection_unavailable_reason",
)

REVISION_015_COLUMNS = REVISION_014_COLUMNS + (
    "pnl_7d_unknown_count", "diagnostic_core_realized_pnl",
    "diagnostic_core_unrealized_pnl", "diagnostic_core_net_exposure",
    "diagnostic_core_source", "core_scope_status", "core_consistency_status",
    "attribution_conflict",
)


def _git_blob_hash(path: Path) -> str:
    contents = path.read_bytes()
    return hashlib.sha1(
        f"blob {len(contents)}\0".encode("ascii") + contents,
        usedforsecurity=False,
    ).hexdigest()


@contextmanager
def _database_at_revision_015(label: str):
    with _database_at_accounting_observation(label) as (name, connection, _epoch_id):
        upgraded = _manager_alembic(name, "upgrade head", risk_timezone="UTC")
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        yield name, connection


@pytest.fixture(scope="module")
def revision_015_pg():
    with _database_at_revision_015(f"015-{uuid.uuid4().hex[:8]}") as database:
        yield database


def _insert_strategy(cursor, strategy_id: str, capital: str = "1000") -> None:
    cursor.execute(
        "INSERT INTO strategies(id,display_name,status,initial_equity) "
        "VALUES (%s,%s,'offline',%s)",
        (strategy_id, strategy_id, Decimal(capital)),
    )


def _insert_core(
    cursor,
    strategy_id: str,
    *,
    realized: str = "0",
    unrealized: str = "0",
    exposure: str = "0",
    source: str = "nt_core_portfolio",
    stale: bool = False,
    created_at: datetime | None = None,
) -> int:
    cursor.execute(
        "INSERT INTO nt_core_portfolio_snapshots "
        "(strategy_id,currency,realized_pnl,unrealized_pnl,total_pnl,net_exposure,"
        "stale,source,ts_calculated,created_at) "
        "VALUES (%s,'USDT',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (
            strategy_id,
            Decimal(realized),
            Decimal(unrealized),
            Decimal(realized) + Decimal(unrealized),
            Decimal(exposure),
            stale,
            source,
            int(datetime.now(timezone.utc).timestamp() * 1_000_000_000),
            created_at or datetime.now(timezone.utc),
        ),
    )
    return cursor.fetchone()[0]


def _insert_closed(
    cursor,
    strategy_id: str,
    *,
    realized: str | None,
    exited_at: datetime | None = None,
    exit_ts_missing: bool = False,
) -> None:
    canonical_exit = exited_at or datetime.now(timezone.utc)
    cursor.execute(
        "INSERT INTO live_trades "
        "(strategy_id,symbol,venue,side,pos_dir,status,pnl_currency,pnl_usdt_num,"
        "exit_ts,created_ts,direction) "
        "VALUES (%s,'BTCUSDT','BINANCE','sell',1,'closed','USDT',%s,%s,%s,'long')",
        (
            strategy_id,
            Decimal(realized) if realized is not None else None,
            None if exit_ts_missing else canonical_exit,
            canonical_exit,
        ),
    )


def _insert_open(
    cursor,
    strategy_id: str,
    *,
    symbol: str = "BTCUSDT",
    quantity: str | None = "2",
    entry: str | None = "10",
    current: str | None = "12",
    unrealized: str | None = "4",
    stake: str | None = None,
) -> None:
    cursor.execute(
        "INSERT INTO live_trades "
        "(strategy_id,symbol,venue,side,pos_dir,status,qty_num,entry_price_num,"
        "current_price_num,upnl_usdt_num,stake_amount_num,qty,entry_price,current_price,upnl_usdt,stake_amount,"
        "entry_ts,created_ts,direction) "
        "VALUES (%s,%s,'BINANCE','buy',1,'open',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
        "clock_timestamp(),clock_timestamp(),'long')",
        (
            strategy_id,
            symbol,
            Decimal(quantity) if quantity is not None else None,
            Decimal(entry) if entry is not None else None,
            Decimal(current) if current is not None else None,
            Decimal(unrealized) if unrealized is not None else None,
            Decimal(stake) if stake is not None else None,
            float(quantity) if quantity is not None else None,
            float(entry) if entry is not None else None,
            float(current) if current is not None else None,
            float(unrealized) if unrealized is not None else None,
            float(stake) if stake is not None else None,
        ),
    )


def _projection(
    cursor,
    strategy_id: str,
    trade_date_override=None,
) -> dict[str, object]:
    cursor.execute(
        "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false) "
        "WHERE strategy_id=%s",
        ("USDT", trade_date_override, None, strategy_id),
    )
    row = cursor.fetchone()
    assert row is not None
    return {description.name: value for description, value in zip(cursor.description, row)}


class _DisposableDatabasePool:
    """Manager pool adapter that opens real connections to the test database."""

    def __init__(self, dsn: str):
        self._dsn = dsn

    @contextmanager
    def connection(self):
        psycopg2 = pytest.importorskip("psycopg2")
        connection = psycopg2.connect(self._dsn, connect_timeout=10)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


async def _asgi_get(app, url: str) -> tuple[int, dict[str, str], bytes]:
    """Issue a real ASGI GET without adding an HTTP-client test dependency."""
    parsed = urlsplit(url)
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
            "path": parsed.path,
            "raw_path": parsed.path.encode(),
            "query_string": parsed.query.encode(),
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
    headers = {
        key.decode("latin-1"): value.decode("latin-1")
        for key, value in start.get("headers", [])
    }
    return start["status"], headers, body


def test_immutable_predecessor_and_init_projection_remain_frozen() -> None:
    assert _git_blob_hash(REVISION_014) == REVISION_014_HASH
    assert _git_blob_hash(INIT_55) == INIT_55_HASH


def test_revision_015_declares_only_the_forward_projection_revision() -> None:
    assert MIGRATION.exists()
    source = MIGRATION.read_text(encoding="utf-8")
    assert 'revision = "015_fix_nui_pnl_misattribution"' in source
    assert 'down_revision = "014_extend_strategy_accounting"' in source
    assert "op.create_table" not in source
    assert "op.add_column" not in source


def test_trade_journal_unknowns_survive_real_postgres_json_and_csv(
    revision_015_pg,
    monkeypatch,
) -> None:
    """Prove SQL NULLs survive the real query and both HTTP representations."""
    from fastapi import FastAPI

    from nui.manager import manager as manager_module
    from nui.manager.routers import reports

    database_name, connection = revision_015_pg
    strategy_id = f"journal-null-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        cursor.execute(
            """
            INSERT INTO live_trades (
                strategy_id, symbol, venue, side, pos_dir, direction, status,
                entry_price, entry_price_num, exit_price, exit_price_num,
                qty, qty_num, pnl_usdt, pnl_usdt_num, pnl_currency,
                entry_ts, exit_ts
            ) VALUES (
                %s, 'UNKNOWN-CLOSED', 'BINANCE', 'sell', 1, 'long', 'closed',
                100, 100, NULL, NULL, 1, 1, NULL, NULL, 'USDT', %s, %s
            )
            """,
            (strategy_id, now - timedelta(hours=3), now - timedelta(hours=2)),
        )
        cursor.execute(
            """
            INSERT INTO live_trades (
                strategy_id, symbol, venue, side, pos_dir, direction, status,
                entry_price, entry_price_num, current_price, current_price_num,
                qty, qty_num, upnl_usdt, upnl_usdt_num, entry_ts
            ) VALUES (
                %s, 'UNPRICED-OPEN', 'BINANCE', 'buy', 1, 'long', 'open',
                100, 100, NULL, NULL, 1, 1, NULL, NULL, %s
            )
            """,
            (strategy_id, now - timedelta(hours=1)),
        )
        cursor.execute(
            """
            INSERT INTO live_trades (
                strategy_id, symbol, venue, side, pos_dir, direction, status,
                entry_price, entry_price_num, exit_price, exit_price_num,
                qty, qty_num, pnl_usdt, pnl_usdt_num, pnl_currency,
                entry_ts, exit_ts
            ) VALUES (
                %s, 'KNOWN-ZERO', 'BINANCE', 'sell', 1, 'long', 'closed',
                100, 100, 100, 100, 1, 1, 0, 0, 'USDT', %s, %s
            )
            """,
            (strategy_id, now - timedelta(minutes=45), now - timedelta(minutes=30)),
        )

    monkeypatch.setattr(
        manager_module,
        "_pg_conn",
        _DisposableDatabasePool(
            "postgresql://nt_trading_ops:accounting-schema-gate@"
            f"127.0.0.1:{_mapped_port(database_name)}/nt_trading"
        ),
    )

    rows, total = reports._fetch_trade_journal(
        strategy=strategy_id,
        status="all",
        symbol=None,
        limit=100,
        offset=0,
    )
    assert total == 3
    by_symbol = {row["symbol"]: row for row in rows}
    assert by_symbol["UNKNOWN-CLOSED"]["realized_pnl"] is None
    assert by_symbol["UNKNOWN-CLOSED"]["unrealized_pnl"] == 0.0
    assert by_symbol["UNKNOWN-CLOSED"]["net_pnl"] is None
    assert by_symbol["UNPRICED-OPEN"]["realized_pnl"] == 0.0
    assert by_symbol["UNPRICED-OPEN"]["unrealized_pnl"] is None
    assert by_symbol["UNPRICED-OPEN"]["net_pnl"] is None
    assert by_symbol["KNOWN-ZERO"]["realized_pnl"] == 0.0
    assert by_symbol["KNOWN-ZERO"]["unrealized_pnl"] == 0.0
    assert by_symbol["KNOWN-ZERO"]["net_pnl"] == 0.0

    app = FastAPI()
    app.include_router(reports.router)
    app.dependency_overrides[reports._require_authed_local] = lambda: None
    url = f"/api/v1/reports/trade-journal?strategy={strategy_id}&status=all"
    status, _headers, body = asyncio.run(_asgi_get(app, url))
    assert status == 200
    payload = json.loads(body)
    assert payload["total"] == 3
    http_by_symbol = {row["symbol"]: row for row in payload["journal"]}
    assert http_by_symbol["UNKNOWN-CLOSED"]["realized_pnl"] is None
    assert http_by_symbol["UNKNOWN-CLOSED"]["unrealized_pnl"] == 0.0
    assert http_by_symbol["UNKNOWN-CLOSED"]["net_pnl"] is None
    assert http_by_symbol["UNPRICED-OPEN"]["realized_pnl"] == 0.0
    assert http_by_symbol["UNPRICED-OPEN"]["unrealized_pnl"] is None
    assert http_by_symbol["UNPRICED-OPEN"]["net_pnl"] is None
    assert http_by_symbol["KNOWN-ZERO"]["realized_pnl"] == 0.0
    assert http_by_symbol["KNOWN-ZERO"]["unrealized_pnl"] == 0.0
    assert http_by_symbol["KNOWN-ZERO"]["net_pnl"] == 0.0

    csv_url = f"/api/v1/reports/trade-journal.csv?strategy={strategy_id}&status=all"
    csv_status, csv_headers, csv_body = asyncio.run(_asgi_get(app, csv_url))
    assert csv_status == 200
    assert csv_headers["content-type"].startswith("text/csv")
    exported = {
        row["symbol"]: row
        for row in csv.DictReader(io.StringIO(csv_body.decode("utf-8")))
    }
    assert exported["UNKNOWN-CLOSED"]["realized_pnl"] == ""
    assert float(exported["UNKNOWN-CLOSED"]["unrealized_pnl"]) == 0.0
    assert exported["UNKNOWN-CLOSED"]["net_pnl"] == ""
    assert float(exported["UNPRICED-OPEN"]["realized_pnl"]) == 0.0
    assert exported["UNPRICED-OPEN"]["unrealized_pnl"] == ""
    assert exported["UNPRICED-OPEN"]["net_pnl"] == ""
    assert float(exported["KNOWN-ZERO"]["realized_pnl"]) == 0.0
    assert float(exported["KNOWN-ZERO"]["unrealized_pnl"]) == 0.0
    assert float(exported["KNOWN-ZERO"]["net_pnl"]) == 0.0


def test_live_nonzero_core_realized_with_zero_closed_evidence_names_closed_trades(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"closed-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_core(cursor, strategy_id, realized="-496.04419356")
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] is None
    assert row["unrealized_pnl"] is None
    assert row["capital_deployed"] is None
    assert row["attribution_conflict"] is True
    assert row["core_scope_status"] == "UNSCOPED"
    assert row["core_consistency_status"] == "IMPOSSIBLE_ATTRIBUTION"
    assert row["coverage_status"] == "ATTRIBUTION_CONFLICT"
    assert row["projection_unavailable_reason"] == (
        "unscoped core realized PnL contradicts zero strategy-owned closed trades"
    )


def test_live_nonzero_core_open_values_with_zero_open_evidence_names_open_trades(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"open-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="-17.25")
        _insert_core(cursor, strategy_id, unrealized="-12.5", exposure="281.61859")
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] is None
    assert row["unrealized_pnl"] is None
    assert row["capital_deployed"] is None
    assert row["attribution_conflict"] is True
    assert row["core_scope_status"] == "UNSCOPED"
    assert row["core_consistency_status"] == "IMPOSSIBLE_ATTRIBUTION"
    assert row["coverage_status"] == "ATTRIBUTION_CONFLICT"
    assert row["projection_unavailable_reason"] == (
        "unscoped core unrealized PnL or exposure contradicts zero strategy-owned open trades"
    )


def test_live_nonzero_core_values_with_zero_evidence_names_open_and_closed_trades(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"both-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_core(
            cursor,
            strategy_id,
            realized="-496.04419356",
            unrealized="-12.5",
            exposure="281.61859",
        )
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] is None
    assert row["unrealized_pnl"] is None
    assert row["capital_deployed"] is None
    assert row["attribution_conflict"] is True
    assert row["core_scope_status"] == "UNSCOPED"
    assert row["core_consistency_status"] == "IMPOSSIBLE_ATTRIBUTION"
    assert row["coverage_status"] == "ATTRIBUTION_CONFLICT"
    assert row["projection_unavailable_reason"] == (
        "unscoped core observation contradicts zero strategy-owned open and closed trades"
    )


def test_live_shared_core_amount_is_never_counted_for_two_strategies(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    first = f"shared-a-{uuid.uuid4().hex[:8]}"
    second = f"shared-b-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        for strategy_id, realized in ((first, "5.25"), (second, "-2.75")):
            _insert_strategy(cursor, strategy_id)
            _insert_closed(cursor, strategy_id, realized=realized)
            _insert_core(
                cursor,
                strategy_id,
                realized="100",
                source="nt_core_reconciled_portfolio_unscoped",
            )
        first_row = _projection(cursor, first)
        second_row = _projection(cursor, second)

    assert first_row["realized_pnl"] == Decimal("5.25000000")
    assert second_row["realized_pnl"] == Decimal("-2.75000000")
    assert first_row["realized_pnl"] + second_row["realized_pnl"] == Decimal("2.50000000")
    assert first_row["diagnostic_core_realized_pnl"] == Decimal("100.000000000000")
    assert second_row["diagnostic_core_realized_pnl"] == Decimal("100.000000000000")
    assert first_row["accounting_source"] == "live_trades_strategy_owned"
    assert second_row["accounting_source"] == "live_trades_strategy_owned"


def test_live_unknown_closed_preserves_verified_subtotal_but_nulls_totals(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"unknown-close-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="12.34567890")
        _insert_closed(cursor, strategy_id, realized=None)
        row = _projection(cursor, strategy_id)

    assert row["trade_realized_pnl"] == Decimal("12.34567890")
    assert row["closed_verified_count"] == 1
    assert row["closed_unknown_count"] == 1
    assert row["realized_pnl"] is None
    assert row["net_pnl"] is None
    assert row["realized_capital"] is None
    assert row["current_capital"] is None
    assert row["capital_available"] is None
    assert row["coverage_status"] == "INCOMPLETE"
    assert "unknown realized PnL" in row["projection_unavailable_reason"]


def test_live_unpriced_open_nulls_mark_dependent_economics(revision_015_pg) -> None:
    _, connection = revision_015_pg
    strategy_id = f"unpriced-open-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_open(cursor, strategy_id, current=None, unrealized=None)
        row = _projection(cursor, strategy_id)

    assert row["open_unpriced_count"] == 1
    assert row["unrealized_pnl"] is None
    assert row["capital_deployed"] is None
    assert row["marked_equity"] is None
    assert row["capital_available"] is None
    assert row["coverage_status"] == "INCOMPLETE"
    assert "unpriced strategy-owned open trades" in row["projection_unavailable_reason"]


def test_live_zero_current_price_is_unpriced_and_never_a_known_zero_mark(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"zero-current-price-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_open(cursor, strategy_id, current="0", unrealized="4")
        row = _projection(cursor, strategy_id)

    observed = {
        "open_count": row["open_count"],
        "open_priced_count": row["open_priced_count"],
        "open_unpriced_count": row["open_unpriced_count"],
        "open_reserved_entry_capital": row["open_reserved_entry_capital"],
        "open_mark_notional": row["open_mark_notional"],
        "unrealized_pnl": row["unrealized_pnl"],
        "capital_deployed": row["capital_deployed"],
        "marked_equity": row["marked_equity"],
        "capital_available": row["capital_available"],
        "coverage_status": row["coverage_status"],
    }
    assert observed == {
        "open_count": 1,
        "open_priced_count": 0,
        "open_unpriced_count": 1,
        "open_reserved_entry_capital": Decimal("20"),
        "open_mark_notional": None,
        "unrealized_pnl": None,
        "capital_deployed": None,
        "marked_equity": None,
        "capital_available": None,
        "coverage_status": "INCOMPLETE",
    }
    assert "unpriced strategy-owned open trades" in row["projection_unavailable_reason"]


def test_live_exact_core_mismatch_is_diagnostic_only_and_keeps_owned_value(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"mismatch-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="7.00000001")
        _insert_open(cursor, strategy_id)
        _insert_core(cursor, strategy_id, realized="7.00000002", unrealized="19", exposure="23")
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] == Decimal("7.00000001")
    assert row["trade_realized_pnl"] == Decimal("7.00000001")
    assert row["diagnostic_core_realized_pnl"] == Decimal("7.000000020000")
    assert row["diagnostic_core_unrealized_pnl"] == Decimal("19.000000000000")
    assert row["diagnostic_core_net_exposure"] == Decimal("23.000000000000")
    assert row["core_scope_status"] == "UNSCOPED"
    assert row["core_consistency_status"] == "REALIZED_DISAGREEMENT"
    assert row["projection_display_ready"] is False
    assert row["accounting_source"] == "live_trades_strategy_owned"


def test_live_rolling_window_unknown_count_matches_the_pnl_7d_predicate(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    recent = f"recent-unknown-{uuid.uuid4().hex[:8]}"
    old = f"old-unknown-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    with connection.cursor() as cursor:
        _insert_strategy(cursor, recent)
        _insert_closed(cursor, recent, realized="3", exited_at=now - timedelta(days=1))
        _insert_closed(cursor, recent, realized=None, exited_at=now - timedelta(days=2))
        _insert_strategy(cursor, old)
        _insert_closed(cursor, old, realized="4", exited_at=now - timedelta(days=1))
        _insert_closed(cursor, old, realized=None, exited_at=now - timedelta(days=8))
        recent_row = _projection(cursor, recent)
        old_row = _projection(cursor, old)

    assert recent_row["pnl_7d"] is None
    assert recent_row["pnl_7d_unknown_count"] == 1
    assert old_row["pnl_7d"] == Decimal("4.00000000")
    assert old_row["pnl_7d_unknown_count"] == 0


def test_live_date_override_uses_all_time_ownership_for_conflict_only(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"historical-day-{uuid.uuid4().hex[:8]}"
    owned_day = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)
    empty_day = datetime(2026, 11, 2, 12, tzinfo=timezone.utc).date()
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="8.25", exited_at=owned_day)
        _insert_core(cursor, strategy_id, realized="8.25")
        row = _projection(cursor, strategy_id, empty_day)

    assert row["closed_total_count"] == 0
    assert row["realized_pnl"] == Decimal("0")
    assert row["trade_realized_pnl"] is None
    assert row["attribution_conflict"] is False
    assert row["core_consistency_status"] == "NOT_COMPARABLE"
    assert row["coverage_status"] == "COMPLETE"


@pytest.mark.parametrize(
    ("label", "quantity", "entry", "reason_fragment"),
    (
        ("missing-quantity", None, "10", "missing quantity"),
        ("missing-cost", "2", None, "missing entry/stake cost basis"),
    ),
)
def test_live_open_missing_arithmetic_inputs_never_become_known_zero(
    revision_015_pg,
    label: str,
    quantity: str | None,
    entry: str | None,
    reason_fragment: str,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"{label}-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_open(
            cursor,
            strategy_id,
            quantity=quantity,
            entry=entry,
            current="12",
            unrealized="4",
            stake=None,
        )
        row = _projection(cursor, strategy_id)

    assert row["open_count"] == 1
    assert row["open_priced_count"] == 1
    assert row["open_unpriced_count"] == 0
    assert row["open_reserved_entry_capital"] is None
    assert row["capital_deployed"] is None
    assert row["unrealized_pnl"] == Decimal("4.00000000")
    assert row["marked_equity"] is None
    assert row["capital_available"] is None
    assert row["coverage_status"] == "INCOMPLETE"
    assert reason_fragment in row["projection_unavailable_reason"]


@pytest.mark.parametrize(
    ("label", "missing_quantity", "expected_mark_notional", "reason_fragment"),
    (
        ("mixed-missing-quantity", True, None, "missing quantity"),
        (
            "mixed-missing-cost",
            False,
            Decimal("45"),
            "missing entry/stake cost basis",
        ),
    ),
)
def test_live_mixed_open_rows_never_expose_partial_arithmetic_subtotals(
    revision_015_pg,
    label: str,
    missing_quantity: bool,
    expected_mark_notional: Decimal | None,
    reason_fragment: str,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"{label}-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_open(
            cursor,
            strategy_id,
            quantity="2",
            entry="10",
            current="12",
            unrealized="4",
        )
        _insert_open(
            cursor,
            strategy_id,
            symbol="ETHUSDT",
            quantity=None if missing_quantity else "3",
            entry="5" if missing_quantity else None,
            current="6" if missing_quantity else "7",
            unrealized="1" if missing_quantity else "2",
            stake=None,
        )
        row = _projection(cursor, strategy_id)

    observed_aggregates = (
        row["open_reserved_entry_capital"],
        row["open_mark_notional"],
    )
    assert observed_aggregates == (None, expected_mark_notional), (
        f"observed partial aggregates: {observed_aggregates!r}"
    )
    assert row["capital_deployed"] is None
    assert row["marked_equity"] is None
    assert row["capital_available"] is None
    assert row["coverage_status"] == "INCOMPLETE"
    assert reason_fragment in row["projection_unavailable_reason"]


def test_live_null_exit_timestamp_makes_rolling_window_membership_unknown(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    strategy_id = f"null-exit-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="3.5", exit_ts_missing=True)
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] == Decimal("3.50000000")
    assert row["pnl_7d"] is None
    assert row["pnl_7d_unknown_count"] == 1
    assert row["coverage_status"] == "INCOMPLETE"
    assert "seven-day window membership is unknown" in row["projection_unavailable_reason"]


def test_live_latest_core_tie_is_broken_by_snapshot_id(revision_015_pg) -> None:
    _, connection = revision_015_pg
    strategy_id = f"core-tie-{uuid.uuid4().hex[:8]}"
    tied_at = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="2")
        first_id = _insert_core(cursor, strategy_id, realized="1", created_at=tied_at)
        second_id = _insert_core(cursor, strategy_id, realized="2", created_at=tied_at)
        row = _projection(cursor, strategy_id)

    assert second_id > first_id
    assert row["diagnostic_core_realized_pnl"] == Decimal("2.000000000000")
    assert row["core_consistency_status"] == "REALIZED_MATCH"


def test_live_core_sources_are_classified_but_never_strategy_authority(
    revision_015_pg,
) -> None:
    _, connection = revision_015_pg
    cases = (
        ("old", "nt_core_portfolio", False, "UNSCOPED", "NOT_COMPARABLE"),
        (
            "new",
            "nt_core_reconciled_portfolio_unscoped",
            False,
            "UNSCOPED",
            "NOT_COMPARABLE",
        ),
        ("stale", "nt_core_portfolio", True, "UNSCOPED", "STALE"),
        (
            "unexpected",
            "claimed_strategy_owned",
            False,
            "UNKNOWN_UNTRUSTED_SOURCE",
            "NOT_COMPARABLE",
        ),
    )
    rows: list[dict[str, object]] = []
    with connection.cursor() as cursor:
        for label, source, stale, _, _ in cases:
            strategy_id = f"source-{label}-{uuid.uuid4().hex[:8]}"
            _insert_strategy(cursor, strategy_id)
            _insert_core(cursor, strategy_id, source=source, stale=stale)
            rows.append(_projection(cursor, strategy_id))
        missing = f"source-missing-{uuid.uuid4().hex[:8]}"
        _insert_strategy(cursor, missing)
        missing_row = _projection(cursor, missing)

    for row, (_, source, _, scope_status, consistency_status) in zip(rows, cases):
        assert row["diagnostic_core_source"] == source
        assert row["core_scope_status"] == scope_status
        assert row["core_consistency_status"] == consistency_status
        assert row["accounting_source"] == "live_trades_strategy_owned"
        assert row["projection_display_ready"] is False
    assert missing_row["diagnostic_core_source"] is None
    assert missing_row["core_scope_status"] == "MISSING"
    assert missing_row["core_consistency_status"] == "NOT_AVAILABLE"


def test_live_legacy_projection_ignores_signed_account_tables(revision_015_pg) -> None:
    _, connection = revision_015_pg
    strategy_id = f"account-separation-{uuid.uuid4().hex[:8]}"
    pool_key = f"account-separation-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="6.5")
        cursor.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,eligibility_state) "
            "VALUES (%s,'BINANCE',%s,'FUTURES','USDT','SINGLE_ASSET','ELIGIBLE') "
            "RETURNING id",
            (pool_key, pool_key),
        )
        pool_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO venue_account_snapshots "
            "(pool_id,source_endpoint,source_event_time,fetched_at,coordinator_revision,"
            "raw_payload_hash,account_mode,position_mode,freshness_state,asset,"
            "wallet_balance,total_margin_balance,total_unrealized_profit,available_balance,"
            "raw_payload) VALUES (%s,'signed-account',clock_timestamp(),clock_timestamp(),"
            "'test','hash','SINGLE_ASSET','ONE_WAY','FRESH','USDT',999999,999999,888888,"
            "777777,'{}'::jsonb)",
            (pool_id,),
        )
        row = _projection(cursor, strategy_id)

    assert row["realized_pnl"] == Decimal("6.50000000")
    assert row["allocated_capital"] == Decimal("1000")
    assert row["diagnostic_core_realized_pnl"] is None
    assert row["accounting_source"] == "live_trades_strategy_owned"


def test_z_live_downgrade_restores_revision_014_shape_behavior_and_grants(
    revision_015_pg,
) -> None:
    name, connection = revision_015_pg
    strategy_id = f"downgrade-014-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        _insert_strategy(cursor, strategy_id)
        _insert_closed(cursor, strategy_id, realized="2.5")
        _insert_core(cursor, strategy_id, realized="91.75")
        cursor.execute(
            "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false) LIMIT 0",
            ("USDT", None, None),
        )
        assert tuple(column.name for column in cursor.description) == REVISION_015_COLUMNS

    downgraded = _manager_alembic(name, "downgrade 014_extend_strategy_accounting")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM alembic_version")
            assert cursor.fetchone() == ("014_extend_strategy_accounting",)
            cursor.execute(
                "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false) "
                "WHERE strategy_id=%s",
                ("USDT", None, None, strategy_id),
            )
            row = cursor.fetchone()
            assert tuple(column.name for column in cursor.description) == REVISION_014_COLUMNS
            assert row[6] == Decimal("91.750000000000")
            assert row[21] == "nt_core_portfolio_pnl_live_trades_deployed"
            cursor.execute(
                "SELECT has_function_privilege('accounting_manager',"
                "'public.strategy_capital_pnl_summary(text,date,text,boolean)','EXECUTE'),"
                "has_function_privilege('strategy_user',"
                "'public.strategy_capital_pnl_summary(text,date,text,boolean)','EXECUTE')"
            )
            assert cursor.fetchone() == (True, False)
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='relay_rw'")
            if cursor.fetchone() is not None:
                cursor.execute(
                    "SELECT has_function_privilege('relay_rw',"
                    "'public.strategy_capital_pnl_summary(text,date,text,boolean)','EXECUTE')"
                )
                assert cursor.fetchone() == (True,)
    finally:
        reupgraded = _manager_alembic(name, "upgrade head", risk_timezone="UTC")
        assert reupgraded.returncode == 0, reupgraded.stdout + reupgraded.stderr

    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("019_accounting_source_settlement",)
