"""Trades router — sixth and LAST router in the A3.T1 (AUD-002, LD-5) carve.

Carved last per plan §4.4.1 sequence (auth → admin → sse → system →
strategies → **trades**) because A3.T2 single-writer enforcement also
refactors the trade-mutating endpoints — keeping them in one PR-shaped
unit until both A3.T1.6 and A3.T2 land minimises rebase churn.

Endpoints (13)
--------------

Trade-row read + delete:
  GET    /api/v1/strategies/{sid}/trades                     — list trades
  GET    /api/v1/strategies/{sid}/trades/{trade_id}          — single trade
  DELETE /api/v1/strategies/{sid}/trades/{trade_id}          — 403 (disabled)

Trade-row close + mutate:
  POST   /api/v1/strategies/{sid}/forceexit                  — close one or all
  POST   /api/v1/strategies/{sid}/trades/{trade_id}/reconcile_closed
                                                              — operator repair
  DELETE /api/v1/strategies/{sid}/trades/{trade_id}/open-order
                                                              — cancel pending
  POST   /api/v1/strategies/{sid}/trades/{trade_id}/reload   — refresh from venue
  POST   /api/v1/strategies/{sid}/trades/{trade_id}/modify_stop
                                                              — change SL (DP-28)
  POST   /api/v1/strategies/{sid}/trades/{trade_id}/reduce   — partial exit

Resubmit + reconcile + adopt:
  POST   /api/v1/strategies/{sid}/orders/resubmit            — re-queue rejected
  POST   /api/v1/strategies/{sid}/reconcile                  — per-strategy
  POST   /api/v1/strategies/{sid}/recon/adopt                — adopt unmanaged (DP-29)
  POST   /api/v1/strategies/{sid}/recon/accept               — accept drift (DP-29)

Notable inter-module call: forceexit → enqueue_durable_command
---------------------------------------------------------------

``forceexit`` for ``tradeid='all'`` and per-position close both delegate
to the durable-command-bus enqueue helper (mapped to ``CLOSE_ALL`` /
``CLOSE_POSITION`` actions).  As of A3.T2.0b the helper lives in
``nui/manager/commands.py::enqueue_durable_command`` and is shared with
``routers/strategies_2.py::submit_command``.  No inter-router import.

Pre-A3.T2.0b history: PR #13 originally imported ``submit_command``
directly from ``routers/strategies_2.py`` as a transient fix for the
latent NameError PR #12 left behind.  A3.T2.0b removed that coupling by
extracting the enqueue logic into the shared helper.

Import topology (same pattern as routers/auth.py + admin.py + sse.py + system.py + strategies.py + strategies_2.py)
------------------------------------------------------------------------------------------------------------------

Module load only imports stdlib + fastapi + ``nui.manager.auth`` +
``nui.manager.commands`` (direct: ``_queue_command``,
``_strategy_capability_enabled``, ``_write_audit_log``).  All manager.py
helpers via inline ``from nui.manager import manager as _mgr``:
  pg_trades, _pg_conn, _normalize_operator_retry_symbol, _audit_v3, log
"""
from __future__ import annotations

import json
import time
from typing import Annotated, Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Path as FPath, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from nui.manager.auth import (
    security,
    _SESSION_COOKIE,
    require_csrf_token,
)

from nui.manager.commands import (
    _queue_command,
    _strategy_capability_enabled,
    _write_audit_log,
    enqueue_durable_command,
)

# A3.T2.0b cleanup: the prior inter-router import of submit_command from
# routers/strategies_2.py was the transient coupling PR #13 introduced.
# It is now replaced by the shared ``enqueue_durable_command`` helper in
# nui/manager/commands.py — both routers call it without depending on
# each other.

router = APIRouter(prefix="/api/v1", tags=["trades"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Late-bound wrapper around ``nui.manager.manager._require_authed``."""
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


def _check_strategy_exists_local(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    _auth: dict = Depends(_require_authed_local),
) -> str:
    """Same as routers/strategies.py wrapper."""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute("SELECT 1 FROM strategies WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return sid


# ─────────────────────────────────────────────────────────────────────────────
# Trade row reads + disabled delete
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/strategies/{sid}/trades")
def get_trades(
    status: str = Query("closed"),   # open | closed | all
    limit:  int = Query(500, ge=1, le=5000),   # FIX-06: cap unbounded limit
    offset: int = Query(0, ge=0),
    symbol: Optional[str] = None,
    direction: Optional[str] = None,
    sid: str = Depends(_check_strategy_exists_local),
):
    from nui.manager import manager as _mgr
    # W2-004: All trade reads from PG live_trades.
    rows, total = _mgr.pg_trades.fetch_trades(
        strategy_id=sid,
        status=status,
        limit=limit,
        offset=offset,
        symbol=symbol,
        direction=direction,
    )
    return {"trades": rows, "total": total, "offset": offset, "limit": limit}


@router.get("/strategies/{sid}/trades/{trade_id}")
def get_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    # W2-004: All trade reads from PG live_trades.
    row = _mgr.pg_trades.fetch_trade(sid, trade_id)
    if not row:
        raise HTTPException(404, "Trade not found")
    return row


@router.delete("/strategies/{sid}/trades/{trade_id}")
def delete_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """
    DISABLED — returns HTTP 403.

    Direct DB-row deletion can corrupt the live trade ledger if called on an
    open position. Trade records are managed exclusively by the strategy runtime.
    Use force_exit to close a live position through the command channel instead.
    """
    raise HTTPException(
        status_code=403,
        detail=(
            "Direct trade deletion is disabled. "
            "Use POST /api/v1/strategies/{sid}/forceexit to close an open position."
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Forced exits (delegates to enqueue_durable_command via commands.py)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/strategies/{sid}/forceexit")
def force_exit(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict, _: dict = Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """
    Equivalent to Freqtrade POST /forceexit
    body: {tradeid: int|"all", ordertype: str|null, amount: float|null, price: float|null}
    amount = actual position units for partial exit (not a fraction)

    Implementation notes:
      - tradeid='all' -> CLOSE_ALL durable command
      - tradeid=<id>  -> CLOSE_POSITION durable command (symbol required/resolved)
    """
    from nui.manager import manager as _mgr

    trade_id  = body.get("tradeid")
    ordertype = body.get("ordertype")
    amount    = body.get("amount")
    price     = body.get("price")
    symbol    = str(body.get("symbol") or "").strip().upper()
    allow_unmanaged = bool(body.get("allow_unmanaged", False))

    if (ordertype or "market").lower() == "limit":
        raise HTTPException(status_code=422, detail="limit ordertype not supported for force-exit; use market")

    def _audit_reject(detail: str) -> None:
        try:
            with _mgr.get_db() as db:
                _write_audit_log(
                    db,
                    time.time(),
                    "web_ui",
                    "",
                    sid,
                    "force_exit",
                    json.dumps(body or {}),
                    result="failed",
                    detail=detail,
                    command_id=None,
                )
                db.commit()
        except Exception:
            pass

    if trade_id is None:
        _audit_reject("tradeid missing")
        raise HTTPException(400, "tradeid required (int or 'all')")

    if trade_id == "all":
        cmd_payload: dict[str, object] = {
            "ordertype": ordertype or "market",
        }
        if allow_unmanaged:
            cmd_payload["allow_unmanaged"] = True
        if price is not None:
            cmd_payload["price"] = price
        if amount is not None:
            cmd_payload["amount"] = amount
        command_result = enqueue_durable_command(
            sid=sid,
            action="CLOSE_ALL",
            payload=cmd_payload,
            actor_sub=_.get("sub", "web_ui"),
            pg_conn=_mgr._pg_conn,
        )
        return {
            "result": "Exit command queued for all open trades.",
            "action": "CLOSE_ALL",
            "command": command_result,
        }

    # trade_id-specific close: resolve symbol from payload or live_trades row.
    trade_row = None
    trade_row_id = None
    try:
        trade_row_id = int(trade_id)
        trade_row = _mgr.pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        # 3G-A: a non-integer tradeid is the NT position id string (the dashboard
        # sends it when the live_trades PK isn't on the position object). Resolve
        # it to the integer PK here, in the endpoint, so the downstream lifecycle
        # resolver — which requires a numeric ref (it rejects non-numeric tradeids
        # as malformed, 3G-B) — can target it, and pick up the symbol from the row.
        trade_row_id = None
        nt_pid = str(trade_id or "").strip()
        if nt_pid:
            trade_row = _mgr.pg_trades.fetch_trade_by_nt_position_id(sid, nt_pid)
            if trade_row and trade_row.get("id") is not None:
                trade_row_id = int(trade_row["id"])
    # 3G-A: a per-position close must carry a numeric reference downstream. After
    # the resolution above, trade_row_id is None ONLY when the tradeid was a
    # non-integer that did not resolve to a live trade. Reject clearly here rather
    # than enqueue a close the lifecycle resolver would refuse as malformed (3G-B)
    # — and rather than the older, less specific "missing symbol" 422.
    if trade_row_id is None:
        _audit_reject("per-position force_exit rejected: unresolvable position reference")
        raise HTTPException(
            404,
            "That position could not be found — refresh the page and retry, or "
            "close it on the exchange.",
        )
    if (
        trade_row
        and trade_row_id is not None
        and not str(trade_row.get("nt_position_id") or "").strip()
        and not allow_unmanaged
    ):
        _audit_reject("per-position force_exit rejected: unmanaged trade row (nt_position_id missing)")
        raise HTTPException(
            409,
            (
                "Per-position force_exit rejected: trade row is unmanaged "
                "(nt_position_id missing). Reconcile/match the live position first "
                "or close manually on venue."
            ),
        )
    if not symbol and trade_row:
        symbol = str(trade_row.get("symbol") or "").strip().upper()
    if not symbol:
        _audit_reject("per-position force_exit rejected: missing symbol (unresolvable tradeid)")
        raise HTTPException(
            422,
            "Per-position force_exit requires symbol (or a resolvable integer tradeid).",
        )

    cmd_payload = {
        "symbol": symbol,
        # 3G-A: forward the resolved integer PK (never the raw nt_position_id
        # string) so the lifecycle resolver gets a numeric ref. After the guard
        # above, trade_row_id is always a valid PK here.
        "tradeid": trade_row_id,
        "ordertype": ordertype or "market",
    }
    cmd_payload["trade_row_id"] = trade_row_id
    if price is not None:
        cmd_payload["price"] = price
    if amount is not None:
        cmd_payload["amount"] = amount
    if allow_unmanaged:
        cmd_payload["allow_unmanaged"] = True

    command_result = enqueue_durable_command(
        sid=sid,
        action="CLOSE_POSITION",
        payload=cmd_payload,
        actor_sub=_.get("sub", "web_ui"),
        pg_conn=_mgr._pg_conn,
    )
    return {
        "result": f"Exit command queued for {symbol}.",
        "action": "CLOSE_POSITION",
        "command": command_result,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Operator repair — venue-history-verified close
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/strategies/{sid}/trades/{trade_id}/reconcile_closed")
def reconcile_trade_closed(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    trade_id: int,
    body: dict,
    _=Depends(_require_authed_local),
    _csrf=Depends(require_csrf_token),
):
    """
    Operator repair for orphan/stale PG rows after venue-history verification.

    This endpoint does not place orders. It only marks an already-verified open
    live_trades row closed when Binance account/order history proves the venue
    position is absent, closed, or below min-notional dust. The explicit
    confirm_venue_verified flag is required so accidental UI clicks cannot
    mutate the ledger.
    """
    from nui.manager import manager as _mgr

    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    if not bool(body.get("confirm_venue_verified", False)):
        raise HTTPException(
            status_code=409,
            detail="confirm_venue_verified=true required after Binance history/account verification",
        )

    resolution = str(body.get("resolution") or "").strip().lower()
    allowed = {
        "venue_absent_closed",
        "venue_order_history_closed",
        "dust_below_min_notional",
    }
    if resolution not in allowed:
        raise HTTPException(status_code=422, detail=f"resolution must be one of {sorted(allowed)}")

    trade = _mgr.pg_trades.fetch_trade(sid, int(trade_id))
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    if str(trade.get("status") or "").lower() != "open":
        raise HTTPException(status_code=409, detail="Only open trade rows can be reconciled closed")

    exit_price = body.get("exit_price")
    if exit_price is None:
        exit_price = trade.get("current_price") or trade.get("entry_price")
    try:
        exit_price_f = float(exit_price) if exit_price is not None else None
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="exit_price must be numeric when supplied")
    if exit_price_f is not None and exit_price_f <= 0.0:
        exit_price_f = None

    evidence = {
        "resolution": resolution,
        "symbol": trade.get("symbol"),
        "operator_note": str(body.get("note") or "")[:500],
        "venue_order_id": str(body.get("venue_order_id") or "")[:120],
        "venue_trade_id": str(body.get("venue_trade_id") or "")[:120],
    }

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # OK: writer:operator-venue-verified-close — operator confirms
                # via DP-29 confirm_venue_verified flag that the venue holds no
                # position; this UPDATE marks the row closed.  A3.T2.3 migrates
                # to a nui_commands producer.
                cur.execute(
                    """
                    UPDATE live_trades
                       SET status = 'closed',
                           exit_ts = COALESCE(exit_ts, NOW()),
                           exit_price = COALESCE(%s, exit_price, current_price, entry_price),
                           reason = %s,
                           recon_status = %s,
                           recon_ts = NOW(),
                           pnl_usdt = COALESCE(
                               pnl_usdt,
                               CASE
                                 WHEN COALESCE(%s, exit_price, current_price, entry_price) IS NOT NULL
                                  AND entry_price IS NOT NULL
                                  AND qty IS NOT NULL
                                  AND entry_price > 0
                                  AND COALESCE(%s, exit_price, current_price, entry_price) > 0
                                  AND qty > 0
                                 THEN (
                                   (COALESCE(%s, exit_price, current_price, entry_price) - entry_price) * qty *
                                   CASE
                                     WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
                                     THEN -1 ELSE 1
                                   END
                                 ) - COALESCE(fee_usdt, 0)
                                 ELSE pnl_usdt
                               END
                           )
                     WHERE id = %s
                       AND strategy_id = %s
                       AND status = 'open'
                     RETURNING id, symbol, status, exit_price, pnl_usdt, reason, recon_status
                    """,
                    (
                        exit_price_f,
                        f"operator_reconcile_{resolution}",
                        resolution,
                        exit_price_f,
                        exit_price_f,
                        exit_price_f,
                        int(trade_id),
                        sid,
                    ),
                )
                updated = cur.fetchone()
                if not updated:
                    raise HTTPException(status_code=409, detail="No open row updated")
                # T-P2-07: repointed from the legacy `audit_log` table (0 rows,
                # being retired) to the canonical hash-chained `nui_audit_log`.
                # Inline %s INSERT on THIS atomic PG txn/cursor (NOT the manager
                # `_write_audit_log`, which uses `?` on a different SQLite conn).
                # `ts` is epoch-float → use the column default (EXTRACT(epoch FROM
                # now())), NOT NOW(); the row_hash/prev_hash chain is filled by the
                # aaa_compute_audit_hash DB trigger → repoint is chain-safe.
                #
                # SAVEPOINT-isolated: unlike the trigger-free legacy `audit_log`,
                # nui_audit_log's BEFORE-INSERT hash-chain trigger takes a fleet-wide
                # advisory lock, so this INSERT can fail under contention. Without the
                # savepoint a failure would POISON the transaction — the following
                # commit() would silently become a ROLLBACK, discarding the close
                # UPDATE while the endpoint still returned ok=True (trade left open).
                # The savepoint keeps the audit write best-effort without ever
                # jeopardising the operator's close.
                cur.execute("SAVEPOINT reconcile_audit")
                try:
                    cur.execute(
                        """
                        INSERT INTO nui_audit_log
                            (source, actor, strategy_id, action, payload, result, detail)
                        VALUES ('web_ui', 'web_ui', %s, %s, %s, 'success', %s)
                        """,
                        (
                            sid,
                            "reconcile_trade_closed",
                            json.dumps(evidence),
                            f"live_trades:{trade_id}",
                        ),
                    )
                    cur.execute("RELEASE SAVEPOINT reconcile_audit")
                except Exception as audit_exc:
                    cur.execute("ROLLBACK TO SAVEPOINT reconcile_audit")
                    _mgr.log.warning(f"[RECONCILE] PG audit write failed for trade {trade_id}: {audit_exc}")
            pg_conn.commit()
        return {"ok": True, "trade": dict(updated), "evidence": evidence}
    except HTTPException:
        raise
    except Exception as exc:
        _mgr.log.error(f"[RECONCILE] close repair failed sid={sid} trade_id={trade_id}: {exc}")
        raise HTTPException(status_code=500, detail="Trade reconcile update failed")


# ─────────────────────────────────────────────────────────────────────────────
# Cancel + reload (small command-bus delegates)
# ─────────────────────────────────────────────────────────────────────────────

@router.delete("/strategies/{sid}/trades/{trade_id}/open-order")
def cancel_open_order(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Cancel pending entry/exit order without closing the position. W2-004: PG check."""
    from nui.manager import manager as _mgr
    row = _mgr.pg_trades.fetch_trade(sid, trade_id)
    if not row or row.get("status") != "open":
        raise HTTPException(404, "Trade not found or not open")
    _queue_command(sid, "cancel_order", {"trade_id": trade_id})
    return {"result": f"Cancel order command queued for trade {trade_id}."}


@router.post("/strategies/{sid}/trades/{trade_id}/reload")
def reload_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Reload trade state from exchange."""
    _queue_command(sid, "reload_trade", {"trade_id": trade_id})
    return {"result": f"Reload command queued for trade {trade_id}."}


# ─────────────────────────────────────────────────────────────────────────────
# Modify stop + reduce (DP-28 + symbol-mismatch fail-closed)
# ─────────────────────────────────────────────────────────────────────────────

class ModifyStopRequest(BaseModel):
    new_sl: float


@router.post("/strategies/{sid}/trades/{trade_id}/modify_stop")
def modify_stop(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: str, body: ModifyStopRequest,
                _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Modify the stop-loss level on an open position.

    DP-28: hardened with cap_modify_stop gate, trade row existence + status +
    unmanaged-position checks, and a ±30% LTP sanity guard.
    Strategy-side SDK must handle ``modify_stop``: cancel the current SL order
    and replace at ``new_sl``. ``trade_id`` is the NT position ID.
    """
    from nui.manager import manager as _mgr
    if body.new_sl <= 0:
        raise HTTPException(422, "new_sl must be > 0")
    # Cap gate: strategy must advertise modify_stop capability
    if not _strategy_capability_enabled(sid, "cap_modify_stop"):
        raise HTTPException(409, "Unsupported: cap_modify_stop not enabled for this strategy")
    # Trade row gate: fetch and validate
    try:
        trade_row_id = int(trade_id)
        trade_row = _mgr.pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        trade_row = _mgr.pg_trades.fetch_trade_by_nt_position_id(sid, str(trade_id))
        trade_row_id = int(trade_row["id"]) if trade_row and trade_row.get("id") else None
    if trade_row is None:
        raise HTTPException(409, f"modify_stop rejected: trade {trade_id!r} not found for strategy {sid}")
    status_val = str(trade_row.get("status") or "").strip().lower()
    if status_val != "open":
        raise HTTPException(409, f"modify_stop rejected: trade {trade_id!r} is not open (status={status_val})")
    if not str(trade_row.get("nt_position_id") or "").strip():
        raise HTTPException(409, "modify_stop rejected: position is unmanaged (nt_position_id missing)")
    # LTP sanity guard: reject new_sl that is >30% away from last traded price
    ltp = trade_row.get("last_price") or trade_row.get("ltp") or 0.0
    try:
        ltp = float(ltp)
    except (TypeError, ValueError):
        ltp = 0.0
    if ltp > 0 and abs(body.new_sl - ltp) / ltp > 0.30:
        raise HTTPException(
            422,
            f"modify_stop rejected: new_sl={body.new_sl} is more than 30% from LTP={ltp:.6f}; "
            "check price scale (use USDT price, not % or bps).",
        )
    return _queue_command(sid, "modify_stop", {"trade_id": str(trade_id), "new_sl": body.new_sl})


@router.post("/strategies/{sid}/trades/{trade_id}/reduce")
def reduce_position(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: str, body: dict,
                    _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Partial exit — reduce this position by a percentage or fixed qty.

    Body accepts either ``reduce_pct`` (1..100) or ``reduce_qty`` (absolute).
    The strategy's reduce_position handler posts a reduce-only market order
    for the computed quantity and keeps the remainder + stop order intact.
    """
    from nui.manager import manager as _mgr
    symbol = str(body.get("symbol") or "").strip().upper()
    trade_row = None
    trade_row_id = None
    try:
        trade_row_id = int(trade_id)
        trade_row = _mgr.pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        # Non-integer trade_id (e.g. "ATV11-DOGE-1-LONG"): resolve via
        # nt_position_id so the same row-state checks below still apply.
        trade_row = _mgr.pg_trades.fetch_trade_by_nt_position_id(sid, str(trade_id))
        if trade_row is not None and trade_row.get("id") is not None:
            try:
                trade_row_id = int(trade_row["id"])
            except (TypeError, ValueError):
                trade_row_id = None
    if trade_row is None:
        _mgr.log.warning(
            "[reduce_position] no live_trades row resolved for strategy=%s trade_id=%s",
            sid, trade_id,
        )
        raise HTTPException(
            409,
            f"Per-position reduce rejected: trade row {trade_id!r} not found for strategy {sid}.",
        )
    status_val = str(trade_row.get("status") or "").strip().lower()
    if status_val != "open":
        raise HTTPException(
            409,
            (
                f"Per-position reduce rejected: trade row {trade_id!r} is not open "
                f"(status={status_val or 'unknown'})."
            ),
        )
    if not str(trade_row.get("nt_position_id") or "").strip():
        raise HTTPException(
            409,
            (
                "Per-position reduce rejected: trade row is unmanaged "
                "(nt_position_id missing). Reconcile/match the live position first."
            ),
        )
    # Resolve symbol from the trade_row (source of truth). If the body
    # supplied a symbol that disagrees, refuse — a body/row mismatch means
    # the caller has the wrong trade_row_id paired with this symbol.
    row_symbol = str(trade_row.get("symbol") or "").strip().upper()
    # Fail-closed: trade_row was resolved but its symbol field is empty.
    # We refuse rather than silently fall back to the body symbol — an
    # empty row symbol indicates a corrupt/incomplete live_trades row and
    # we cannot trust the caller's body to fill the gap.
    if not row_symbol:
        raise HTTPException(
            409,
            (
                f"Per-position reduce rejected: trade row {trade_id!r} has no "
                "symbol; refusing to reduce."
            ),
        )
    if symbol and symbol != row_symbol:
        raise HTTPException(
            409,
            (
                f"Symbol mismatch: body specified {symbol}, trade row has "
                f"{row_symbol}; refusing to reduce."
            ),
        )
    symbol = row_symbol

    pct = body.get("reduce_pct")
    qty = body.get("reduce_qty")
    payload = {"trade_id": trade_id, "symbol": symbol}
    if trade_row_id is not None:
        payload["trade_row_id"] = trade_row_id
    if pct is not None:
        try:
            pct_f = float(pct)
        except (TypeError, ValueError):
            raise HTTPException(422, "reduce_pct must be numeric")
        if not (0 < pct_f <= 100):
            raise HTTPException(422, "reduce_pct must be in (0, 100]")
        payload["reduce_pct"] = pct_f
    elif qty is not None:
        try:
            qty_f = float(qty)
        except (TypeError, ValueError):
            raise HTTPException(422, "reduce_qty must be numeric")
        if qty_f <= 0:
            raise HTTPException(422, "reduce_qty must be > 0")
        payload["reduce_qty"] = qty_f
    else:
        raise HTTPException(400, "Either reduce_pct or reduce_qty is required")
    return _queue_command(sid, "reduce_position", payload)


# ─────────────────────────────────────────────────────────────────────────────
# Order resubmit + reconcile + adopt/accept (DP-29 venue-verify gate)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/strategies/{sid}/orders/resubmit")
def resubmit_order(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict,
                   _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Re-submit a previously-rejected order.

    Body:
      * ``order_event_id`` — the PG order_events row to resubmit from, OR
      * ``symbol`` + ``side`` + ``qty`` [+ ``order_type``, ``limit_price``]
    Strategy handles the ``resubmit_order`` command: re-queues the order
    through the RiskEngine with the (optionally overridden) parameters.
    """
    from nui.manager import manager as _mgr
    payload = {}
    if "order_event_id" in body:
        payload["order_event_id"] = body["order_event_id"]
    else:
        sym = body.get("symbol")
        side = body.get("side")
        qty = body.get("qty")
        if not (sym and side and qty is not None):
            raise HTTPException(400, "order_event_id OR (symbol + side + qty) required")
        payload.update({
            "symbol": _mgr._normalize_operator_retry_symbol(sym),
            "side": side,
            "qty": qty,
        })
    for opt in ("order_type", "limit_price", "leg", "reason"):
        if opt in body and body[opt] is not None:
            payload[opt] = body[opt]
    return _queue_command(sid, "resubmit_order", payload)


@router.post("/strategies/{sid}/reconcile")
def strategy_reconcile(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Run a reconciliation cycle for this strategy only."""
    return _queue_command(sid, "reconcile_now", {})


class ReconAdoptRequest(BaseModel):
    symbol: str
    direction: str
    qty: float
    entry_price: float
    position_id: Optional[str] = None
    confirm_venue_verified: bool = False


@router.post("/strategies/{sid}/recon/adopt")
def recon_adopt(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: ReconAdoptRequest,
                _: dict = Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Adopt an unmanaged exchange position into this strategy.

    DP-29: requires ``confirm_venue_verified=true`` in body to prevent typo-
    driven ghost positions. Writes a before-snapshot audit row before queuing.
    """
    from nui.manager import manager as _mgr
    if body.direction.lower() not in {"long", "short"}:
        raise HTTPException(422, "direction must be long|short")
    # DP-29 gate: caller must confirm they verified on the exchange
    if not getattr(body, "confirm_venue_verified", False):
        raise HTTPException(
            422,
            "confirm_venue_verified must be true — verify position on exchange before adopting",
        )
    # Before-snapshot audit
    _mgr._audit_v3(
        "recon_adopt_before",
        target=f"{sid}/{body.symbol}/{body.direction}",
        detail=f"qty={body.qty} entry_price={body.entry_price} position_id={body.position_id}",
        strategy_id=sid,
        actor=_.get("sub", "web_ui"),
    )
    return _queue_command(sid, "recon_adopt", body.model_dump())


@router.post("/strategies/{sid}/recon/accept")
def recon_accept(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict,
                 _: dict = Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Accept the exchange-reported size for a drift conflict.

    DP-29: requires ``confirm_venue_verified=true`` in body. Writes a
    before-snapshot audit row before queuing. Body: ``symbol``, ``direction``,
    ``qty``.
    """
    from nui.manager import manager as _mgr
    required = ("symbol", "direction", "qty")
    for k in required:
        if body.get(k) in (None, ""):
            raise HTTPException(400, f"{k} is required")
    # DP-29 gate
    if not body.get("confirm_venue_verified"):
        raise HTTPException(
            422,
            "confirm_venue_verified must be true — verify position size on exchange before accepting",
        )
    try:
        body["qty"] = float(body["qty"])
    except (TypeError, ValueError):
        raise HTTPException(422, "qty must be numeric")
    # Before-snapshot audit
    _mgr._audit_v3(
        "recon_accept_before",
        target=f"{sid}/{body.get('symbol')}/{body.get('direction')}",
        detail=f"qty={body.get('qty')}",
        strategy_id=sid,
        actor=_.get("sub", "web_ui"),
    )
    return _queue_command(sid, "recon_accept", dict(body))
