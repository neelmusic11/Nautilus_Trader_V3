"""
Order event handler — projects NT-core OrderInitialized/Accepted/Filled/
Canceled/Rejected/Expired/Modified events into the canonical "order" +
"order_event" PG tables.

Dispatched by `payload['type']` (event class name). Each event upserts
the FK targets (trader, strategy, account) before writing the main row.

Real payload fields by event type (v1.224.0, observed 2026-05-03):

  OrderAccepted:
    type, trader_id, strategy_id, instrument_id, client_order_id,
    venue_order_id, account_id, event_id, ts_event, ts_init,
    reconciliation (bool)

  OrderFilled:
    type, trader_id, strategy_id, instrument_id, client_order_id,
    venue_order_id, account_id, trade_id, position_id,
    order_side (BUY|SELL), order_type (MARKET|LIMIT|...),
    last_qty, last_px, currency, commission, liquidity_side,
    event_id, ts_event, ts_init, info, reconciliation
"""
from __future__ import annotations

import json
import logging

from . import _fk

log = logging.getLogger("cdc.order")


def handle(payload: dict, cur) -> None:
    et = payload.get("type")
    client_order_id = payload.get("client_order_id")
    strategy_id = payload.get("strategy_id")

    if not client_order_id or not strategy_id:
        log.debug("[cdc.order] missing required ids on type=%s", et)
        return

    # FK targets — must exist before insert
    _fk.upsert_trader_stub(cur, payload.get("trader_id"))
    _fk.upsert_strategy_stub(cur, strategy_id)
    _fk.upsert_account_stub(cur, payload.get("account_id"))

    # 1. Always log the raw event into "order_event"
    cur.execute(
        """
        INSERT INTO "order_event" (
            id, kind, trader_id, strategy_id, instrument_id, client_order_id,
            venue_order_id, account_id, position_id, trade_id,
            order_type, order_side, quantity, time_in_force,
            liquidity_side, post_only, reduce_only, quote_quantity,
            reconciliation, price, last_px, last_qty, currency, commission,
            ts_event, ts_init
        ) VALUES (
            %(id)s, %(kind)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(client_order_id)s,
            %(venue_order_id)s, %(account_id)s, %(position_id)s, %(trade_id)s,
            %(order_type)s, %(order_side)s, %(quantity)s, %(time_in_force)s,
            %(liquidity_side)s, %(post_only)s, %(reduce_only)s, %(quote_quantity)s,
            %(reconciliation)s, %(price)s, %(last_px)s, %(last_qty)s, %(currency)s, %(commission)s,
            %(ts_event)s, %(ts_init)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "id": payload.get("event_id") or f"{client_order_id}:{payload.get('ts_event', 0)}",
            "kind": et,
            "trader_id": payload.get("trader_id"),
            "strategy_id": strategy_id,
            "instrument_id": payload.get("instrument_id"),
            "client_order_id": client_order_id,
            "venue_order_id": payload.get("venue_order_id"),
            "account_id": payload.get("account_id"),
            "position_id": payload.get("position_id"),
            "trade_id": payload.get("trade_id"),
            "order_type": payload.get("order_type"),
            "order_side": payload.get("order_side"),
            "quantity": _maybe_str(payload.get("quantity")),
            "time_in_force": payload.get("time_in_force"),
            "liquidity_side": payload.get("liquidity_side"),
            "post_only": _coerce_bool(payload.get("post_only")),
            "reduce_only": _coerce_bool(payload.get("reduce_only")),
            "quote_quantity": _coerce_bool(payload.get("quote_quantity")),
            "reconciliation": _coerce_bool(payload.get("reconciliation")),
            "price": _maybe_str(payload.get("price")),
            "last_px": _maybe_str(payload.get("last_px")),
            "last_qty": _maybe_str(payload.get("last_qty")),
            "currency": payload.get("currency"),
            "commission": _maybe_str(payload.get("commission")),
            "ts_event": str(payload.get("ts_event", 0)),
            "ts_init": str(payload.get("ts_init", 0)),
        },
    )

    # 2. Project current state into "order" depending on event type
    if et == "OrderInitialized":
        _on_initialized(payload, cur)
    elif et in ("OrderAccepted", "OrderSubmitted", "OrderEmulated", "OrderReleased"):
        _on_accepted(payload, et, cur)
    elif et == "OrderFilled":
        _on_filled(payload, cur)
    elif et in ("OrderCanceled", "OrderRejected", "OrderExpired", "OrderDenied"):
        _on_terminal(payload, et, cur)
    elif et in ("OrderModified", "OrderUpdated"):
        _on_modified(payload, cur)
    # OrderTriggered, OrderPendingUpdate, OrderPendingCancel, OrderCancelRejected,
    # OrderModifyRejected: just logged in order_event, no order-state UPDATE needed.


# ─── Event-specific projections to "order" ──────────────────────────────────

def _on_initialized(p: dict, cur) -> None:
    """Insert a fresh row into "order"."""
    cur.execute(
        """
        INSERT INTO "order" (
            id, trader_id, strategy_id, instrument_id, client_order_id,
            account_id, order_type, order_side, quantity, price,
            time_in_force, status, init_id, ts_init, ts_last
        ) VALUES (
            %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(client_order_id)s,
            %(account_id)s, %(order_type)s, %(order_side)s, %(quantity)s, %(price)s,
            %(time_in_force)s, 'INITIALIZED', %(init_id)s, %(ts_init)s, %(ts_init)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "id": p.get("client_order_id"),  # use client_order_id as canonical id
            "trader_id": p.get("trader_id"),
            "strategy_id": p["strategy_id"],
            "instrument_id": p.get("instrument_id"),
            "client_order_id": p["client_order_id"],
            "account_id": p.get("account_id"),
            "order_type": p.get("order_type") or "MARKET",  # NOT NULL on table
            "order_side": p.get("order_side") or "BUY",
            "quantity": _maybe_str(p.get("quantity")) or "0",
            "price": _maybe_str(p.get("price")),
            "time_in_force": p.get("time_in_force") or "GTC",
            "init_id": p.get("event_id") or p.get("client_order_id"),
            "ts_init": str(p.get("ts_init", 0)),
        },
    )


def _on_accepted(p: dict, et: str, cur) -> None:
    """OrderAccepted/Submitted: ensure row exists with status updated.

    NT-core may emit OrderAccepted without a preceding OrderInitialized
    on reconciliation paths. INSERT-or-UPDATE so we always have a row.
    """
    status_map = {
        "OrderAccepted": "ACCEPTED",
        "OrderSubmitted": "SUBMITTED",
        "OrderEmulated": "EMULATED",
        "OrderReleased": "RELEASED",
    }
    status = status_map.get(et, "ACCEPTED")
    cur.execute(
        """
        INSERT INTO "order" (
            id, trader_id, strategy_id, instrument_id, client_order_id,
            venue_order_id, account_id,
            order_type, order_side, quantity, price,
            time_in_force, status, init_id, ts_init, ts_last
        ) VALUES (
            %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(client_order_id)s,
            %(venue_order_id)s, %(account_id)s,
            %(order_type)s, %(order_side)s, %(quantity)s, %(price)s,
            %(time_in_force)s, %(status)s, %(init_id)s, %(ts_init)s, %(ts_last)s
        )
        ON CONFLICT (id) DO UPDATE SET
            status = EXCLUDED.status,
            venue_order_id = COALESCE(EXCLUDED.venue_order_id, "order".venue_order_id),
            ts_last = GREATEST("order".ts_last::bigint, EXCLUDED.ts_last::bigint)::text
        """,
        {
            "id": p["client_order_id"],
            "trader_id": p.get("trader_id"),
            "strategy_id": p["strategy_id"],
            "instrument_id": p.get("instrument_id"),
            "client_order_id": p["client_order_id"],
            "venue_order_id": p.get("venue_order_id"),
            "account_id": p.get("account_id"),
            "order_type": p.get("order_type") or "MARKET",
            "order_side": p.get("order_side") or "BUY",
            "quantity": _maybe_str(p.get("quantity")) or "0",
            "price": _maybe_str(p.get("price")),
            "time_in_force": p.get("time_in_force") or "GTC",
            "status": status,
            "init_id": p.get("event_id") or p["client_order_id"],
            "ts_init": str(p.get("ts_init", 0)),
            "ts_last": str(p.get("ts_event", p.get("ts_init", 0))),
        },
    )


def _on_filled(p: dict, cur) -> None:
    """OrderFilled: update order with fill info + insert trade row."""
    # Update order
    cur.execute(
        """
        INSERT INTO "order" (
            id, trader_id, strategy_id, instrument_id, client_order_id,
            venue_order_id, account_id, position_id, last_trade_id,
            order_type, order_side, quantity, time_in_force,
            filled_qty, avg_px, status, init_id, ts_init, ts_last,
            liquidity_side
        ) VALUES (
            %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(client_order_id)s,
            %(venue_order_id)s, %(account_id)s, %(position_id)s, %(last_trade_id)s,
            %(order_type)s, %(order_side)s, %(quantity)s, %(time_in_force)s,
            %(filled_qty)s, %(avg_px)s, %(status)s, %(init_id)s, %(ts_init)s, %(ts_last)s,
            %(liquidity_side)s
        )
        ON CONFLICT (id) DO UPDATE SET
            venue_order_id = COALESCE(EXCLUDED.venue_order_id, "order".venue_order_id),
            position_id = COALESCE(EXCLUDED.position_id, "order".position_id),
            last_trade_id = EXCLUDED.last_trade_id,
            filled_qty = EXCLUDED.filled_qty,
            avg_px = EXCLUDED.avg_px,
            status = EXCLUDED.status,
            liquidity_side = COALESCE(EXCLUDED.liquidity_side, "order".liquidity_side),
            ts_last = GREATEST("order".ts_last::bigint, EXCLUDED.ts_last::bigint)::text
        """,
        {
            "id": p["client_order_id"],
            "trader_id": p.get("trader_id"),
            "strategy_id": p["strategy_id"],
            "instrument_id": p.get("instrument_id"),
            "client_order_id": p["client_order_id"],
            "venue_order_id": p.get("venue_order_id"),
            "account_id": p.get("account_id"),
            "position_id": p.get("position_id"),
            "last_trade_id": p.get("trade_id"),
            "order_type": p.get("order_type") or "MARKET",
            "order_side": p.get("order_side") or "BUY",
            "quantity": _maybe_str(p.get("quantity")) or _maybe_str(p.get("last_qty")) or "0",
            "time_in_force": p.get("time_in_force") or "GTC",
            "filled_qty": _maybe_str(p.get("last_qty")),
            "avg_px": _maybe_float(p.get("last_px")),
            "status": "FILLED",  # NT-core emits one Filled per partial; we'd need cumulative quantity to detect partials. Treat each Filled as terminal for that fill.
            "init_id": p.get("event_id") or p["client_order_id"],
            "ts_init": str(p.get("ts_init", 0)),
            "ts_last": str(p.get("ts_event", p.get("ts_init", 0))),
            "liquidity_side": p.get("liquidity_side"),
        },
    )
    # Trade row — auto-id (sequence). Idempotent on replay: the partial
    # unique index ux_trade_venue_id (init/33) gates this on
    # (instrument_id, venue_trade_id) when venue_trade_id IS NOT NULL.
    # Rows with NULL venue_trade_id can still duplicate on replay — there
    # is no logical key to dedupe against in that case.
    cur.execute(
        """
        INSERT INTO "trade" (
            instrument_id, price, quantity, aggressor_side, venue_trade_id,
            ts_event, ts_init
        ) VALUES (
            %(instrument_id)s, %(price)s, %(quantity)s, %(aggressor_side)s, %(venue_trade_id)s,
            %(ts_event)s, %(ts_init)s
        )
        ON CONFLICT (instrument_id, venue_trade_id) WHERE venue_trade_id IS NOT NULL
        DO NOTHING
        """,
        {
            "instrument_id": p.get("instrument_id"),
            "price": _maybe_str(p.get("last_px")) or "0",
            "quantity": _maybe_str(p.get("last_qty")) or "0",
            # NT-core's liquidity_side TAKER means our order was the aggressor.
            "aggressor_side": _liquidity_to_aggressor(p.get("liquidity_side"), p.get("order_side")),
            "venue_trade_id": _maybe_str(p.get("trade_id")),
            "ts_event": str(p.get("ts_event", 0)),
            "ts_init": str(p.get("ts_init", 0)),
        },
    )


def _on_terminal(p: dict, et: str, cur) -> None:
    status = et.replace("Order", "").upper()  # OrderCanceled → CANCELED
    # Upsert: if the row is missing (out-of-order terminal before init/accepted),
    # insert a minimal stub so the terminal status is never silently lost.
    cur.execute(
        """
        INSERT INTO "order" (
            id, trader_id, strategy_id, instrument_id, client_order_id,
            account_id, order_type, order_side, quantity, time_in_force,
            status, init_id, ts_init, ts_last
        ) VALUES (
            %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(client_order_id)s,
            %(account_id)s, %(order_type)s, %(order_side)s, %(quantity)s, %(time_in_force)s,
            %(status)s, %(init_id)s, %(ts_init)s, %(ts_last)s
        )
        ON CONFLICT (id) DO UPDATE SET
            status  = EXCLUDED.status,
            ts_last = GREATEST("order".ts_last::bigint, EXCLUDED.ts_last::bigint)::text
        """,
        {
            "id": p["client_order_id"],
            "trader_id": p.get("trader_id"),
            "strategy_id": p.get("strategy_id"),
            "instrument_id": p.get("instrument_id"),
            "client_order_id": p["client_order_id"],
            "account_id": p.get("account_id"),
            "order_type": p.get("order_type") or "MARKET",
            "order_side": p.get("order_side") or "BUY",
            "quantity": _maybe_str(p.get("quantity")) or "0",
            "time_in_force": p.get("time_in_force") or "GTC",
            "status": status,
            "init_id": p.get("event_id") or p["client_order_id"],
            "ts_init": str(p.get("ts_init", 0)),
            "ts_last": str(p.get("ts_event", p.get("ts_init", 0))),
        },
    )


def _on_modified(p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "order"
           SET quantity = COALESCE(%(quantity)s, quantity),
               price = COALESCE(%(price)s, price),
               ts_last = GREATEST(ts_last::bigint, %(ts_event)s::bigint)::text
         WHERE id = %(client_order_id)s
        """,
        {
            "client_order_id": p["client_order_id"],
            "quantity": _maybe_str(p.get("quantity")),
            "price": _maybe_str(p.get("price")),
            "ts_event": str(p.get("ts_event", 0)),
        },
    )


# ─── helpers ────────────────────────────────────────────────────────────────

def _maybe_str(v):
    if v is None:
        return None
    return str(v)


def _maybe_float(v):
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _coerce_bool(v):
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("true", "1", "yes")


def _liquidity_to_aggressor(liq, order_side):
    """NT-core's `aggressor_side` enum: BUYER, SELLER, NONE.

    A TAKER fill on our BUY order means we crossed the bid-side aggressively
    → we were the BUYER (aggressor). MAKER means we sat as a resting order
    and someone else hit us — they're the aggressor on the opposite side.
    """
    if not liq:
        return None
    liq_u = liq.upper()
    side_u = (order_side or "").upper()
    if liq_u == "TAKER":
        return "BUYER" if side_u == "BUY" else "SELLER" if side_u == "SELL" else "NONE"
    if liq_u == "MAKER":
        return "SELLER" if side_u == "BUY" else "BUYER" if side_u == "SELL" else "NONE"
    return "NONE"
