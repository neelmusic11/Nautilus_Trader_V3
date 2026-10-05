"""
auto_remediation.py — Rule-based auto-remediation engine for the telegram-relay.

Watches health events and takes automatic action for well-understood failure modes.
All auto-actions are logged to Telegram with "[AUTO]" prefix.

Rules:
  Auto-fix (execute + notify):
    R1: UNHEALTHY for >2 consecutive checks → restart container (30 min cooldown)
    R2: STALE_DATA >30 min + updater healthy → restart data-updater (60 min cooldown)
    R3: CONTAINER_MEM >95% + 0 restarts in last hour → restart container (60 min cooldown)

  Notify-only (suggest action, don't execute):
    R4: Restart count >= 3 in 10 min → crash loop detected
    R5: KILL_SWITCH_TRIGGERED → review before restart
    R6: CONTAINER_CPU sustained >90% for 3+ checks → sustained high CPU
    R7: All strategy containers unhealthy simultaneously → infrastructure issue
    R8: OFFLINE >5 min without ONLINE → container not recovering

Safety guardrails:
  - Max 1 auto-restart per container per 30 min
  - Max 3 total auto-restarts per hour
  - Never auto-restart if restart_count >= 3 (crash loop)
  - Never auto-restart nautilus-postgres or nautilus-redis
  - /auto_off disables all auto-fix rules globally
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any
from uuid import uuid4

log = logging.getLogger(__name__)

# ── Global enable/disable ────────────────────────────────────────────────────

_enabled: bool = True  # starts enabled; /auto_off sets to False


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = value
    log.info(f"[auto_remediation] {'ENABLED' if value else 'DISABLED'}")


def is_enabled() -> bool:
    return _enabled


# ── Infrastructure containers — never auto-restart ──────────────────────────

_INFRA_BLACKLIST = frozenset({
    "nautilus-postgres",
    "nautilus-redis",
    "docker-socket-proxy",
})

# ── State tracking ───────────────────────────────────────────────────────────


class RemediationState:
    """Tracks event history for rule evaluation."""

    def __init__(self) -> None:
        # container_name → timestamp of last auto-action
        self.last_action: dict[str, float] = {}
        # container_name → consecutive unhealthy count
        self.consecutive_unhealthy: dict[str, int] = {}
        # container_name → consecutive high CPU count
        self.consecutive_high_cpu: dict[str, int] = {}
        # container_name → last OFFLINE timestamp (cleared on ONLINE)
        self.offline_since: dict[str, float] = {}
        # global: timestamps of all auto-actions in last hour
        self.global_actions: list[float] = []

    def record_action(self, container: str) -> None:
        """Record that an auto-action was taken."""
        now = time.time()
        self.last_action[container] = now
        self.global_actions.append(now)
        # Prune old entries
        cutoff = now - 3600
        self.global_actions = [t for t in self.global_actions if t > cutoff]

    def can_act(self, container: str, cooldown_s: int = 1800) -> bool:
        """Check if an auto-action is allowed for this container."""
        if container in _INFRA_BLACKLIST:
            return False
        now = time.time()
        # Per-container cooldown
        last = self.last_action.get(container, 0.0)
        if now - last < cooldown_s:
            return False
        # Global hourly cap (max 3)
        cutoff = now - 3600
        recent = sum(1 for t in self.global_actions if t > cutoff)
        if recent >= 3:
            return False
        return True


_state = RemediationState()
_state_lock = threading.Lock()  # F20.3: guard concurrent access to _state


# ── Rule evaluation ──────────────────────────────────────────────────────────

def evaluate_event(
    event_type: str,
    data: dict[str, Any],
    send_fn: Any = None,
) -> str | None:
    """
    Evaluate an event against remediation rules.

    Args:
        event_type: The event type string (e.g. "UNHEALTHY", "STALE_DATA")
        data: Event data dict (includes strategy_id, container, etc.)
        send_fn: Callable(message: str) to send a Telegram notification.
                 If None, notify-only rules are skipped.

    Returns:
        "auto_fixed" if an auto-fix rule fired,
        "notified" if a notify-only rule fired,
        None if no rule matched.
    """
    if not _enabled:
        return None

    with _state_lock:
        return _evaluate_event_locked(event_type, data, send_fn)


def _evaluate_event_locked(
    event_type: str,
    data: dict[str, Any],
    send_fn: Any = None,
) -> str | None:
    container = data.get("container", data.get("strategy_id", ""))

    # ── R1: UNHEALTHY → restart after 2 consecutive checks ──────────────
    if event_type == "UNHEALTHY":
        count = _state.consecutive_unhealthy.get(container, 0) + 1
        _state.consecutive_unhealthy[container] = count

        if count >= 2 and _state.can_act(container, cooldown_s=1800):
            # Check restart count first — don't restart crash-looping containers
            restart_count = data.get("restart_count", 0)
            if restart_count >= 3:
                if send_fn:
                    send_fn(
                        f"[AUTO] <b>{_esc(container)}</b> unhealthy but in crash loop "
                        f"({restart_count} restarts). Manual intervention needed."
                    )
                return "notified"

            ok = _do_restart(container, send_fn)
            if ok and send_fn:
                send_fn(f"[AUTO] Restarted <b>{_esc(container)}</b> (unhealthy for {count} checks)")
                _state.consecutive_unhealthy[container] = 0
            return "auto_fixed" if ok else None

    elif event_type == "UNHEALTHY_RECOVERED":
        _state.consecutive_unhealthy.pop(container, None)

    # ── R2: STALE_DATA → restart data-updater ───────────────────────────
    elif event_type == "STALE_DATA":
        age_h = data.get("age_hours", 0.0)
        # Item 51-D (2026-04-26): container name was the V2 ATvN-era
        # "at-binance-data-updater"; V3 names it "nt-v3-binance-data-updater"
        # so the auto-remediation always failed with "Container not
        # found". Updated to match the V3 deploy.
        target = "nt-v3-binance-data-updater"
        if age_h >= 0.5 and _state.can_act(target, cooldown_s=3600):
            ok = _do_restart(target, send_fn)
            if ok and send_fn:
                send_fn(
                    f"[AUTO] Restarted <b>data-updater</b> "
                    f"(data stale for {age_h:.1f}h)"
                )
            return "auto_fixed" if ok else None

    # ── R3: CONTAINER_MEM >95% → restart ────────────────────────────────
    elif event_type == "CONTAINER_MEM":
        mem_pct = data.get("mem_pct", 0.0)
        restart_count = data.get("restart_count", 0)
        if mem_pct > 95 and restart_count < 3 and _state.can_act(container, cooldown_s=3600):
            ok = _do_restart(container, send_fn)
            if ok and send_fn:
                send_fn(
                    f"[AUTO] Restarted <b>{_esc(container)}</b> "
                    f"(memory at {mem_pct:.1f}%)"
                )
            return "auto_fixed" if ok else None

    # ── R4: Restart loop detection (notify-only) ────────────────────────
    if event_type == "RESTART":
        restart_count = data.get("restart_count", 0)
        if restart_count >= 3 and send_fn:
            send_fn(
                f"[AUTO] Crash loop detected: <b>{_esc(container)}</b> "
                f"({restart_count} restarts). Check /logs {_esc(container)}. "
                f"Manual intervention likely needed."
            )
            return "notified"

    # ── R5: KILL_SWITCH_TRIGGERED (notify-only) ─────────────────────────
    if event_type == "KILL_SWITCH_TRIGGERED" and send_fn:
        send_fn(
            f"[AUTO] Kill switch fired on <b>{_esc(container)}</b>. "
            f"Review /pnl 1 and /positions before restarting."
        )
        return "notified"

    # ── R6: Sustained high CPU (notify-only) ────────────────────────────
    if event_type == "CONTAINER_CPU":
        cpu_pct = data.get("cpu_pct", 0.0)
        if cpu_pct > 90:
            count = _state.consecutive_high_cpu.get(container, 0) + 1
            _state.consecutive_high_cpu[container] = count
            if count >= 3 and send_fn:
                send_fn(
                    f"[AUTO] Sustained high CPU on <b>{_esc(container)}</b> "
                    f"({cpu_pct:.1f}% for {count} checks). "
                    f"Consider /restart {_esc(container)} if not in calibration."
                )
                _state.consecutive_high_cpu[container] = 0
                return "notified"
        else:
            _state.consecutive_high_cpu.pop(container, None)
    elif event_type == "CONTAINER_CPU_RECOVERED":
        _state.consecutive_high_cpu.pop(container, None)

    # ── R8: OFFLINE without recovery (notify-only) ──────────────────────
    if event_type == "OFFLINE":
        _state.offline_since[container] = time.time()
    elif event_type == "ONLINE":
        _state.offline_since.pop(container, None)

    # Check for prolonged offline (called periodically, not per-event)
    # This is handled in check_prolonged_offline() below.

    return None


def check_prolonged_offline(send_fn: Any = None) -> None:
    """Check for containers offline >5 min without recovery. Call periodically."""
    if not _enabled or not send_fn:
        return
    with _state_lock:
        now = time.time()
        for container, since in list(_state.offline_since.items()):
            if now - since > 300:  # 5 minutes
                send_fn(
                    f"[AUTO] <b>{_esc(container)}</b> offline for "
                    f"{(now - since) / 60:.0f} min and not recovering. "
                    f"Try /startc {_esc(container)}."
                )
                # Only notify once — remove from tracking
                _state.offline_since.pop(container, None)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _esc(s: str) -> str:
    import html
    return html.escape(str(s))


def _do_restart(name_or_alias: str, send_fn: Any = None) -> bool:
    """Restart only a strategy confirmed to be in NOT_KILLED terminal state."""
    state_name = "UNKNOWN"
    info: dict[str, Any] | None = None
    strategy_id = ""
    container_id = ""
    expected_client_addr = ""
    try:
        from kill_switch_daemon import TerminalKilledState, get_terminal_killed_state
        from queries import resolve_container_info

        info = resolve_container_info(name_or_alias)
        strategy_id = str(info.get("strategy_id") or "").strip() if isinstance(info, dict) else ""
        container_id = str(info.get("id") or "").strip() if isinstance(info, dict) else ""
        expected_client_addr = str(info.get("postgres_client_addr") or "").strip() if isinstance(info, dict) else ""
        is_strategy = bool(info.get("is_strategy")) if isinstance(info, dict) else False
        target = str(name_or_alias or "").strip().lower()
        exact_mapping = bool(info) and target in {
            str(info.get("name") or "").strip().lower(),
            strategy_id.lower(),
        }
        state = (
            get_terminal_killed_state(strategy_id)
            if strategy_id and container_id and expected_client_addr and is_strategy and exact_mapping
            else TerminalKilledState.UNKNOWN
        )
        if state is TerminalKilledState.NOT_KILLED:
            state_name = TerminalKilledState.NOT_KILLED.value
        elif state is TerminalKilledState.KILLED:
            state_name = TerminalKilledState.KILLED.value
    except Exception as exc:
        log.warning(f"[auto_remediation] Terminal kill-state lookup failed for {name_or_alias}: {exc}")

    if state_name != "NOT_KILLED":
        log.warning(
            "[auto_remediation] Restart blocked for %s: terminal kill state is %s",
            name_or_alias,
            state_name,
        )
        if send_fn:
            send_fn(
                f"[AUTO] Restart blocked for <b>{_esc(name_or_alias)}</b>: "
                f"terminal kill state is <b>{_esc(state_name)}</b>. "
                "Manual operator review is required; no restart was attempted."
            )
        return False

    pending = None
    docker_succeeded = False
    try:
        import restart_baselines
        from queries import restart_container_exact, trusted_pg_transaction

        correlation_id = uuid4()
        pending = restart_baselines.create_pending_restart(
            strategy_id=strategy_id,
            container_id=container_id,
            expected_client_addr=expected_client_addr,
            source="auto_remediation",
            correlation_id=correlation_id,
        )

        # The parent row remains locked from the exact identity/latch recheck,
        # through Docker POST, until ACTUATED/FAILED is durable. Replacement
        # registration therefore cannot observe a still-PENDING event.
        with trusted_pg_transaction() as conn:
            ok, detail = restart_container_exact(
                container_id,
                strategy_id,
                connection=conn,
                expected_client_addr=expected_client_addr,
            )
            docker_succeeded = bool(ok)
            if ok:
                restart_baselines.mark_actuated(conn, pending.id)
            else:
                restart_baselines.mark_failed(conn, pending.id, detail)

        if not ok:
            log.warning(f"[auto_remediation] Restart failed for {name_or_alias}: {detail}")
            return False

        _state.record_action(name_or_alias)
        log.info("[auto_remediation] Restarted %s event=%s", name_or_alias, pending.id)
        if send_fn:
            send_fn(
                f"[AUTO] Restart event <b>{_esc(pending.id)}</b> for "
                f"<b>{_esc(name_or_alias)}</b> is ACTUATED — waiting for first "
                "healthy equity snapshot."
            )
        return True
    except Exception as exc:
        log.warning(f"[auto_remediation] Restart exception for {name_or_alias}: {exc}")
        if send_fn:
            if docker_succeeded and pending is not None:
                send_fn(
                    f"[AUTO] CRITICAL: exact restart occurred for <b>{_esc(name_or_alias)}</b> "
                    f"but event <b>{_esc(pending.id)}</b> could not transition; it remains "
                    "PENDING/unavailable. Operator review is required."
                )
            else:
                send_fn(
                    f"[AUTO] Restart blocked for <b>{_esc(name_or_alias)}</b>: "
                    "durable restart-baseline evidence could not be persisted."
                )
        return False
