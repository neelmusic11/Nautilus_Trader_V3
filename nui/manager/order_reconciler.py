"""Broker open-order reconciliation primitives.

Pure classification lives here so live cancellation stays a separate,
feature-gated step in the manager background loop.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

try:
    from strategies.shared.symbol_normalization import normalize_logical_symbol
except Exception:  # pragma: no cover - manager can run without strategies package
    def normalize_logical_symbol(value: str) -> str:
        raw = str(value or "").upper().strip()
        if "." in raw:
            raw = raw.split(".", 1)[0]
        if "-" in raw:
            raw = raw.split("-", 1)[0]
        if raw.endswith("USDT"):
            raw = raw[:-4]
        if raw.startswith("1000000"):
            return raw[7:]
        if raw.startswith("1000"):
            return raw[4:]
        if raw.startswith("1M"):
            return raw[2:]
        return raw


CONDITIONAL_ORDER_TYPES = frozenset({
    "STOP",
    "STOP_MARKET",
    "STOP_LOSS",
    "STOP_LOSS_LIMIT",
    "TAKE_PROFIT",
    "TAKE_PROFIT_MARKET",
    "TRAILING_STOP_MARKET",
})

ORDER_TAG_TO_STRATEGY_ID = {
    "AT": "at_v11_ho_binance_nt",
    "S3": "s3_machete_v8b_binance_nt",
    "S4": "s4_ralli_v1_binance_nt",
    "S5": "s5_elliotv5ho_30m_binance_nt",
    "S8": "s8_elliotv5ho_5m_binance_nt",
    "S11": "ns4dca_ctl_binance_nt",
    "N4": "ns4dca_ctl_binance_nt",
}


# V4-PF3.3 — the native order lifecycle is evidence, not a replacement book.
PF33_NATIVE_ORDER_PHASES = frozenset({
    "intent_recorded",
    "submitted",
    "acknowledged",
    "partially_filled",
    "filled",
    "cancel_pending",
    "cancelled",
    "protection_pending",
    "protected",
})
PF33_ACTIVE_PROTECTION_STATUSES = frozenset(
    {"ACTIVE", "ACCEPTED", "OPEN", "PROTECTED", "WORKING"}
)


def _native_evidence_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    include_phase: bool = False,
    include_position_id: bool = False,
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in rows or ():
        if not isinstance(raw, Mapping):
            raise ValueError("native state rows must be mappings")
        native_id = str(raw.get("native_id") or "").strip()
        status = str(raw.get("status") or "").strip().upper()
        if not native_id or not status:
            raise ValueError("native state rows require native_id and status")
        if native_id in seen:
            raise ValueError(f"duplicate native state id: {native_id}")
        seen.add(native_id)
        item = {"native_id": native_id, "status": status}
        if include_phase and raw.get("phase") is not None:
            phase = str(raw["phase"]).strip().lower()
            if phase not in PF33_NATIVE_ORDER_PHASES:
                raise ValueError(f"unknown_order_phase: {phase!r}")
            item["phase"] = phase
        if include_position_id and raw.get("position_native_id") is not None:
            position_native_id = str(raw["position_native_id"]).strip()
            if not position_native_id:
                raise ValueError("protection position_native_id cannot be empty")
            item["position_native_id"] = position_native_id
        normalized.append(item)
    return normalized


def build_native_state_evidence(
    *,
    order_phase: str,
    native_orders: Iterable[Mapping[str, Any]],
    native_positions: Iterable[Mapping[str, Any]],
    native_protection: Iterable[Mapping[str, Any]],
    pending_commands: Iterable[Mapping[str, Any]],
    reconciliation_complete: bool,
    generation: str,
) -> dict[str, Any]:
    """Build immutable, native-only restart evidence without venue/database I/O.

    The output intentionally carries native identifiers and statuses only.  It
    does not expose quantities, prices, PnL or a derived position book; those
    remain NautilusTrader/native projections and later accounting authorities.
    """
    phase = str(order_phase or "").strip().lower()
    if phase not in PF33_NATIVE_ORDER_PHASES:
        raise ValueError(f"unknown_order_phase: {phase!r}")
    if not isinstance(reconciliation_complete, bool):
        raise ValueError("reconciliation_complete must be boolean")
    normalized_generation = str(generation or "").strip()
    if not normalized_generation:
        raise ValueError("generation is required")

    orders = _native_evidence_rows(native_orders, include_phase=True)
    positions = _native_evidence_rows(native_positions)
    protection = _native_evidence_rows(
        native_protection,
        include_position_id=True,
    )
    commands = _native_evidence_rows(pending_commands)
    uncertain_statuses = {"PENDING", "DISPATCHED", "UNCERTAIN"}
    uncertain_commands = sum(
        row["status"] in uncertain_statuses for row in commands
    )
    return {
        "authority": "nautilus_trader",
        "position_authority": "nautilus_trader",
        "protection_authority": "nautilus_trader",
        "order_phase": phase,
        "generation": normalized_generation,
        "orders": orders,
        "positions": positions,
        "protection": protection,
        "pending_commands": commands,
        "uncertain_commands": uncertain_commands,
        "reconciliation_complete": reconciliation_complete,
        "complete": reconciliation_complete,
    }


def evaluate_native_protection_coverage(
    *,
    native_positions: Iterable[Mapping[str, Any]],
    native_protection: Iterable[Mapping[str, Any]],
    reconciliation_complete: bool,
    generation: str,
    authority: str = "nautilus_trader",
) -> dict[str, Any]:
    """Return fail-closed native protection coverage for every open leg.

    The inputs are already-native observations supplied by a future
    reconciliation adapter.  This pure helper retains native identifiers and
    statuses only; it does not infer quantities, create protection orders,
    cancel anything, contact a venue or persist a recovery decision.
    """

    normalized_generation = str(generation or "").strip()
    result = {
        "outcome": "blocked",
        "reason": "native_authority_required",
        "authority": "nautilus_trader",
        "protection_authority": "nautilus_trader",
        "generation": normalized_generation,
        "complete": False,
        "all_legs_qualified": False,
        "required_position_ids": [],
        "qualified_position_ids": [],
        "missing_position_ids": [],
        "venue_mutation": False,
    }
    if authority != "nautilus_trader":
        return result
    if not isinstance(reconciliation_complete, bool) or not reconciliation_complete:
        result["reason"] = "reconciliation_incomplete"
        return result
    if not normalized_generation:
        result["reason"] = "fresh_reconciliation_generation_required"
        return result

    try:
        positions = _native_evidence_rows(native_positions)
        protection = _native_evidence_rows(native_protection, include_position_id=True)
    except (TypeError, ValueError):
        result["reason"] = "invalid_protection_evidence"
        return result

    required_ids = [row["native_id"] for row in positions]
    active_by_position = {
        row.get("position_native_id")
        for row in protection
        if (
            row.get("position_native_id")
            and row["status"] in PF33_ACTIVE_PROTECTION_STATUSES
        )
    }
    qualified_ids = [position_id for position_id in required_ids if position_id in active_by_position]
    missing_ids = [position_id for position_id in required_ids if position_id not in active_by_position]
    result.update(
        {
            "required_position_ids": required_ids,
            "qualified_position_ids": qualified_ids,
            "missing_position_ids": missing_ids,
            "complete": not missing_ids,
            "all_legs_qualified": not missing_ids,
        }
    )
    if missing_ids:
        result["reason"] = "protection_missing_for_native_leg"
        return result
    result["outcome"] = "attested"
    result["reason"] = "every_native_leg_protected"
    return result


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def _symbol(value: Any) -> str:
    return normalize_logical_symbol(str(value or "")).upper()


def _direction(row: Mapping[str, Any]) -> str:
    direction = str(row.get("direction") or row.get("position_side") or "").lower()
    if direction in {"long", "short"}:
        return direction
    pos_dir = row.get("pos_dir")
    if pos_dir is not None:
        try:
            return "long" if int(pos_dir) >= 1 else "short"
        except (TypeError, ValueError):
            pass
    side = str(row.get("side") or "").upper()
    return "short" if side in {"SELL", "SHORT", "2"} else "long"


def _protected_direction(order: Mapping[str, Any]) -> str:
    side = str(order.get("side") or "").upper()
    if side == "BUY":
        return "short"
    return "long"


def _order_type(order: Mapping[str, Any]) -> str:
    return str(order.get("type") or order.get("orderType") or order.get("order_type") or "").upper()


def _client_order_id(order: Mapping[str, Any]) -> str:
    return str(order.get("clientOrderId") or order.get("clientAlgoId") or order.get("client_order_id") or "")


def _venue_order_id(order: Mapping[str, Any]) -> str:
    return str(order.get("orderId") or order.get("algoId") or order.get("venue_order_id") or "")


def _is_conditional(order: Mapping[str, Any]) -> bool:
    kind = _order_type(order)
    return (
        kind in CONDITIONAL_ORDER_TYPES
        or _truthy(order.get("reduceOnly"))
        or _truthy(order.get("closePosition"))
    )


def _order_rank(order: Mapping[str, Any]) -> tuple[int, str]:
    for key in ("algoId", "orderId", "venue_order_id"):
        value = order.get(key)
        try:
            return int(str(value)), str(value)
        except (TypeError, ValueError):
            pass
    return 0, _client_order_id(order)


def _strategy_from_text(value: Any) -> str | None:
    text = str(value or "")
    upper = text.upper()
    for tag, strategy_id in ORDER_TAG_TO_STRATEGY_ID.items():
        if f"NT-{tag}" in upper or upper.endswith(f"-{tag}") or f"_{tag}_" in upper:
            return strategy_id
    lower = text.lower()
    for strategy_id in ORDER_TAG_TO_STRATEGY_ID.values():
        if lower == strategy_id or strategy_id.replace("_binance_nt", "") in lower:
            return strategy_id
    if "machete" in lower or lower.endswith("-s3"):
        return ORDER_TAG_TO_STRATEGY_ID["S3"]
    if "ralli" in lower or lower.endswith("-s4"):
        return ORDER_TAG_TO_STRATEGY_ID["S4"]
    if "elliotv5ho_30m" in lower or lower.endswith("-s5"):
        return ORDER_TAG_TO_STRATEGY_ID["S5"]
    if "elliotv5ho_5m" in lower or lower.endswith("-s8"):
        return ORDER_TAG_TO_STRATEGY_ID["S8"]
    if "adaptive" in lower or lower.endswith("-at"):
        return ORDER_TAG_TO_STRATEGY_ID["AT"]
    if "newstrategy4dca" in lower or lower.endswith("-n4"):
        return ORDER_TAG_TO_STRATEGY_ID["N4"]
    return None


def _owner_from_evidence(
    order: Mapping[str, Any],
    order_events_by_client: Mapping[str, set[str]],
    order_events_by_venue: Mapping[str, set[str]],
) -> tuple[str | None, str]:
    candidates: set[str] = set()
    cid = _client_order_id(order)
    venue_oid = _venue_order_id(order)
    tagged = _strategy_from_text(cid)
    if tagged:
        candidates.add(tagged)
    candidates.update(order_events_by_client.get(cid, set()))
    candidates.update(order_events_by_venue.get(venue_oid, set()))
    if len(candidates) == 1:
        return next(iter(candidates)), "owner resolved from client/order event evidence"
    if len(candidates) > 1:
        return None, f"conflicting owner evidence: {sorted(candidates)}"
    return None, "owner could not be resolved"


def _event_owner_sets(order_events: Iterable[Mapping[str, Any]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    by_client: dict[str, set[str]] = defaultdict(set)
    by_venue: dict[str, set[str]] = defaultdict(set)
    for row in order_events or ():
        owner = _strategy_from_text(row.get("strategy_id"))
        if not owner:
            continue
        client_id = str(row.get("client_order_id") or row.get("clientOrderId") or "")
        venue_id = str(row.get("venue_order_id") or row.get("orderId") or "")
        if client_id:
            by_client[client_id].add(owner)
        if venue_id:
            by_venue[venue_id].add(owner)
    return by_client, by_venue


def _active_trade_keys(rows: Iterable[Mapping[str, Any]]) -> set[tuple[str, str, str]]:
    keys: set[tuple[str, str, str]] = set()
    for row in rows or ():
        if str(row.get("status") or "open").lower() != "open":
            continue
        strategy_id = str(row.get("strategy_id") or "")
        symbol = _symbol(row.get("logical_symbol") or row.get("symbol") or row.get("instrument_id"))
        direction = _direction(row)
        if strategy_id and symbol and direction in {"long", "short"}:
            keys.add((strategy_id, symbol, direction))
    return keys


def _active_core_position_map(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    positions: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows or ():
        if row.get("is_open") is False:
            continue
        strategy_id = str(row.get("strategy_id") or "")
        symbol = _symbol(row.get("logical_symbol") or row.get("symbol") or row.get("instrument_id"))
        direction = _direction(row)
        if strategy_id and symbol and direction in {"long", "short"}:
            positions[(strategy_id, symbol, direction)] = dict(row)
    return positions


def _broker_position_keys(rows: Iterable[Mapping[str, Any]]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for row in rows or ():
        symbol = _symbol(row.get("logical_symbol") or row.get("symbol") or row.get("venue_symbol"))
        direction = _direction(row)
        if symbol and direction in {"long", "short"}:
            keys.add((symbol, direction))
    return keys


def classify_open_orders(
    *,
    broker_orders: Iterable[Mapping[str, Any]],
    live_trades: Iterable[Mapping[str, Any]],
    order_events: Iterable[Mapping[str, Any]],
    broker_positions: Iterable[Mapping[str, Any]],
    core_positions: Iterable[Mapping[str, Any]] | None = None,
    current_strategy_id: str | None = None,
) -> list[dict[str, Any]]:
    """Classify broker open orders into safe reconciliation actions."""
    event_by_client, event_by_venue = _event_owner_sets(order_events)
    active_trades = _active_trade_keys(live_trades)
    active_core_positions = _active_core_position_map(core_positions or ())
    active_trade_symbols = {(symbol, direction) for _, symbol, direction in active_trades}
    active_core_symbols = {(symbol, direction) for _, symbol, direction in active_core_positions}
    broker_position_keys = _broker_position_keys(broker_positions)
    rows: list[dict[str, Any]] = []
    contexts: list[dict[str, Any]] = []

    for raw_order in broker_orders or ():
        order = dict(raw_order)
        symbol = _symbol(order.get("symbol") or order.get("instrument_id"))
        direction = _protected_direction(order)
        owner, owner_reason = _owner_from_evidence(order, event_by_client, event_by_venue)
        is_conditional = _is_conditional(order)
        owner_active = bool(owner and (owner, symbol, direction) in active_trades)
        core_match = active_core_positions.get((owner, symbol, direction)) if owner else None
        core_active = bool(core_match)
        broker_only_active = bool(
            owner
            and (symbol, direction) in broker_position_keys
            and (symbol, direction) not in active_trade_symbols
            and (symbol, direction) not in active_core_symbols
        )
        active_match = owner_active or core_active or broker_only_active
        contexts.append({
            "order": order,
            "symbol": symbol,
            "direction": direction,
            "owner": owner,
            "owner_reason": owner_reason,
            "is_conditional": is_conditional,
            "active_match": active_match,
            "core_position": core_match,
        })

    newest_active_protection: dict[tuple[str, str, str, str], tuple[int, str]] = {}
    for ctx in contexts:
        owner = ctx["owner"]
        if not (ctx["is_conditional"] and ctx["active_match"] and owner):
            continue
        key = (owner, ctx["symbol"], ctx["direction"], _order_type(ctx["order"]))
        rank = _order_rank(ctx["order"])
        if rank > newest_active_protection.get(key, (-1, "")):
            newest_active_protection[key] = rank

    for ctx in contexts:
        order = ctx["order"]
        symbol = ctx["symbol"]
        direction = ctx["direction"]
        owner = ctx["owner"]
        owner_reason = ctx["owner_reason"]
        is_conditional = ctx["is_conditional"]
        classification = "UNKNOWN_OWNER"
        proposed_action = "manual_review"
        severity = "WARN"
        reason = owner_reason

        if not is_conditional:
            classification = "ENTRY_OR_WORKING_ORDER"
            reason = "open order is not a conditional/protective order"
        elif owner is None:
            classification = "UNKNOWN_OWNER"
        elif current_strategy_id and owner != current_strategy_id:
            classification = "FOREIGN_STRATEGY_ORDER"
            reason = "order belongs to another strategy on the shared account"
        elif ctx["active_match"]:
            protection_key = (owner, symbol, direction, _order_type(order))
            if _order_rank(order) == newest_active_protection.get(protection_key):
                classification = "PROTECTED_OPEN_POSITION"
                proposed_action = "keep"
                severity = "INFO"
                reason = "newest conditional order protects an active position"
            else:
                classification = "OWNED_ORPHAN_CONDITIONAL"
                proposed_action = "cancel_candidate"
                reason = "older duplicate conditional order for an active position"
        else:
            classification = "OWNED_ORPHAN_CONDITIONAL"
            proposed_action = "cancel_candidate"
            reason = "owned conditional order has no matching active position"

        rows.append({
            "account_type": str(order.get("account_type") or "futures"),
            "venue_symbol": str(order.get("symbol") or order.get("instrument_id") or "").upper(),
            "symbol": symbol,
            "direction": direction,
            "side": str(order.get("side") or ""),
            "order_type": _order_type(order),
            "status": str(order.get("status") or ""),
            "quantity": str(order.get("origQty") or order.get("quantity") or ""),
            "price": str(order.get("price") or ""),
            "stop_price": str(order.get("stopPrice") or order.get("triggerPrice") or order.get("trigger_price") or ""),
            "client_order_id": _client_order_id(order),
            "venue_order_id": _venue_order_id(order),
            "is_algo_order": _truthy(order.get("is_algo_order")),
            "owner_strategy_id": owner,
            "classification": classification,
            "proposed_action": proposed_action,
            "severity": severity,
            "reason": reason,
            "core_position": ctx.get("core_position"),
            "raw_order": order,
        })
    return rows


def execute_cancel_candidates(
    rows: Iterable[Mapping[str, Any]],
    *,
    cancel_enabled: bool,
    cancel_order,
) -> dict[str, int]:
    """Cancel only rows classified as owned orphan conditionals.

    ``cancel_order`` is injected so tests can assert the exact call and the
    manager can provide ``venue_binance.cancel_open_order`` in live mode.
    """
    summary = {"attempted": 0, "cancelled": 0, "failed": 0, "skipped": 0}
    for row in rows or ():
        if row.get("classification") != "OWNED_ORPHAN_CONDITIONAL" or row.get("proposed_action") != "cancel_candidate":
            summary["skipped"] += 1
            continue
        if not cancel_enabled:
            summary["skipped"] += 1
            continue
        summary["attempted"] += 1
        result = cancel_order(
            account_type=str(row.get("account_type") or "futures"),
            symbol=str(row.get("venue_symbol") or row.get("symbol") or "").upper(),
            order_id=str(row.get("venue_order_id") or ""),
            orig_client_order_id=str(row.get("client_order_id") or ""),
            is_algo_order=bool(row.get("is_algo_order")),
        )
        if result is None:
            summary["failed"] += 1
        else:
            summary["cancelled"] += 1
    return summary


def fetch_live_trade_rows(db) -> list[dict[str, Any]]:
    rows = db.execute(
        """
        SELECT id, strategy_id, symbol, direction, pos_dir, status, qty,
               nt_position_id, opening_order_id, closing_order_id
        FROM live_trades
        WHERE status = 'open'
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_latest_core_position_rows(db) -> list[dict[str, Any]]:
    try:
        probe = db.execute("SELECT to_regclass('public.nt_core_position_snapshots') AS core_table").fetchone()
    except Exception:
        return []
    if not probe or not probe["core_table"]:
        return []
    rows = db.execute(
        """
        WITH latest AS (
            SELECT DISTINCT ON (strategy_id, nt_position_id)
                strategy_id,
                account_id,
                venue,
                instrument_id,
                nt_position_id,
                side,
                signed_qty,
                quantity,
                avg_px_open,
                unrealized_pnl,
                total_pnl,
                is_open,
                created_at
            FROM nt_core_position_snapshots
            ORDER BY strategy_id, nt_position_id, created_at DESC
        )
        SELECT *
        FROM latest
        WHERE is_open = TRUE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_recent_order_event_rows(db, *, limit: int = 5000) -> list[dict[str, Any]]:
    rows = db.execute(
        """
        SELECT strategy_id, instrument_id, client_order_id, venue_order_id,
               side, order_type, tags, created_at
        FROM order_events
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (max(1, int(limit)),),
    ).fetchall()
    return [dict(row) for row in rows]


def _action_type(classification: str) -> str:
    return {
        "PROTECTED_OPEN_POSITION": "OPEN_ORDER_PROTECTED_OPEN_POSITION",
        "OWNED_ORPHAN_CONDITIONAL": "OPEN_ORDER_OWNED_ORPHAN_CONDITIONAL",
        "FOREIGN_STRATEGY_ORDER": "OPEN_ORDER_FOREIGN_STRATEGY_ORDER",
        "UNKNOWN_OWNER": "OPEN_ORDER_UNKNOWN_OWNER",
        "ENTRY_OR_WORKING_ORDER": "OPEN_ORDER_ENTRY_OR_WORKING_ORDER",
        "BROKER_ABSENT_CACHE_OPEN": "OPEN_ORDER_BROKER_ABSENT_CACHE_OPEN",
    }.get(classification, "OPEN_ORDER_RECONCILED")


def _nt_state_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    core_position = row.get("core_position")
    if not isinstance(core_position, Mapping):
        return {}
    return {
        "source": "nt_core_position_snapshots",
        "matched": True,
        "nt_position_id": core_position.get("nt_position_id"),
        "quantity": str(core_position.get("quantity") or ""),
        "unrealized_pnl": str(core_position.get("unrealized_pnl") or ""),
    }


def persist_reconciliation_rows(
    db,
    *,
    cycle_id: str,
    rows: Iterable[Mapping[str, Any]],
    summary: Mapping[str, Any],
) -> int:
    count = 0
    now = datetime.now(timezone.utc)
    db.execute(
        """
        INSERT INTO reconciliation_log (
            strategy_id, cycle_id, symbol, direction, action_type, severity,
            binance_state, pg_state, nt_state, expected_update, resolved, reason,
            created_at
        )
        VALUES (?,?,?,?,?,?,?::jsonb,?::jsonb,?::jsonb,?::jsonb,?,?,?)
        """,
        (
            "broker_account",
            cycle_id,
            "ACCOUNT",
            "n/a",
            "OPEN_ORDER_RECONCILE_SUMMARY",
            "INFO" if not summary.get("error") else "WARN",
            json.dumps(dict(summary), sort_keys=True),
            json.dumps({}),
            json.dumps({}),
            json.dumps({"mode": summary.get("mode", "observe")}, sort_keys=True),
            not bool(summary.get("error")),
            str(summary.get("reason") or "broker open-order reconciliation cycle"),
            now,
        ),
    )
    count += 1
    for row in rows:
        classification = str(row.get("classification") or "")
        db.execute(
            """
            INSERT INTO reconciliation_log (
                strategy_id, cycle_id, symbol, direction, action_type, severity,
                binance_state, pg_state, nt_state, expected_update, resolved, reason,
                created_at
            )
            VALUES (?,?,?,?,?,?,?::jsonb,?::jsonb,?::jsonb,?::jsonb,?,?,?)
            """,
            (
                str(row.get("owner_strategy_id") or "broker_account"),
                cycle_id,
                str(row.get("symbol") or "UNKNOWN"),
                str(row.get("direction") or "n/a"),
                _action_type(classification),
                str(row.get("severity") or "WARN"),
                json.dumps(row.get("raw_order") or {}, sort_keys=True, default=str),
                json.dumps({"owner_strategy_id": row.get("owner_strategy_id")}, sort_keys=True),
                json.dumps(_nt_state_from_row(row), sort_keys=True, default=str),
                json.dumps({
                    "classification": classification,
                    "proposed_action": row.get("proposed_action"),
                    "client_order_id": row.get("client_order_id"),
                    "venue_order_id": row.get("venue_order_id"),
                    "venue_symbol": row.get("venue_symbol"),
                    "is_algo_order": row.get("is_algo_order"),
                    "order_type": row.get("order_type"),
                    "side": row.get("side"),
                    "quantity": row.get("quantity"),
                    "stop_price": row.get("stop_price"),
                }, sort_keys=True, default=str),
                classification not in {"UNKNOWN_OWNER"},
                str(row.get("reason") or ""),
                now,
            ),
        )
        count += 1
    db.commit()
    return count


def run_reconciliation_cycle(
    db,
    *,
    broker_orders: Iterable[Mapping[str, Any]],
    live_trades: Iterable[Mapping[str, Any]],
    order_events: Iterable[Mapping[str, Any]],
    broker_positions: Iterable[Mapping[str, Any]],
    cancel_enabled: bool,
    cancel_order,
    cycle_id: str | None = None,
    core_positions: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    cycle = cycle_id or uuid.uuid4().hex
    rows = classify_open_orders(
        broker_orders=broker_orders,
        live_trades=live_trades,
        order_events=order_events,
        broker_positions=broker_positions,
        core_positions=core_positions,
    )
    cancel_summary = execute_cancel_candidates(
        rows,
        cancel_enabled=cancel_enabled,
        cancel_order=cancel_order,
    )
    classifications = Counter(str(row.get("classification") or "") for row in rows)
    summary = {
        "cycle_id": cycle,
        "mode": "cancel" if cancel_enabled else "observe",
        "broker_open_orders": len(rows),
        "classifications": dict(sorted(classifications.items())),
        "cancel_summary": cancel_summary,
    }
    persisted = persist_reconciliation_rows(
        db,
        cycle_id=cycle,
        rows=rows,
        summary=summary,
    )
    summary["persisted_rows"] = persisted
    return summary
