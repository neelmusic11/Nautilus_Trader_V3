"""
Instrument metadata handler — projects NT-core CurrencyPair / Equity / Future /
Option / Crypto events into the canonical `instrument` PG table.

Topic shape: `data.instrument.<VENUE>.<SYMBOL>` (e.g.
`data.instrument.BINANCE.ETHBTC`).

These events fire at boot when NT-core loads the venue's instrument list, so
they typically precede position/trade events that reference the instruments.
The translator inserts ON CONFLICT DO NOTHING — re-receiving an instrument
event is a no-op.

Real payload fields seen at v1.224.0:
    type             : str  CurrencyPair | Equity | Future | Option | Crypto
    id               : str  e.g. "ETHBTC.BINANCE"
    raw_symbol       : str  e.g. "ETHBTC"
    base_currency    : str
    quote_currency   : str
    price_precision  : int
    price_increment  : str (Decimal)
    size_precision   : int
    size_increment   : str (Decimal)
    multiplier       : str | int
    lot_size         : str (Decimal)
    max_quantity, min_quantity     : str (Decimal)
    max_notional, min_notional     : str (formatted "0.00010000 BTC")
    max_price, min_price           : str (Decimal)
    margin_init, margin_maint      : str | int — for spot pairs always "0"
    maker_fee, taker_fee           : str | int
    ts_event, ts_init              : int (nanoseconds)
"""
from __future__ import annotations

import logging

from . import _fk

log = logging.getLogger("cdc.instrument")


def handle(payload: dict, cur) -> None:
    instrument_id = payload.get("id")
    if not instrument_id:
        log.debug("[cdc.instrument] missing id on type=%s", payload.get("type"))
        return

    # Currencies first (FK target on currency.id)
    base_ccy = payload.get("base_currency")
    quote_ccy = payload.get("quote_currency")
    settlement_ccy = payload.get("settlement_currency") or quote_ccy
    _fk.upsert_currency_stub(cur, base_ccy)
    _fk.upsert_currency_stub(cur, quote_ccy)
    _fk.upsert_currency_stub(cur, settlement_ccy)

    cur.execute(
        """
        INSERT INTO "instrument" (
            id, kind, raw_symbol, asset_class, underlying,
            base_currency, quote_currency, settlement_currency,
            price_precision, price_increment,
            size_precision, size_increment,
            is_inverse, multiplier, lot_size,
            max_quantity, min_quantity,
            max_notional, min_notional,
            max_price, min_price,
            margin_init, margin_maint,
            maker_fee, taker_fee,
            ts_event, ts_init
        ) VALUES (
            %(id)s, %(kind)s, %(raw_symbol)s, %(asset_class)s, %(underlying)s,
            %(base_currency)s, %(quote_currency)s, %(settlement_currency)s,
            %(price_precision)s, %(price_increment)s,
            %(size_precision)s, %(size_increment)s,
            %(is_inverse)s, %(multiplier)s, %(lot_size)s,
            %(max_quantity)s, %(min_quantity)s,
            %(max_notional)s, %(min_notional)s,
            %(max_price)s, %(min_price)s,
            %(margin_init)s, %(margin_maint)s,
            %(maker_fee)s, %(taker_fee)s,
            %(ts_event)s, %(ts_init)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "id": instrument_id,
            "kind": payload.get("type"),  # CurrencyPair / Equity / etc.
            "raw_symbol": payload.get("raw_symbol", instrument_id.split(".")[0]),
            "asset_class": payload.get("asset_class"),
            "underlying": payload.get("underlying"),
            "base_currency": base_ccy,
            "quote_currency": quote_ccy,
            "settlement_currency": settlement_ccy,
            "price_precision": _maybe_int(payload.get("price_precision")) or 8,
            "price_increment": str(payload.get("price_increment", "0")),
            "size_precision": _maybe_int(payload.get("size_precision")),
            "size_increment": _maybe_str(payload.get("size_increment")),
            "is_inverse": _maybe_bool(payload.get("is_inverse"), default=False),
            "multiplier": _maybe_str(payload.get("multiplier")),
            "lot_size": _maybe_str(payload.get("lot_size")),
            "max_quantity": _maybe_str(payload.get("max_quantity")),
            "min_quantity": _maybe_str(payload.get("min_quantity")),
            "max_notional": _maybe_str(payload.get("max_notional")),
            "min_notional": _maybe_str(payload.get("min_notional")),
            "max_price": _maybe_str(payload.get("max_price")),
            "min_price": _maybe_str(payload.get("min_price")),
            "margin_init": str(payload.get("margin_init", "0")),
            "margin_maint": str(payload.get("margin_maint", "0")),
            "maker_fee": _maybe_str(payload.get("maker_fee")),
            "taker_fee": _maybe_str(payload.get("taker_fee")),
            "ts_event": str(payload.get("ts_event", 0)),
            "ts_init": str(payload.get("ts_init", 0)),
        },
    )


def _maybe_int(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _maybe_bool(v, *, default: bool = False) -> bool:
    """Coerce payload value to bool, treating string 'false'/'0' correctly."""
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() not in ("false", "0", "no", "")
    return bool(v)


def _maybe_str(v):
    if v is None:
        return None
    return str(v)
