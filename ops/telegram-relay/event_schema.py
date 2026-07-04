"""
event_schema.py — Structured relay event contract (NTI-070).

Every event flowing through relay.on_event() MUST carry the base fields
and SHOULD carry the type-specific fields defined here.

Base fields (present on ALL events after relay.on_event() normalization):
    strategy_id : str   — strategy that produced the event, or "system"
    ts          : float — Unix epoch seconds when the event was created.
                          Injected by relay.on_event() if absent (infra events
                          produced by docker_listener, stats_poller, etc. do not
                          include ts; strategy events via PG triggers include it
                          from the envelope).

Producers:
  PG triggers (live_trades/risk_state) → pg_subscriber.py → relay.on_event()
  PG direct INSERT (error classifier)  → pg_subscriber.py → relay.on_event()
  Docker events                        → docker_listener.py  → relay.on_event()
  Container stats                      → stats_poller.py     → relay.on_event()
  Kill-switch daemon                   → kill_switch_daemon.py → relay.on_event()
  Data staleness poller                → data_staleness_poller.py → relay.on_event()

Consumer:
  relay.on_event() → formatter.format_event() → Telegram → notification_log

Adding a new event type:
  1. Add a TypedDict here.
  2. Add a formatter function in formatter.py.
  3. Add to _EVENT_REQUIRED_KEYS below (optional — for runtime warnings only).
  4. Produce the event from the relevant module with all required fields.

TypedDicts here are documentation only — no runtime enforcement except the
_EVENT_REQUIRED_KEYS warning emitted by relay.on_event() for missing fields.
"""
from __future__ import annotations

from typing import TypedDict

# ── Base ─────────────────────────────────────────────────────────────────────

class BaseEvent(TypedDict, total=False):
    strategy_id: str    # required — default "system" injected by relay
    ts:          float  # required — injected by relay if absent


# ── Lifecycle (Docker listener) ───────────────────────────────────────────────

class OnlineEvent(BaseEvent):
    container: str


class OfflineEvent(BaseEvent):
    container: str
    reason:    str   # e.g. "process exit", "oom killed"
    exit_code: int


class RestartEvent(BaseEvent):
    container:     str
    restart_count: int
    delta:         int   # number of new restarts since last poll


class UnhealthyEvent(BaseEvent):
    container: str


class UnhealthyRecoveredEvent(BaseEvent):
    container: str


# ── Container resources (stats_poller) ───────────────────────────────────────

class ContainerCpuEvent(BaseEvent):
    container: str
    cpu_pct:   float


class ContainerCpuRecoveredEvent(BaseEvent):
    container: str
    cpu_pct:   float


class ContainerMemEvent(BaseEvent):
    container:    str
    mem_mb:       float
    mem_limit_mb: float
    mem_pct:      float


class ContainerMemRecoveredEvent(BaseEvent):
    container:    str
    mem_mb:       float
    mem_limit_mb: float
    mem_pct:      float


# ── Margin monitoring (margin_poller) ────────────────────────────────────────

class MarginWarningEvent(BaseEvent):
    margin_pct:    float
    margin_used:   float
    balance_total: float


class MarginCriticalEvent(BaseEvent):
    margin_pct:    float
    margin_used:   float
    balance_total: float


class MarginRecoveredEvent(BaseEvent):
    margin_pct:    float
    margin_used:   float
    balance_total: float


# ── Kill switch (kill_switch_daemon) ─────────────────────────────────────────

class KillSwitchTriggeredEvent(BaseEvent):
    reason:     str    # human-readable threshold description
    cooldown_s: int    # cooldown duration in seconds


# ── Data staleness (data_staleness_poller) ────────────────────────────────────

class StaleDataEvent(BaseEvent):
    db_type:        str    # "candles" | "funding_rates"
    age_hours:      float
    threshold_hours: float


class StaleDataRecoveredEvent(BaseEvent):
    db_type:   str
    age_hours: float


# ── Strategy events (PG triggers on live_trades / risk_state) ─────────────────
# These carry base fields from the envelope (strategy_id, venue, ts).

class StrategyOnlineEvent(BaseEvent):
    venue:          str
    dry_run:        bool
    equity:         float
    open_positions: int
    regime:         str


class TradeEntryEvent(BaseEvent):
    """Published as event_type='TRADE_ENTRY' via PG trigger on live_trades INSERT."""
    sym:       str
    direction: str   # "long" | "short"
    price:     float
    stop:      float
    weight:    float
    regime:    str


class TradeEntryNTNativeEvent(BaseEvent):
    """NT-native TRADE_ENTRY payload shape from NUI bridge PositionOpened."""
    instrument_id: str
    position_id:   str
    direction:     str
    price:         float


class TradeExitEvent(BaseEvent):
    """Published as event_type='TRADE_EXIT' via PG trigger on live_trades UPDATE.

    This is the LEGACY NUI-v2 payload shape. The NT-native production
    shape is `TradeExitNTNativeEvent` below; `_fmt_trade_exit` accepts
    either. Both shapes are FRACTIONAL on stake.

    Unit contract (per incident 2026-06-04): ``pnl_pct`` is a FRACTIONAL
    return on stake (e.g. ``-0.01`` for a -1% trade), NOT a percent-point
    value (``-1.0``). Consumers format with ``:+.2%`` / ``:+.1%`` (which
    multiplies by 100 for display) and the kill-switch ``daily_loss``
    threshold compares against fractional values. Writing percent-points
    here silently revives the kill-switch units bug; see
    ``project_telegram_killswitch_incident_2026_06_04.md`` for the
    forensic record.
    """
    sym:         str
    direction:   str
    entry_price: float
    exit_price:  float
    pnl_pct:     float
    reason:      str
    hold_bars:   int


class TradeExitNTNativeEvent(BaseEvent):
    """NT-native TRADE_EXIT payload shape — emitted by the NS NUI bridge
    (`shared.nui_bridge_actor._on_position_event`) when NT-core fires a
    `PositionClosed` event.

    This payload mirrors NT-core's `PositionClosed` event surface
    directly; field names are NT-core's, not the legacy NUI-v2 names.
    No `direction` or `entry_price/exit_price` are emitted (the bridge
    doesn't track them at close-time). `_fmt_trade_exit` accepts this
    shape and prefers it over the legacy shape when both are present
    (the bridge is the production source of truth).

    Unit contract: ``realized_return`` is a FRACTIONAL return on stake
    (NT-core convention) — same scale as the legacy ``pnl_pct`` so the
    formatter's ``:+.2%`` rendering is correct for either shape.
    """
    instrument_id:   str    # NT-core fully-qualified id, e.g. "SYM.BINANCE"
    position_id:     str
    realized_pnl:    str | None  # str(Money) or None when NT-core leaves it unset
    realized_return: float  # fraction; e.g. -0.0172 for -1.72%
    duration_ns:     int    # NT-core PositionClosed.duration_ns


class CircuitBreakerEvent(BaseEvent):
    """Published as event_type='CIRCUIT_BREAKER' via PG trigger on risk_state."""
    drawdown_pct: float
    equity:       float


class CircuitBreakerRecoveredEvent(BaseEvent):
    """Published as event_type='CIRCUIT_BREAKER_RECOVERED' via PG trigger on risk_state."""
    equity: float


class MonthPlanEvent(BaseEvent):
    month_key:  str
    regime:     str
    n_long:     int
    n_short:    int
    long_mult:  float
    short_mult: float


class ErrorEvent(BaseEvent):
    exc_type: str
    detail:   str


class CalibrationFailedEvent(BaseEvent):
    month_key: str
    n_retries: int


# ── Order rejection events (Tier 1 + Tier 2) ────────────────────────────────
# Published by _binance_error_classifier.notify_rejection() via direct PG INSERT.
# The event_type varies (MARGIN_INSUFFICIENT, RATE_LIMIT_HIT, etc.) but the
# payload shape is identical for all rejection events.

class OrderRejectionEvent(BaseEvent):
    """Common shape for all Tier 1 and Tier 2 order rejection events."""
    sym:     str    # instrument symbol (e.g. "ETHUSDT-PERP")
    code:    int    # Binance numeric error code (e.g. -2019)
    summary: str    # plain-English one-liner from classifier
    coid:    str    # NT client_order_id
    raw:     str    # original reason string from NT OrderRejected event


# ── Required-key contract (used by relay.on_event() for warnings) ─────────────
# Maps event_type → set of field names that MUST be present.
# relay.on_event() emits a WARNING if any required key is missing.
# This does NOT block delivery — it is advisory only.

_EVENT_REQUIRED_KEYS: dict[str, frozenset[str]] = {
    # ── Docker-sourced events (container field present) ───────────────────────
    # ONLINE and OFFLINE are shared names — Docker adds 'container', Redis adds
    # 'equity'/'regime'. Only strategy_id is universally required for both routes.
    "ONLINE":                     frozenset({"strategy_id"}),
    "OFFLINE":                    frozenset({"strategy_id"}),
    "RESTART":                    frozenset({"strategy_id", "container"}),
    "UNHEALTHY":                  frozenset({"strategy_id", "container"}),
    "UNHEALTHY_RECOVERED":        frozenset({"strategy_id", "container"}),
    # ── Stats poller events ───────────────────────────────────────────────────
    "CONTAINER_CPU":              frozenset({"strategy_id", "container", "cpu_pct"}),
    "CONTAINER_CPU_RECOVERED":    frozenset({"strategy_id", "container", "cpu_pct"}),
    "CONTAINER_MEM":              frozenset({"strategy_id", "container", "mem_pct"}),
    "CONTAINER_MEM_RECOVERED":    frozenset({"strategy_id", "container", "mem_pct"}),
    # ── Kill switch / staleness events ───────────────────────────────────────
    "MARGIN_WARNING":             frozenset({"strategy_id", "margin_pct"}),
    "MARGIN_CRITICAL":            frozenset({"strategy_id", "margin_pct"}),
    "MARGIN_RECOVERED":           frozenset({"strategy_id", "margin_pct"}),
    "KILL_SWITCH_TRIGGERED":      frozenset({"strategy_id", "reason", "cooldown_s"}),
    "STALE_DATA":                 frozenset({"strategy_id", "db_type", "age_hours"}),
    "STALE_DATA_RECOVERED":       frozenset({"strategy_id", "db_type"}),
    # ── PG-sourced strategy events (actual runtime names) ──────────────────────
    # Names match PG trigger event types and formatter._FORMATTERS keys.
    # TRADE_ENTRY is shape-discriminated: see `_EVENT_ALTERNATE_KEY_SHAPES`.
    # Listed here with the strategy_id sanity floor as a fallback for code
    # paths that bypass the discriminator.
    "TRADE_ENTRY":                frozenset({"strategy_id"}),
    # TRADE_EXIT is shape-discriminated: see `_EVENT_ALTERNATE_KEY_SHAPES`
    # below. Listed here with the strategy_id sanity floor as a fallback
    # for code paths that bypass the discriminator. The discriminator
    # in `check_required_keys` returns [] when EITHER the NT-native key
    # set OR the legacy key set is fully present, so an empty-shape
    # producer regression still surfaces (closes R1 F4 from the
    # 2026-06-04 P1 audit cycle).
    "TRADE_EXIT":                 frozenset({"strategy_id"}),
    "CIRCUIT_BREAKER":            frozenset({"strategy_id", "drawdown_pct"}),
    "CIRCUIT_BREAKER_RECOVERED":  frozenset({"strategy_id"}),
    "MONTH_PLAN":                 frozenset({"strategy_id", "month_key", "regime"}),
    "ERROR":                      frozenset({"strategy_id"}),
    "CALIBRATION_FAILED":         frozenset({"strategy_id"}),
    # ── Tier 1: order rejections (blocks trading) ────────────────────────────
    "MARGIN_INSUFFICIENT":        frozenset({"strategy_id", "code"}),
    "REDUCE_ONLY_REJECTED":       frozenset({"strategy_id", "code"}),
    "ORDER_SUBMIT_RATE_DROPPED":  frozenset({"strategy_id", "code"}),
    "RISK_LIMIT_EXCEEDED":        frozenset({"strategy_id", "code"}),
    "MAX_OPEN_ORDERS":            frozenset({"strategy_id", "code"}),
    # ── Tier 2: operator-actionable ──────────────────────────────────────────
    "RATE_LIMIT_HIT":             frozenset({"strategy_id", "code"}),
    "CLOCK_DRIFT":                frozenset({"strategy_id", "code"}),
    "INSTRUMENT_FILTER":          frozenset({"strategy_id", "sym", "code"}),
    "SYMBOL_DELISTED":            frozenset({"strategy_id", "sym", "code"}),
    "STOP_WOULD_TRIGGER":         frozenset({"strategy_id", "sym", "code"}),
    "UNABLE_TO_FILL":             frozenset({"strategy_id", "sym", "code"}),
}


# ── T-P1-06: control-integrity SAFETY events ─────────────────────────────────
# A malformed event of one of these types (missing a required key) is QUARANTINED
# by relay.on_event() — a durable `events` row + one operator alert — and is NOT
# formatted/forwarded, because a corrupted kill/margin alert on the fund-touching
# path could format or route incorrectly. Every other event type keeps the
# warn-and-continue behaviour.
#
# Only types whose REAL producers were verified to ship all required keys FLAT
# (top-level, not nested under an envelope) are enforced here:
#   - KILL_SWITCH_TRIGGERED — kill_switch_daemon.py sends {strategy_id, reason,
#     cooldown_s} directly to on_event().
#   - MARGIN_CRITICAL — margin_poller.py sends {strategy_id, margin_pct, ...}
#     directly to on_event().
# CIRCUIT_BREAKER is DELIBERATELY EXCLUDED: its risk_state trigger
# (postgres/init/15_event_triggers.sql:154-167) nests drawdown_pct under `data`
# and legitimately omits a top-level drawdown_pct, so enforcing it would
# quarantine EVERY real breaker alert — the exact false-positive the plan warns
# about. New members require the same producer-payload verification.
SAFETY_EVENT_TYPES: frozenset[str] = frozenset({
    "KILL_SWITCH_TRIGGERED",
    "MARGIN_CRITICAL",
})


def _assert_safety_types_enforceable(
    safety: frozenset[str],
    required_keys: dict[str, frozenset[str]],
) -> None:
    """Every SAFETY type MUST have a non-empty _EVENT_REQUIRED_KEYS entry.

    If a safety type is absent from (or empty in) the required-keys map,
    ``check_required_keys`` returns ``[]`` for it forever → reject-mode silently
    never fires and the control-integrity guarantee is a no-op. Catch that at
    import time (and via a direct test) rather than in production.
    """
    for event_type in safety:
        keys = required_keys.get(event_type)
        if not keys:
            raise AssertionError(
                f"SAFETY_EVENT_TYPES member {event_type!r} has no non-empty "
                "_EVENT_REQUIRED_KEYS entry — reject-mode would silently no-op "
                "(check_required_keys returns [] for unknown/empty types)."
            )


# Module-load assertion — the reject guarantee must be enforceable, not decorative.
_assert_safety_types_enforceable(SAFETY_EVENT_TYPES, _EVENT_REQUIRED_KEYS)


# ── Shape-discriminated event types ───────────────────────────────────────────
# Some event types accept multiple alternate payload shapes (different
# producers ship different field sets but all are valid). `check_required_keys`
# returns [] when at least one of the shapes is fully present; otherwise it
# returns the SHORTEST missing-key list (the closest "near-match" shape) so
# operators see actionable diagnostic when no shape matches.
#
# This closes R1 F4 from the 2026-06-04 P1 audit: loosening TRADE_EXIT to
# `{strategy_id}` would let a degenerate producer ship an empty payload
# without surfacing the bug (the same incident-class the PR exists to kill).
_EVENT_ALTERNATE_KEY_SHAPES: dict[str, tuple[frozenset[str], ...]] = {
    # TRADE_ENTRY has two production-valid shapes:
    #   - NT-native (NUI bridge `_on_position_event` -> `_pg_notify`)
    #   - Legacy NUI-v2 (PG trigger on `live_trades` INSERT / backtester)
    "TRADE_ENTRY": (
        frozenset({"strategy_id", "instrument_id", "position_id"}),
        frozenset({"strategy_id", "sym", "direction", "price"}),
    ),
    # TRADE_EXIT has two production-valid shapes:
    #   - NT-native (NUI bridge `_on_position_event` ➜ `_pg_notify`)
    #   - Legacy NUI-v2 (PG trigger on `live_trades` UPDATE / backtester)
    # See `_fmt_trade_exit` docstring + the `TradeExitEvent` /
    # `TradeExitNTNativeEvent` TypedDicts for the field rationale.
    "TRADE_EXIT": (
        frozenset({"strategy_id", "instrument_id", "realized_return"}),
        frozenset({"strategy_id", "sym", "pnl_pct"}),
    ),
}


def _assert_alternate_shapes_valid(
    registry: dict[str, tuple[frozenset[str], ...]],
) -> None:
    """Module-load + test-callable validator for alternate-shape registries.

    Every registered shape must have at least one key. An accidental
    `frozenset()` entry would silently disable schema enforcement for
    that event-type forever — the loop in `check_required_keys` would
    compute `missing=[]` and fast-return `[]`. This validator catches
    the foot-gun at import time AND is callable from tests so the
    invariant has direct coverage (R2 finding R2-2; R3 finding R3-1
    made the original inline assertion untestable).
    """
    for event_type, shapes in registry.items():
        for shape in shapes:
            if not shape:
                raise AssertionError(
                    f"_EVENT_ALTERNATE_KEY_SHAPES[{event_type!r}] contains an "
                    "empty frozenset — that would silently disable schema "
                    "enforcement (check_required_keys would always return []). "
                    "Every alternate shape must specify at least one required "
                    "key."
                )


# Module-load assertion (R2 finding R2-2 / R3-1).
_assert_alternate_shapes_valid(_EVENT_ALTERNATE_KEY_SHAPES)


def check_required_keys(event_type: str, data: dict) -> list[str]:
    """
    Return list of missing required keys for a known event_type.
    Returns [] if event_type is unknown (unknown events are allowed — no schema yet).

    For shape-discriminated event types (`_EVENT_ALTERNATE_KEY_SHAPES`),
    returns [] when any one of the alternate shapes is fully satisfied.
    When none matches, returns the SHORTEST missing-key list among the
    alternates so the diagnostic points at the closest near-match shape.

    Empty shapes are rejected at module load (see the assertion above);
    inside this loop, additionally skip empty shapes defensively (the
    assertion is the load-time guard; this is the runtime guard so the
    invariant cannot collapse via dict mutation).
    """
    alternates = _EVENT_ALTERNATE_KEY_SHAPES.get(event_type)
    if alternates is not None:
        # Shape-discriminated: any one fully-present shape clears the check.
        best_missing: list[str] | None = None
        for shape in alternates:
            if not shape:
                # Defence-in-depth — runtime mutation could bypass the
                # module-load assertion; treat empty as "shape disabled".
                continue
            missing = [k for k in shape if k not in data]
            if not missing:
                return []
            if best_missing is None or len(missing) < len(best_missing):
                best_missing = missing
        return best_missing or []

    required = _EVENT_REQUIRED_KEYS.get(event_type)
    if required is None:
        return []
    return [k for k in required if k not in data]
