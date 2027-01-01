"""PF9.1 read-only dashboard boundary over already-derived PF7.1 evidence."""

from __future__ import annotations

import re

from nui.sdk.api_contract import (
    build_command_receipt,
    build_projection_envelope,
    build_recovery_receipt,
)


_SECTION_FIELDS = {
    "strategies": {"name", "state", "account", "mode"},
    "positions": {"instrument", "side", "quantity", "unrealised_pnl"},
    "orders": {"order_id", "instrument", "state", "at", "filled_quantity", "quantity"},
    "executions": {"execution_id", "instrument", "price", "order_id", "fill_type", "quantity", "at"},
    "reconciliation": {"check_id", "state", "detail", "coverage"},
    "analytics": {"period", "equity", "net_pnl", "drawdown", "daily_pnl",
                  "cumulative_pnl", "exposure", "trade_count", "win_rate", "daily_return", "cumulative_return"},
    "journal": {"event_id", "asset", "amount", "source_event", "correction_of", "at"},
    "exchanges": {"venue", "account", "mode", "state", "rate_budget", "access_health"},
    "data": {"instrument", "bar_type", "state", "subscription", "warmup", "gaps", "backfill", "last_update"},
    "health": {"component", "state", "detail"},
    "alerts": {"severity", "detail"},
    "deployment": {"deployment_id", "digest", "state", "build", "schema", "backup"},
    "logs": {"at", "level", "message"},
    "reports": {"name", "state"},
    "risk": {"rule", "state"},
    "plan": {"step", "state"},
    "config": {"config_id", "config_sha256"},
    "metadata": {"version", "source_commit"},
}
_STRATEGY_ROWS = {"strategies", "positions", "orders", "executions", "risk", "plan", "config"}
_REQUIRED = {
    "strategies": "name state", "positions": "instrument side", "orders": "order_id state",
    "executions": "execution_id instrument", "reconciliation": "check_id state",
    "analytics": "period", "journal": "event_id asset", "exchanges": "venue mode state",
    "data": "instrument state", "health": "component state", "alerts": "severity detail",
    "deployment": "deployment_id state", "logs": "at level message", "reports": "name state",
    "risk": "rule state", "plan": "step state", "config": "config_id config_sha256",
    "metadata": "version source_commit",
}
_DECIMAL_FIELDS = (_SECTION_FIELDS["analytics"] - {"period", "trade_count"}) | {
    "quantity", "filled_quantity", "price", "unrealised_pnl", "amount",
}
_UNSAFE = re.compile(
    r"password|secret|token|api[_ -]?key|private[_ -]?key|authorization|bearer\s|cookie|"
    r"credentials?|://|traceback|(?:exception|error)\s*:|<[!/a-z]|[\x00-\x1f\ud800-\udfff]",
    re.IGNORECASE,
)
_PUBLIC_MESSAGES = frozenset({
    "Pending verification", "Awaiting reconciliation", "Order acknowledgement pending",
    "Awaiting venue evidence", "Risk stop persists", "Paused by operator",
    "Reconciliation incomplete", "Verify execution reports", "Evidence unavailable", "No mark",
})
_REASONS = {
    "unknown": "Dashboard evidence unavailable",
    "stale": "Dashboard evidence expired",
    "error": "Dashboard evidence invalid or unavailable",
}


def dashboard_unavailable(state: str) -> dict:
    return build_projection_envelope(
        resource="dashboard", method="dashboard", method_version="1.0.0",
        as_of_ms=None, state=state, reason=_REASONS[state], payload=None,
        source={"kind": "unavailable", "read_only": True},
    )


def _text(value: str, *, allow_empty: bool = False) -> None:
    if not isinstance(value, str) or (not allow_empty and not value.strip()) or _UNSAFE.search(value):
        raise ValueError


def _validate_valuation(valuation: dict, as_of_ms: int) -> None:
    if valuation.keys() != {"scope", "currency", "source", "coverage", "valued_at_ms", "calculated_at_ms"}:
        raise ValueError
    _text(valuation["scope"])
    _text(valuation["source"])
    if valuation["source"].strip().lower() == "live_trades":
        raise ValueError
    if valuation["currency"] != "USDT" or valuation["coverage"] != "complete":
        raise ValueError
    valued, calculated = valuation["valued_at_ms"], valuation["calculated_at_ms"]
    if type(valued) is not int or type(calculated) is not int or not 0 <= valued <= calculated <= as_of_ms:
        raise ValueError


def _validate_metrics(metrics: dict) -> None:
    for name, metric in metrics.items():
        _text(name)
        if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name):
            raise ValueError
        if metric.keys() - {"state", "value", "definition", "unit", "reason"}:
            raise ValueError
        _text(metric["definition"])
        _text(metric["unit"], allow_empty=True)
        if name in {"net_pnl", "realised_pnl", "unrealised_pnl", "equity", "exposure", "external_flows"}:
            if metric["unit"] != "USDT":
                raise ValueError
        if metric["state"] == "KNOWN":
            if metric.get("reason") is not None or not re.fullmatch(
                r"-?[0-9]+(?:\.[0-9]+)?", metric["value"],
            ):
                raise ValueError
        elif metric["state"] == "UNKNOWN" and metric["value"] is None:
            _text(metric["reason"])
        else:
            raise ValueError


def _validate_sections(sections: dict) -> None:
    strategies = set()
    for name, rows in sections.items():
        allowed = _SECTION_FIELDS[name] | {"strategy_id"}
        if not isinstance(rows, list):
            raise ValueError
        for row in rows:
            if not row or row.keys() - allowed:
                raise ValueError
            for field in _REQUIRED[name].split():
                _text(row[field])
            if name in _STRATEGY_ROWS or "strategy_id" in row:
                _text(row["strategy_id"])
            if name == "strategies":
                if row["strategy_id"] in strategies:
                    raise ValueError
                strategies.add(row["strategy_id"])
            for field, value in row.items():
                if value is not None:
                    _text(value, allow_empty=True)
                    if field in _DECIMAL_FIELDS and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
                        raise ValueError
                    if field == "trade_count" and not re.fullmatch(r"[0-9]+", value):
                        raise ValueError


def _validate_receipts(rows: list, kind: str, as_of_ms: int) -> None:
    if not isinstance(rows, list):
        raise ValueError
    for row in rows:
        _text(row["strategy_id"])
        common = dict(
            correlation_id=row["correlation_id"], idempotency_key=row["idempotency_key"],
            outcome_type=row["outcome"]["type"], outcome_known=row["outcome"]["known"],
            as_of_ms=row["as_of_ms"], reason=row["reason"],
        )
        if kind == "commands":
            receipt = build_command_receipt(
                command_id=row["command_id"], command=row["command"], state=row["state"],
                **common,
            )
        else:
            receipt = build_recovery_receipt(
                episode_id=row["episode_id"], operation_id=row["operation_id"],
                verification_state=row["verification"]["state"], **common,
            )
        if row != dict(receipt, strategy_id=row["strategy_id"]) or row["as_of_ms"] > as_of_ms:
            raise ValueError
        for value in receipt.values():
            if isinstance(value, str):
                _text(value)


def dashboard_projection(envelope: dict, now_ms: int) -> dict:
    """Return a detached, validated PF7.1 envelope or a payload-free failure."""
    try:
        if type(now_ms) is not int or now_ms < 0:
            raise ValueError
        projection = build_projection_envelope(
            resource="dashboard", method=envelope["method"],
            method_version=envelope["method_version"],
            as_of_ms=envelope["as_of_ms"], state=envelope["state"], source=envelope["source"],
            payload=envelope["payload"], reason=envelope["reason"],
        )
        if projection != envelope:
            raise ValueError
        _text(projection["method"])
        _text(projection["method_version"])
        source = projection["source"]
        if source.keys() - {"kind", "read_only", "source_generation", "journal_watermark"}:
            raise ValueError
        _text(source["kind"])
        state = projection["state"]
        for field in ("source_generation", "journal_watermark"):
            if state == "fresh" or field in source:
                _text(source[field])
        as_of_ms = projection["as_of_ms"]
        if as_of_ms is not None and as_of_ms > now_ms:
            raise ValueError
        if state != "fresh":
            projection["reason"] = _REASONS[state]
            return projection
        if as_of_ms is None:
            raise ValueError
        if now_ms - as_of_ms >= 10_000:
            projection.update(state="stale", reason=_REASONS["stale"], payload=None)
            return projection

        payload = projection["payload"]
        if payload.keys() - {"valuation", "fields", "metrics", "sections", "commands", "recoveries"}:
            raise ValueError
        _validate_valuation(payload["valuation"], as_of_ms)
        for name, field in payload["fields"].items():
            if name not in _DECIMAL_FIELDS | {"trade_count"} or field.keys() != {"unit", "definition"}:
                raise ValueError
            _text(field["unit"])
            _text(field["definition"])
        _validate_metrics(payload["metrics"])
        _validate_sections(payload.get("sections", {}))
        for kind in ("commands", "recoveries"):
            _validate_receipts(payload[kind], kind, as_of_ms)
        return projection
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return dashboard_unavailable("error")


def reader_projection(evidence: dict, subject: str, now_ms: int) -> dict:
    """Only a trusted, server-side, pre-filtered reader may supply evidence.

    The reader owns authorization of aggregate scope, accounts and display
    fields. Require the reader's subject binding and check every strategy
    reference before delivery. Never expose raw log or exception messages.
    """
    try:
        if evidence.keys() != {"subject", "strategy_ids", "envelope"} or evidence["subject"] != subject:
            raise ValueError
        allowed = evidence["strategy_ids"]
        if not isinstance(allowed, list) or not allowed:
            raise ValueError
        for strategy in allowed:
            _text(strategy)
        if evidence["envelope"]["source"]["kind"] != "signed_journal":
            raise ValueError
        result = dashboard_projection(evidence["envelope"], now_ms)
        if result["state"] != "fresh":
            return result
        payload = result["payload"]
        for rows in [*payload.get("sections", {}).values(), payload["commands"],
                     payload["recoveries"], payload["metrics"].values()]:
            for row in rows:
                if "strategy_id" in row and row["strategy_id"] not in allowed:
                    raise ValueError
                for key in ("message", "reason", "detail"):
                    if row.get(key) and row[key] not in _PUBLIC_MESSAGES:
                        raise ValueError
        return result
    except (AttributeError, KeyError, TypeError, ValueError):
        return dashboard_unavailable("error")
