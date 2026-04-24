"""
Shared strategy liveness helpers.

Used by both:
  - S6 custom runtime poll-loop strategies
  - S7 / native Nautilus strategies

This keeps heartbeat, market-data freshness, and Docker health-file writes on one
consistent API instead of ad hoc per-strategy logic.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


def bind_periodic_timer(clock: Any, *, name: str, interval: Any, callback: Any, fire_immediately: bool = False):
    """Register a Nautilus timer with an explicit callback.

    Bare set_timer() calls are banned in app code because they silently fall back to
    the actor default event handler, which is easy to misunderstand.
    """
    if callback is None:
        raise ValueError("bind_periodic_timer requires an explicit callback")
    return clock.set_timer(
        name=name,
        interval=interval,
        callback=callback,
        fire_immediately=fire_immediately,
    )


@dataclass
class StrategyLivenessReporter:
    client: Optional[Any] = None
    health_file: Optional[Path | str] = None
    logger: Optional[Any] = None
    label: str = "strategy"

    def _log(self, level: str, message: str) -> None:
        if not self.logger:
            return
        fn = getattr(self.logger, level, None)
        if callable(fn):
            fn(message)

    def _call(self, label: str, fn: Any, *args, **kwargs) -> bool:
        if fn is None:
            return False
        try:
            fn(*args, **kwargs)
            return True
        except Exception as exc:
            self._log("warning", f"[liveness] {label} failed: {type(exc).__name__}: {exc}")
            return False

    def _write_health(self) -> bool:
        if not self.health_file:
            return False
        path = Path(self.health_file)
        try:
            path.write_text(str(time.time()))
            return True
        except Exception as exc:
            self._log("warning", f"[liveness] health write failed: {type(exc).__name__}: {exc}")
            return False

    def runtime_tick(self, status: str = "online") -> None:
        self._write_health()
        if self.client is not None:
            self._call("heartbeat", self.client.heartbeat, status=status)

    def data_tick(self, ts: Any = None) -> None:
        if self.client is not None:
            self._call("data_tick", self.client.report_data_seen, ts)

    def equity_tick(
        self,
        *,
        equity: float,
        open_pnl: float = 0.0,
        drawdown_pct: float | None = None,
        open_positions: int = 0,
    ) -> None:
        if self.client is not None:
            self._call(
                "equity_tick",
                self.client.report_equity,
                equity=equity,
                open_pnl=open_pnl,
                drawdown_pct=drawdown_pct,
                open_positions=open_positions,
            )
