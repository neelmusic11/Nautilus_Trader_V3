"""
Account event handler — projects NT-core AccountState events into the
canonical "account" + "account_event" PG tables.

Real payload (v1.224.0):
    type           : str  AccountState
    account_id     : str  e.g. BINANCE-SPOT-master
    account_type   : str  CASH | MARGIN | BETTING
    base_currency  : str | None
    balances       : list[dict]  [{type, total, locked, free, currency}, ...]
    margins        : list[dict]
    reported       : bool
    info           : dict
    event_id       : str  UUID
    ts_event       : int  nanoseconds
    ts_init        : int  nanoseconds

Canonical schema:

  "account" — id is the only column; just upsert the id.

  "account_event" — id, kind, account_id, base_currency,
    balances (jsonb), margins (jsonb), is_reported, ts_event, ts_init
"""
from __future__ import annotations

import json
import logging

from . import _fk

log = logging.getLogger("cdc.account")


def handle(payload: dict, cur) -> None:
    et = payload.get("type")
    if et != "AccountState":
        # Some event variants we may see but don't model: AccountStateChanged
        # (renamed historically). Skip silently.
        log.debug("[cdc.account] unhandled event type=%s", et)
        return

    account_id = payload.get("account_id")
    if not account_id:
        log.debug("[cdc.account] missing account_id")
        return

    # FK: account, currency (base_currency may reference one)
    _fk.upsert_account_stub(cur, account_id)
    base_currency = payload.get("base_currency")
    _fk.upsert_currency_stub(cur, base_currency)

    # account_event row — full audit trail of every state change
    cur.execute(
        """
        INSERT INTO "account_event" (
            id, kind, account_id, base_currency,
            balances, margins, is_reported,
            ts_event, ts_init
        ) VALUES (
            %(id)s, %(kind)s, %(account_id)s, %(base_currency)s,
            %(balances)s::jsonb, %(margins)s::jsonb, %(is_reported)s,
            %(ts_event)s, %(ts_init)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "id": payload.get("event_id") or f"{account_id}:{payload.get('ts_event', 0)}",
            "kind": "AccountState",
            "account_id": account_id,
            "base_currency": base_currency,
            "balances": json.dumps(payload.get("balances") or [], default=str),
            "margins": json.dumps(payload.get("margins") or [], default=str),
            "is_reported": _coerce_bool(payload.get("reported", payload.get("is_reported"))),
            "ts_event": str(payload.get("ts_event", 0)),
            "ts_init": str(payload.get("ts_init", 0)),
        },
    )


def _coerce_bool(v):
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("true", "1", "yes")
