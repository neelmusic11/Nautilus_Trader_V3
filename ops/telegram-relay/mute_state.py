"""
mute_state.py — In-memory mute state for Telegram alert suppression.

Muting does NOT suppress CRITICAL-severity events or OFFLINE alerts.
Mute state is not persisted — relay restart clears all mutes.

Mute levels:
  "all"   — suppress all non-CRITICAL non-OFFLINE alerts (max suppression)
  "info"  — suppress INFO-level only (trades, daily summary, month plan)
  "warn"  — suppress INFO + MEDIUM (above + warnings, stale data, metrics)

Usage:
  state = MuteState()
  state.set_mute("all", duration_minutes=60)
  state.is_muted("TRADE_ENTRY")   → True
  state.is_muted("CIRCUIT_BREAKER") → False (CRITICAL — always passes)
  state.clear()
"""
from __future__ import annotations

import threading
import time

# Events that bypass mute regardless of mute level.
# NTI-074: SOFTWARE_SL_TRIGGER added — it means a live stop-loss is actively
# firing and a market-exit order is being submitted.  The rate_limiter already
# treats it as CRITICAL (zero cooldown); mute must not suppress it either.
_ALWAYS_SEND = frozenset({
    "OFFLINE",
    "CIRCUIT_BREAKER",
    "KILL_SWITCH_TRIGGERED",
    "SOFTWARE_SL_TRIGGER",   # live SL firing — position being force-exited
    "ERROR",                 # relay-flagged errors always pass
})

# Events considered INFO level (suppressed by "info" and "all")
_INFO_EVENTS = frozenset({
    "TRADE_ENTRY",
    "TRADE_EXIT",
    "MONTH_PLAN",
    "REGIME_CHANGE",
    "ONLINE",
    "DAILY_SUMMARY",
})

# Events considered MEDIUM level (suppressed by "warn" and "all")
_MEDIUM_EVENTS = frozenset({
    "WARNING",
    "STALE_DATA",
    "STALE_DATA_RECOVERED",
    "CONTAINER_CPU",
    "CONTAINER_CPU_RECOVERED",
    "CONTAINER_MEM",
    "CONTAINER_MEM_RECOVERED",
    "UNHEALTHY",
    "UNHEALTHY_RECOVERED",
    "RESTART",
})


class MuteState:
    def __init__(self) -> None:
        self._lock:  threading.Lock = threading.Lock()
        self._level: str   = "none"   # "none" | "info" | "warn" | "all"
        self._until: float = 0.0      # Unix timestamp when mute expires

    def set_mute(self, level: str, duration_minutes: int = 60) -> None:
        """Activate mute at given level for duration_minutes."""
        with self._lock:
            self._level = level
            self._until = time.time() + duration_minutes * 60.0

    def clear(self) -> None:
        with self._lock:
            self._level = "none"
            self._until = 0.0

    @property
    def active(self) -> bool:
        with self._lock:
            if self._level == "none":
                return False
            if time.time() > self._until:
                self._level = "none"
                return False
            return True

    @property
    def level(self) -> str:
        with self._lock:
            if self._level == "none" or time.time() > self._until:
                return "none"
            return self._level

    @property
    def expires_at(self) -> float:
        with self._lock:
            return self._until

    def is_muted(self, event_type: str) -> bool:
        """
        Returns True if this event should be suppressed.
        CRITICAL/OFFLINE events always return False.
        """
        if event_type in _ALWAYS_SEND:
            return False
        with self._lock:
            if self._level == "none" or time.time() > self._until:
                self._level = "none"
                return False
            lvl = self._level
        if lvl == "all":
            return True
        if lvl in ("info", "warn") and event_type in _INFO_EVENTS:
            return True
        if lvl == "warn" and event_type in _MEDIUM_EVENTS:
            return True
        return False

    def describe(self) -> str:
        """Human-readable mute state for confirm prompts."""
        with self._lock:
            if self._level == "none" or time.time() > self._until:
                return "not muted"
            remaining = max(0, int((self._until - time.time()) / 60))
            level_desc = {
                "all":  "all non-critical alerts",
                "warn": "INFO + MEDIUM alerts (trades, warnings, staleness, metrics)",
                "info": "INFO alerts only (trades, summaries)",
            }.get(self._level, self._level)
        return f"muting {level_desc} for {remaining} more minutes"
