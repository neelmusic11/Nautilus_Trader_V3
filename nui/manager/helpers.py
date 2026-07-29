"""Manager helpers — A3.T1.7+ helper extraction (post-chunk-5).

Small helpers that don't belong in any other carved module:

  * ``_seed_nui_metadata_baseline``: idempotent metadata seeding called
    once from lifespan() on boot.
  * ``_apply_unmanaged_status_for_stopped_strategies``: tag open trade
    rows whose owning strategy is fully stopped/offline so the dashboard
    shows them as unmanaged. Entry-paused strategies are still expected to
    manage exits and protective orders.

Both are pure-ish (only DB side effects) and read manager-side state
via late ``_mgr.X`` lookup so they pick up lifespan-bound globals.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone  # T-P2-05: timestamptz (metadata.updated_at)

log = logging.getLogger("nautilus_ui")


def _seed_nui_metadata_baseline() -> None:
    """INT-017: ensure key system metadata rows exist on a fresh deploy.

    Inserts baseline keys via ``ON CONFLICT (strategy_id, key) DO
    NOTHING`` so re-runs preserve operator-set values. Runtime
    transitions update these via existing write paths.
    """
    from nui.manager import manager as _mgr
    baseline = [
        ("schema_version",                "1.0"),
        ("kill_switch",                   "false"),
        ("maintenance_mode",              "false"),
        ("telegram_enabled",              "true"),
        ("market_direction",              "neutral"),
        ("portfolio_stats_interval_s",    "300"),
        ("regime_classify_interval_h",    "4"),
    ]
    try:
        with _mgr.get_db() as db:
            for key, default in baseline:
                db.execute(
                    "INSERT INTO metadata (strategy_id, key, value, updated_at) "
                    "VALUES ('__system__', ?, ?, ?) "
                    "ON CONFLICT(strategy_id, key) DO NOTHING",
                    (key, default, datetime.now(timezone.utc)),  # T-P2-05: timestamptz (metadata.updated_at)
                )
            db.commit()
        log.info(f"[seed] nui_metadata baseline ensured ({len(baseline)} keys)")
    except Exception as exc:
        log.warning(f"[seed] nui_metadata seed failed (non-fatal): {exc}")
        try:
            _mgr._audit_v3(
                "seed_nui_metadata_failed",
                target="metadata",
                detail=f"{type(exc).__name__}: {exc}"[:500],
                actor="system",
            )
        except Exception:
            pass


def _apply_unmanaged_status_for_stopped_strategies(
    open_trades: list[dict],
    strategy_rows: list[dict] | None = None,
) -> list[dict]:
    """Mark open positions as unmanaged when the owning strategy cannot manage exits."""
    from nui.manager import manager as _mgr
    if not open_trades:
        return open_trades

    if strategy_rows is not None:
        statuses = {
            str(row.get("id") or ""): str(row.get("status") or "").strip().lower()
            for row in strategy_rows
        }
    else:
        with _mgr.get_db() as db:
            rows = db.execute("SELECT id, status FROM strategies").fetchall()
        statuses = {str(r["id"]): str(r["status"] or "").strip().lower() for r in rows}

    for trade in open_trades:
        sid = str(trade.get("strategy_id") or "")
        if not sid:
            continue
        state = statuses.get(sid, "")
        if state in _mgr._NON_RUNNING_STRATEGY_STATES and str(trade.get("status") or "").lower() == "open":
            trade["recon_status"] = "unmanaged"
            trade["recon_reason"] = f"strategy_{state}"
    return open_trades
