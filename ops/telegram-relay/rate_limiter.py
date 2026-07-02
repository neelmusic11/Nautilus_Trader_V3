"""
rate_limiter.py — Per-key cooldown for Telegram alert suppression.

Mirrors the cooldown logic in telegram_alerts.py but applies globally
across all strategies at the relay layer.

Severity tiers:
  CRITICAL / recovery events (zero cooldown — always fire immediately):
    OFFLINE, ONLINE, RESTART, CIRCUIT_BREAKER, SOFTWARE_SL_TRIGGER,
    STALE_DATA_RECOVERED, CONTAINER_CPU_RECOVERED, CONTAINER_MEM_RECOVERED,
    UNHEALTHY_RECOVERED
    These bypass the cooldown dict entirely and return True on every call.

  Rate-limited events (per-key cooldown in seconds):
    ERROR              60   — max 1 per min per strategy
    WARNING           120   — max 1 per 2 min per strategy
    CALIBRATION_FAILED 300  — max 1 per 5 min per strategy
    STALE_DATA        1800  — max 1 per 30 min
    CONTAINER_CPU      300  — CPU spike alerting
    CONTAINER_MEM      300  — memory spike alerting
    UNHEALTHY          300  — Docker HEALTHCHECK failures

  Unrestricted events (zero cooldown, NOT in _ZERO_COOLDOWN_EVENTS):
    container_restart  0   — always fire on restart
    trades/lifecycle   0   — no rate limit (every trade matters)
"""
from __future__ import annotations

import threading
import time

# ── Zero-cooldown (CRITICAL + recovery) — always fire immediately ─────────────
# These events represent severe failures or confirmed recoveries.
# Suppressing them would leave the operator unaware of critical state changes.
_ZERO_COOLDOWN_EVENTS: frozenset[str] = frozenset({
    "OFFLINE",
    "ONLINE",
    "RESTART",
    "CIRCUIT_BREAKER",
    "SOFTWARE_SL_TRIGGER",
    "STALE_DATA_RECOVERED",
    "CONTAINER_CPU_RECOVERED",
    "CONTAINER_MEM_RECOVERED",
    "UNHEALTHY_RECOVERED",
    # Tier 1 — every margin rejection matters (blocks trading)
    "MARGIN_INSUFFICIENT",
    "REDUCE_ONLY_REJECTED",
    "RISK_LIMIT_EXCEEDED",
    # Phase I (I-1) — a dropped protective/exit order = potential naked position.
    "ORDER_SUBMIT_RATE_DROPPED",
})

# NTI-074: Keys are UPPERCASE to match event_type convention.
# CIRCUIT_BREAKER is intentionally absent — it is in _ZERO_COOLDOWN_EVENTS
# and always fires immediately; a cooldown entry here would be dead code.
_COOLDOWNS: dict[str, float] = {
    "ERROR":              60.0,
    "WARNING":           120.0,
    "CALIBRATION_FAILED": 300.0,
    "STALE_DATA":        1800.0,
    "CONTAINER_CPU":      300.0,
    "CONTAINER_MEM":      300.0,
    "UNHEALTHY":          300.0,
    # ── Tier 1: order rejections — zero cooldown (every rejection matters) ───
    "MARGIN_INSUFFICIENT":    0.0,
    "REDUCE_ONLY_REJECTED":   0.0,
    "RISK_LIMIT_EXCEEDED":    0.0,
    "ORDER_SUBMIT_RATE_DROPPED": 0.0,  # I-1: dropped safety order = potential naked position
    "MAX_OPEN_ORDERS":       60.0,   # can fire in bursts — 1 per min
    # ── Tier 2: operator-actionable ──────────────────────────────────────────
    "RATE_LIMIT_HIT":       300.0,   # 5 min — Binance resets quotas quickly
    "CLOCK_DRIFT":          300.0,   # 5 min — only fires on retry exhaustion
    "INSTRUMENT_FILTER":    300.0,   # 5 min per strategy
    "SYMBOL_DELISTED":     3600.0,   # 1 h — stop repeating once known
    "STOP_WOULD_TRIGGER":    60.0,   # 1 min — frequent during volatile bars
    "UNABLE_TO_FILL":       120.0,   # 2 min
}
_DEFAULT_COOLDOWN = 0.0  # trades, ONLINE, OFFLINE, MONTH_PLAN — no rate limit
_MAX_ENTRIES = 500       # maximum _last_sent entries before oldest-entry eviction


class RateLimiter:
    """
    Thread-safe per-key rate limiter.

    Keys are typically ``"{strategy_id}:{event_type}"`` to scope cooldowns
    per-strategy, or plain event types for global events (stale_data).

    Severity routing:
      - If event_type is in _ZERO_COOLDOWN_EVENTS: always allowed (no cooldown check).
      - Otherwise: cooldown from _COOLDOWNS dict (or _DEFAULT_COOLDOWN = 0 = always allowed).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_sent: dict[str, float] = {}

    def is_allowed(self, key: str) -> bool:
        """
        Return True if the event is allowed to send now.
        Registers the send timestamp on True (so don't call twice).

        CRITICAL / recovery events (in _ZERO_COOLDOWN_EVENTS) always return True
        immediately, regardless of previous send history.
        """
        # Determine event_type from key (may be "strategy_id:EVENT_TYPE" or plain "EVENT_TYPE")
        parts = key.split(":", 1)
        event_type = parts[-1] if len(parts) == 2 else key

        # Severity tier 1: zero-cooldown events always fire
        if event_type in _ZERO_COOLDOWN_EVENTS:
            return True

        cooldown = _COOLDOWNS.get(event_type, _DEFAULT_COOLDOWN)

        if cooldown <= 0:
            return True

        with self._lock:
            now = time.time()
            last = self._last_sent.get(key, 0.0)
            if now - last < cooldown:
                return False
            self._last_sent[key] = now
            # Evict oldest entry when dict exceeds cap (unbounded-growth guard)
            if len(self._last_sent) > _MAX_ENTRIES:
                oldest = min(self._last_sent, key=self._last_sent.__getitem__)
                self._last_sent.pop(oldest, None)
            return True

    def reset(self, key: str) -> None:
        """Force-reset a key (e.g. on recovery — allow next alert immediately)."""
        with self._lock:
            self._last_sent.pop(key, None)
