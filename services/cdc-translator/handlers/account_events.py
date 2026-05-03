"""
Account event handler — projects NT-core AccountState events into the
canonical "account" + "account_event" PG tables.

Topic shape: `events.account.state` (and similar variants).

Common payload fields:
    account_id    : str  e.g. "BINANCE-SPOT-master"
    account_type  : str  CASH | MARGIN | BETTING
    base_currency : str  e.g. "USDT"
    balances      : list of {currency, total, free, locked}
    margins       : list of {instrument_id, initial, maintenance}
    is_reported   : bool
    ts_event      : int  nanoseconds
"""
from __future__ import annotations

import json
import logging

log = logging.getLogger("cdc.account")


def handle(topic: str, payload: dict, cur) -> None:
    account_id = payload.get("account_id")
    if not account_id:
        log.warning("[cdc.account] missing account_id on topic=%s", topic)
        return

    # Always log the raw event into "account_event" for full audit trail.
    cur.execute(
        """
        INSERT INTO "account_event" (
            id, account_id, ts_event, payload
        ) VALUES (
            %(event_id)s, %(account_id)s, %(ts_event)s, %(payload)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "event_id": payload.get("event_id") or f"{account_id}:{payload.get('ts_event', 0)}",
            "account_id": account_id,
            "ts_event": payload.get("ts_event"),
            "payload": _payload_blob(payload),
        },
    )

    # Upsert the current account snapshot.
    cur.execute(
        """
        INSERT INTO "account" (
            id, account_type, base_currency, is_reported,
            ts_event, ts_last
        ) VALUES (
            %(id)s, %(account_type)s, %(base_currency)s, %(is_reported)s,
            %(ts_event)s, %(ts_event)s
        )
        ON CONFLICT (id) DO UPDATE
            SET base_currency = EXCLUDED.base_currency,
                is_reported = EXCLUDED.is_reported,
                ts_last = GREATEST("account".ts_last, EXCLUDED.ts_last)
        """,
        {
            "id": account_id,
            "account_type": payload.get("account_type"),
            "base_currency": payload.get("base_currency"),
            "is_reported": payload.get("is_reported", False),
            "ts_event": payload.get("ts_event"),
        },
    )


def _payload_blob(payload: dict) -> str:
    try:
        return json.dumps(payload, default=str)
    except Exception:
        return "{}"
