"""Schema-aware realized-PnL carryover for SDK restart equity.

The SDK runs inside strategy containers during rolling deploys, so this module
does not assume every numeric companion column exists. It classifies rows in
Python after selecting only columns present in the live schema.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable


_BASE_COLUMNS = {
    "strategy_id",
    "status",
    "pnl_usdt",
    "pnl_usdt_num",
    "entry_price",
    "entry_price_num",
    "exit_price",
    "exit_price_num",
    "qty",
    "qty_num",
    "fee_usdt",
    "fee_usdt_num",
    "direction",
    "pos_dir",
    "recon_status",
}
_NUMERIC_COMPANIONS = {
    "pnl_usdt_num",
    "entry_price_num",
    "exit_price_num",
    "qty_num",
    "fee_usdt_num",
}


@dataclass(frozen=True)
class PnLCarryover:
    pnl: float
    source: str
    rows_counted: int
    rows_skipped: int
    schema_mode: str


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    if row is None:
        return default
    try:
        return row[key]
    except Exception:
        pass
    try:
        if hasattr(row, "keys") and key in row.keys():
            return row[key]
    except Exception:
        pass
    return default


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _live_trades_columns(conn: Any) -> set[str]:
    try:
        rows = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'live_trades'
            """
        ).fetchall()
        columns = {str(_row_get(row, "column_name", row[0] if row else "")) for row in rows}
        if columns:
            return columns
    except Exception:
        pass

    try:
        rows = conn.execute("PRAGMA table_info(live_trades)").fetchall()
        return {str(_row_get(row, "name", row[1] if row else "")) for row in rows}
    except Exception:
        return set()


def _schema_mode(columns: set[str]) -> str:
    present = columns & _NUMERIC_COMPANIONS
    if not present:
        return "legacy"
    if present == _NUMERIC_COMPANIONS:
        return "numeric"
    return "mixed"


def _select_rows(conn: Any, strategy_id: str, columns: set[str]) -> list[Any]:
    selected = sorted(columns & _BASE_COLUMNS)
    if not {"strategy_id", "status"}.issubset(selected):
        return []
    sql = (
        "SELECT "
        + ", ".join(selected)
        + " FROM live_trades WHERE strategy_id = ? "
        + "AND status IN ('closed','reconciled_closed')"
    )
    return list(conn.execute(sql, (strategy_id,)).fetchall())


def _direction_multiplier(row: Any) -> Decimal:
    direction = str(_row_get(row, "direction", "") or "").strip().lower()
    if direction == "short":
        return Decimal("-1")
    pos_dir = _decimal(_row_get(row, "pos_dir"))
    if pos_dir is not None and pos_dir < 0:
        return Decimal("-1")
    return Decimal("1")


def _classify_row(row: Any) -> tuple[Decimal | None, str]:
    pnl_num = _decimal(_row_get(row, "pnl_usdt_num"))
    if pnl_num is not None:
        return pnl_num, "live_trades_numeric"

    pnl_legacy = _decimal(_row_get(row, "pnl_usdt"))
    if pnl_legacy is not None:
        return pnl_legacy, "live_trades_legacy"

    if str(_row_get(row, "status", "") or "").lower() != "closed":
        return None, "skipped"

    entry = _decimal(_row_get(row, "entry_price_num", _row_get(row, "entry_price")))
    exit_price = _decimal(_row_get(row, "exit_price_num", _row_get(row, "exit_price")))
    qty = _decimal(_row_get(row, "qty_num", _row_get(row, "qty")))
    if entry is None or exit_price is None or qty is None or qty <= 0:
        return None, "skipped"

    fee = _decimal(_row_get(row, "fee_usdt_num", _row_get(row, "fee_usdt"))) or Decimal("0")
    pnl = ((exit_price - entry) * qty * _direction_multiplier(row)) - fee
    return pnl, "live_trades_derived_closed"


def _combined_source(sources: Iterable[str]) -> str:
    non_skipped = {source for source in sources if source != "skipped"}
    if not non_skipped:
        return "none"
    if len(non_skipped) > 1:
        return "mixed"
    return next(iter(non_skipped))


def load_pre_session_realized_pnl(conn: Any, strategy_id: str) -> PnLCarryover:
    columns = _live_trades_columns(conn)
    rows = _select_rows(conn, strategy_id, columns)

    total = Decimal("0")
    counted = 0
    skipped = 0
    sources: list[str] = []

    for row in rows:
        pnl, source = _classify_row(row)
        sources.append(source)
        if pnl is None:
            skipped += 1
            continue
        total += pnl
        counted += 1

    return PnLCarryover(
        pnl=float(total),
        source=_combined_source(sources),
        rows_counted=counted,
        rows_skipped=skipped,
        schema_mode=_schema_mode(columns),
    )
