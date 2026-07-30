"""PG orphan-healer for live_trades (C9.7).

A3.T2.0a: writer-allowlist:sdk-healer — the orphan-close UPDATE in this
module is the SDK-side healer that strategies invoke periodically to mark
stale-open rows closed_orphan when their NT PositionId is no longer in the
NT cache.  Pending consolidation into the bridge cycle in A3.T2.2 (LD-11);
until then, this is a legitimate non-bridge writer.  See
tests/test_single_writer_live_trades.py.

Design (post-root-cause; see CLAUDE.md rule #2)
------------------------------------------------
Orphan-matching is done by strategy-minted NT PositionId, not by the
mutable ``(symbol, direction)`` tuple that let duplicates slip through.

Schema:
    live_trades.nt_position_id TEXT  -- unique per-position, immutable

Primary (ID-based) path — runs whenever the row has ``nt_position_id``:
    PG row is orphan ⇔  nt_position_id NOT IN nt_cache_position_ids
    Exactly one immutable key, exactly one set-membership test — no
    heuristics, no tiebreakers, no ambiguity under duplicates.

Legacy (NULL) rows — pre-migration:
    These rows have ``nt_position_id IS NULL`` and cannot be ID-matched.
    The healer leaves them alone — they drain out via normal close
    events once the position actually exits. Closing them here would
    require the same unreliable (symbol,direction) heuristic we just
    moved away from.

Fail-safe semantics:
    ``heal()`` never raises; on any error it logs and returns an empty
    summary. Strategy boot is not gated on PG availability.

Return shape:
    {"checked": N, "candidates": M, "closed": K,
     "legacy_null_skipped": L, "kept": P, "divergent": [{...}, ...]}
"""
# A3.T3: import-tolerance-allowlist:multi-topology-sdk — `.dsn`/`nui.sdk.dsn`/`dsn` three-form fallback

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Iterable

try:
    import psycopg2
    import psycopg2.extras
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

log = logging.getLogger(__name__)

_conn_lock = threading.Lock()
_conn = None


def _read_dsn() -> str | None:
    """Thin wrapper around the canonical resolver (AUD-025).
    Returns None on miss to preserve graceful-degrade semantics.

    Three-form fallback: relative works when loaded as `sdk.pg_healer`
    or `nui.sdk.pg_healer`; the top-level form `from dsn import ...`
    is needed when ns4dca-style strategies put `/app/sdk` on sys.path
    and import this module as `pg_healer` (`__package__=''`, breaks the
    relative import). Regression introduced 2026-05-25 by A2.T2 commit
    64566e3.
    """
    try:
        from .dsn import resolve_dsn_or_none
    except ImportError:
        try:
            from nui.sdk.dsn import resolve_dsn_or_none
        except ImportError:
            from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("trading_ops")


def _get_conn():
    global _conn
    if not _PSYCOPG2_AVAILABLE:
        return None
    with _conn_lock:
        if _conn is not None and not _conn.closed:
            try:
                _conn.cursor().execute("SELECT 1")
                return _conn
            except Exception:
                try:
                    _conn.close()
                except Exception:
                    pass
                _conn = None
        dsn = _read_dsn()
        if not dsn:
            return None
        try:
            _conn = psycopg2.connect(
                dsn,
                connect_timeout=3,
                options="-c statement_timeout=10000",
            )
            _conn.autocommit = True
            return _conn
        except Exception as exc:
            log.warning(f"[pg_healer] connect failed: {exc}")
            _conn = None
            return None


def available() -> bool:
    return _get_conn() is not None


def fetch_open_rows(strategy_id: str) -> list[dict]:
    """Return PG open rows as ``[{id, nt_position_id, symbol, pos_dir}, ...]``."""
    conn = _get_conn()
    if conn is None:
        return []
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT id, nt_position_id, symbol, pos_dir, side, entry_ts "
                "FROM live_trades "
                "WHERE strategy_id=%s AND status='open' "
                "ORDER BY entry_ts DESC NULLS LAST, id DESC",
                (strategy_id,),
            )
            return [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        log.warning(f"[pg_healer] fetch failed for {strategy_id}: {exc}")
        return []


def mark_closed_orphan(ids: Iterable[int]) -> int:
    """Flip ``status='closed_orphan'`` + ``exit_ts=now()`` for the given ids. Returns count."""
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    conn = _get_conn()
    if conn is None:
        return 0
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE live_trades SET status='closed_orphan', exit_ts=now() "
                "WHERE id = ANY(%s) AND status='open'",
                (ids,),
            )
            return cur.rowcount or 0
    except Exception as exc:
        log.warning(f"[pg_healer] mark_closed_orphan failed: {exc}")
        return 0


def heal(
    strategy_id: str,
    nt_position_ids: Iterable[str],
    core_positions: Iterable[dict] | None = None,
) -> dict:
    """ID-based one-shot startup heal of PG orphans for this strategy.

    Parameters
    ----------
    strategy_id
        Strategy identifier (e.g. ``at_v11_ho_binance_nt``).
    nt_position_ids
        Iterable of ``str(PositionId)`` currently in the NT cache AFTER
        the post-restart Binance rehydrate has finished. This is the
        ground truth.

    Semantics
    ---------
    - PG row with ``nt_position_id IS NOT NULL`` and ID not in the set →
      orphan → ``closed_orphan``.
    - PG row with ``nt_position_id IS NULL`` → legacy pre-migration row,
      skipped. Normal close events drain these.

    Returns
    -------
    dict
        ``{checked, candidates, closed, legacy_null_skipped, kept, divergent}``.
    """
    truth_ids = {str(p) for p in (nt_position_ids or ()) if p}
    core_ids = {
        str(p.get("nt_position_id"))
        for p in (core_positions or ())
        if isinstance(p, dict) and p.get("nt_position_id")
    }

    rows = fetch_open_rows(strategy_id)
    summary: dict = {
        "checked": len(rows),
        "core_positions_checked": len(core_ids),
        "candidates": 0,
        "closed": 0,
        "legacy_null_skipped": 0,
        "kept": 0,
        "divergent": [],
    }

    if not rows:
        return summary

    to_close: list[int] = []
    divergent: list[dict] = []

    for r in rows:
        pid = r.get("nt_position_id")
        if pid is None:
            # Pre-migration row: cannot ID-match, and we explicitly refuse
            # to fall back to (symbol, direction) heuristics. Will drain
            # via a normal close event when the position actually exits.
            summary["legacy_null_skipped"] += 1
            continue

        if str(pid) in truth_ids:
            summary["kept"] += 1
            continue

        # NT cache has no such PositionId → real orphan.
        summary["candidates"] += 1
        to_close.append(int(r["id"]))
        divergent.append({
            "id": int(r["id"]),
            "nt_position_id": str(pid),
            "symbol": r.get("symbol"),
            "pos_dir": r.get("pos_dir"),
            "core_projection_present": str(pid) in core_ids,
            "note": "orphan-closed",
        })

    if to_close:
        summary["closed"] = mark_closed_orphan(to_close)
    summary["divergent"] = divergent
    return summary
