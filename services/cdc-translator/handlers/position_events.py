"""
Position event handler — projects NT-core PositionOpened/Changed/Closed
events into the canonical "position" PG table.

Real payload fields (v1.224.0, observed 2026-05-03):

  PositionOpened:
    type, trader_id, strategy_id, instrument_id, position_id, account_id,
    opening_order_id, entry (BUY|SELL), side (LONG|SHORT|FLAT),
    signed_qty (float), quantity, peak_qty, last_qty, last_px,
    currency, avg_px_open (float), realized_pnl ("0.00000000 USDT"),
    duration_ns, event_id, ts_event, ts_init

  PositionChanged: (adds avg_px_close=0.0, realized_return, unrealized_pnl, ts_opened)

  PositionClosed: (adds avg_px_close>0.0, ts_closed, closing_order_id)

The canonical "position" table requires:
  id, strategy_id, account_id, opening_order_id, entry, side,
  signed_qty, quantity, peak_qty, quote_currency, settlement_currency,
  avg_px_open, ts_opened, ts_init, ts_last  (all NOT NULL)

For spot pairs `currency` field == quote_currency == settlement_currency.
"""
from __future__ import annotations

import logging

from . import _fk

log = logging.getLogger("cdc.position")


def handle(payload: dict, cur) -> None:
    et = payload.get("type")
    position_id = payload.get("position_id")
    strategy_id = payload.get("strategy_id")
    if not position_id or not strategy_id:
        # WARN, not DEBUG: missing IDs on a position event imply an
        # NT-core schema regression we want operator-visible. Health
        # monitor's translator-handler-failures alert only counts
        # exceptions, not silent skips, so this is the only signal.
        log.warning(
            "[cdc.position] missing required ids on type=%s "
            "(position_id=%r strategy_id=%r event_id=%r)",
            et, position_id, strategy_id, payload.get("event_id"),
        )
        return

    # FK targets
    _fk.upsert_trader_stub(cur, payload.get("trader_id"))
    _fk.upsert_strategy_stub(cur, strategy_id)
    _fk.upsert_account_stub(cur, payload.get("account_id"))
    # quote_currency populates currency table only if instrument event already
    # ran; otherwise stub:
    quote_ccy = payload.get("currency")
    _fk.upsert_currency_stub(cur, quote_ccy)

    if et == "PositionOpened":
        _on_opened(payload, cur)
    elif et == "PositionChanged":
        _on_changed(payload, cur)
    elif et == "PositionClosed":
        _on_closed(payload, cur)
    else:
        log.debug("[cdc.position] unhandled event type=%s", et)


def _on_opened(p: dict, cur) -> None:
    quote_ccy = p.get("currency") or "USD"
    cur.execute(
        """
        INSERT INTO "position" (
            id, trader_id, strategy_id, instrument_id, account_id,
            opening_order_id, entry, side,
            signed_qty, quantity, peak_qty,
            quote_currency, base_currency, settlement_currency,
            avg_px_open, realized_pnl, duration_ns,
            ts_opened, ts_init, ts_last
        ) VALUES (
            %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(account_id)s,
            %(opening_order_id)s, %(entry)s, %(side)s,
            %(signed_qty)s, %(quantity)s, %(peak_qty)s,
            %(quote_currency)s, %(base_currency)s, %(settlement_currency)s,
            %(avg_px_open)s, %(realized_pnl)s, %(duration_ns)s,
            %(ts_opened)s, %(ts_init)s, %(ts_last)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "id": p["position_id"],
            "trader_id": p.get("trader_id"),
            "strategy_id": p["strategy_id"],
            "instrument_id": p.get("instrument_id"),
            "account_id": p.get("account_id"),
            "opening_order_id": p.get("opening_order_id") or p.get("client_order_id") or p["position_id"],
            "entry": p.get("entry") or "BUY",
            "side": p.get("side") or "FLAT",
            "signed_qty": _coerce_float(p.get("signed_qty"), 0.0),
            "quantity": _maybe_str(p.get("quantity")) or "0",
            "peak_qty": _maybe_str(p.get("peak_qty")) or _maybe_str(p.get("quantity")) or "0",
            "quote_currency": quote_ccy,
            "base_currency": None,  # nullable; would need instrument FK lookup to populate
            "settlement_currency": quote_ccy,  # spot pairs only
            "avg_px_open": _coerce_float(p.get("avg_px_open"), 0.0),
            "realized_pnl": _maybe_str(p.get("realized_pnl")),
            "duration_ns": _maybe_str(p.get("duration_ns")),
            "ts_opened": str(p.get("ts_event", 0)),
            "ts_init": str(p.get("ts_init", 0)),
            "ts_last": str(p.get("ts_event", 0)),
        },
    )


def _on_changed(p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "position"
           SET signed_qty = %(signed_qty)s,
               quantity = %(quantity)s,
               peak_qty = %(peak_qty)s,
               avg_px_open = %(avg_px_open)s,
               avg_px_close = %(avg_px_close)s,
               realized_return = %(realized_return)s,
               realized_pnl = %(realized_pnl)s,
               unrealized_pnl = %(unrealized_pnl)s,
               ts_last = GREATEST(ts_last::bigint, %(ts_event)s::bigint)::text
         WHERE id = %(id)s
        """,
        {
            "id": p["position_id"],
            "signed_qty": _coerce_float(p.get("signed_qty"), 0.0),
            "quantity": _maybe_str(p.get("quantity")) or "0",
            "peak_qty": _maybe_str(p.get("peak_qty")) or "0",
            "avg_px_open": _coerce_float(p.get("avg_px_open"), 0.0),
            "avg_px_close": _coerce_float(p.get("avg_px_close")),
            "realized_return": _coerce_float(p.get("realized_return")),
            "realized_pnl": _maybe_str(p.get("realized_pnl")),
            "unrealized_pnl": _maybe_str(p.get("unrealized_pnl")),
            "ts_event": str(p.get("ts_event", 0)),
        },
    )
    if cur.rowcount == 0:
        log.warning(
            "[cdc.position] PositionChanged matched 0 rows for id=%s strategy=%s "
            "— synthesizing PositionOpened row from available payload fields",
            p.get("position_id"), p.get("strategy_id"),
        )
        _on_opened(p, cur)
        # Retry the change update now that the row exists.
        cur.execute(
            """
            UPDATE "position"
               SET signed_qty = %(signed_qty)s,
                   quantity = %(quantity)s,
                   peak_qty = %(peak_qty)s,
                   avg_px_open = %(avg_px_open)s,
                   avg_px_close = %(avg_px_close)s,
                   realized_return = %(realized_return)s,
                   realized_pnl = %(realized_pnl)s,
                   unrealized_pnl = %(unrealized_pnl)s,
                   ts_last = GREATEST(ts_last::bigint, %(ts_event)s::bigint)::text
             WHERE id = %(id)s
            """,
            {
                "id": p["position_id"],
                "signed_qty": _coerce_float(p.get("signed_qty"), 0.0),
                "quantity": _maybe_str(p.get("quantity")) or "0",
                "peak_qty": _maybe_str(p.get("peak_qty")) or "0",
                "avg_px_open": _coerce_float(p.get("avg_px_open"), 0.0),
                "avg_px_close": _coerce_float(p.get("avg_px_close")),
                "realized_return": _coerce_float(p.get("realized_return")),
                "realized_pnl": _maybe_str(p.get("realized_pnl")),
                "unrealized_pnl": _maybe_str(p.get("unrealized_pnl")),
                "ts_event": str(p.get("ts_event", 0)),
            },
        )


def _on_closed(p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "position"
           SET ts_closed = %(ts_closed)s,
               closing_order_id = %(closing_order_id)s,
               avg_px_close = %(avg_px_close)s,
               realized_return = %(realized_return)s,
               realized_pnl = %(realized_pnl)s,
               duration_ns = %(duration_ns)s,
               signed_qty = COALESCE(%(signed_qty)s, signed_qty),
               quantity = COALESCE(%(quantity)s, quantity),
               ts_last = GREATEST(ts_last::bigint, %(ts_event)s::bigint)::text
         WHERE id = %(id)s
        """,
        {
            "id": p["position_id"],
            "ts_closed": str(p.get("ts_closed", p.get("ts_event", 0))),
            "closing_order_id": p.get("closing_order_id"),
            "avg_px_close": _coerce_float(p.get("avg_px_close"), 0.0),
            "realized_return": _coerce_float(p.get("realized_return")),
            "realized_pnl": _maybe_str(p.get("realized_pnl")),
            "duration_ns": _maybe_str(p.get("duration_ns")),
            "signed_qty": _coerce_float(p.get("signed_qty")),
            "quantity": _maybe_str(p.get("quantity")),
            "ts_event": str(p.get("ts_event", 0)),
        },
    )
    if cur.rowcount == 0:
        log.warning(
            "[cdc.position] PositionClosed matched 0 rows for id=%s strategy=%s "
            "— synthesizing PositionOpened row then applying close",
            p.get("position_id"), p.get("strategy_id"),
        )
        _on_opened(p, cur)
        # Retry the close update now that the row exists.
        cur.execute(
            """
            UPDATE "position"
               SET ts_closed = %(ts_closed)s,
                   closing_order_id = %(closing_order_id)s,
                   avg_px_close = %(avg_px_close)s,
                   realized_return = %(realized_return)s,
                   realized_pnl = %(realized_pnl)s,
                   duration_ns = %(duration_ns)s,
                   signed_qty = COALESCE(%(signed_qty)s, signed_qty),
                   quantity = COALESCE(%(quantity)s, quantity),
                   ts_last = GREATEST(ts_last::bigint, %(ts_event)s::bigint)::text
             WHERE id = %(id)s
            """,
            {
                "id": p["position_id"],
                "ts_closed": str(p.get("ts_closed", p.get("ts_event", 0))),
                "closing_order_id": p.get("closing_order_id"),
                "avg_px_close": _coerce_float(p.get("avg_px_close"), 0.0),
                "realized_return": _coerce_float(p.get("realized_return")),
                "realized_pnl": _maybe_str(p.get("realized_pnl")),
                "duration_ns": _maybe_str(p.get("duration_ns")),
                "signed_qty": _coerce_float(p.get("signed_qty")),
                "quantity": _maybe_str(p.get("quantity")),
                "ts_event": str(p.get("ts_event", 0)),
            },
        )


def _maybe_str(v):
    return None if v is None else str(v)


def _coerce_float(v, default=None):
    if v is None:
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default
