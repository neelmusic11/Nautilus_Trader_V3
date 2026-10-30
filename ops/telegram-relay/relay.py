"""
relay.py — telegram-relay main process.

Architecture:
  asyncio event loop with six concurrent tasks:
    1. pg_subscriber          — consumes ``nautilus_events`` PG LISTEN channel
    2. docker_listener        — streams Docker daemon events (ONLINE/OFFLINE/UNHEALTHY)
    3. restart_poller         — polls container inspect for RestartCount increases
    4. bot_poller             — long-polls Telegram getUpdates for commands
    5. data_staleness_poller  — polls SQLite DB for stale candles / market_caps
    6. stats_poller           — polls Docker stats for CPU + memory spikes

All tasks call ``_on_event(event_type, data)`` which:
  - Builds a rate-limit key: ``"{strategy_id}:{event_type}"``
  - Checks rate limiter
  - Formats HTML message via formatter
  - Sends via sender (in thread executor to avoid blocking loop)

Environment variables:
  TELEGRAM_BOT_TOKEN_FILE   — path to Docker secret file (required)
  TELEGRAM_BOT_TOKEN        — direct token (fallback)
  TELEGRAM_CHAT_ID_WRITE_PATH — writable path for chat_id file (relay only)
  TRADING_OPS_DSN_FILE      — path to Docker secret file for PG event subscriber DSN
  TRADING_OPS_DSN           — direct PG DSN (fallback)
  DOCKER_SOCK               — override Docker socket path (default /var/run/docker.sock)
  PG_MARKETDATA_DSN_FILE   — path to Docker secret file containing PG DSN (staleness poller)
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import auto_remediation
import formatter

# ── Local imports ─────────────────────────────────────────────────────────────
import sender
from nui.sdk.settings import get_settings
from bot_handler import BotHandler
from chat_id_store import ChatIdStore
from daily_summary import run_daily_summary_task
from data_staleness_poller import run_data_staleness_poller
from docker_listener import run_docker_listener, run_restart_poller
from event_schema import check_required_keys, SAFETY_EVENT_TYPES
from kill_switch_daemon import KillSwitchState, run_kill_switch_daemon
from margin_poller import run_margin_poller
from mute_state import MuteState
from rate_limiter import RateLimiter
from pg_subscriber import run_pg_subscriber
from stats_poller import run_stats_poller

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt = "%Y-%m-%d %H:%M:%S",
    stream  = sys.stdout,
)
log = logging.getLogger("relay")


# ── Credential helpers ────────────────────────────────────────────────────────

def _read_secret(env_var: str, file_var: str) -> str:
    """Read a secret from a Docker secret file or direct env var."""
    file_path = os.environ.get(file_var, "").strip()
    if file_path:
        p = Path(file_path)
        if p.exists():
            return p.read_text().strip()
    direct = os.environ.get(env_var, "").strip()
    if direct and "/" in direct:
        p = Path(direct)
        if p.exists():
            return p.read_text().strip()
    return direct


# ── Main Relay class ──────────────────────────────────────────────────────────

class Relay:
    """
    Central event hub — receives events from PG + Docker, dispatches alerts.
    """

    def __init__(self) -> None:
        # Fail invalid immutable rollout configuration before credentials or
        # database capability paths are read.
        self._settings = get_settings()
        self._token    = _read_secret("TELEGRAM_BOT_TOKEN",  "TELEGRAM_BOT_TOKEN_FILE")
        # AUD-025: canonical DSN resolver. Returns "" on miss (graceful-degrade
        # preserved — relay run() at :379-385 skips pg_subscriber on empty DSN).
        from dsn import resolve_dsn_or_none
        self._trading_ops_dsn = resolve_dsn_or_none("trading_ops") or ""
        self._sock     = os.environ.get("DOCKER_SOCK", "/var/run/docker.sock")
        self._pg_marketdata_dsn_file = os.environ.get(
            "PG_MARKETDATA_DSN_FILE", "/run/secrets/pg_marketdata_dsn"
        )

        self._store    = ChatIdStore()
        self._limiter  = RateLimiter()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tg-send")
        self._handler  = BotHandler(
            chat_id_store  = self._store,
            sender_module  = sender,
            token          = self._token,
            relay          = self,
        )

        # Track monitored containers (populated by Docker events)
        self._monitored_containers: dict[str, str] = {}  # container_name → strategy_id

        # getUpdates offset — loaded from DB on startup (NTI-073: replay protection)
        try:
            import commands_writer as _cw
            self._update_offset: int = _cw.read_update_offset()
            if self._update_offset:
                log.info(f"[relay] Resuming from update_offset={self._update_offset}")
        except Exception:
            self._update_offset = 0

        # T-P1-06: per-event-type cooldown for the malformed-safety-event
        # quarantine side effects (durable row + operator alert). The forward
        # BLOCK is unconditional; this only throttles the row/alert so a broken
        # producer looping malformed safety events cannot flood Telegram or the
        # events table (every occurrence is still logged).
        self._quarantine_last: dict[tuple, float] = {}  # (event_type, missing-shape) -> last monotonic
        self._QUARANTINE_COOLDOWN_S: float = 60.0

        # Mute state — checked in on_event before sending
        self._mute_state: MuteState = MuteState()
        # Kill switch shared state — referenced by BotHandler /resume
        self._kill_switch_state: KillSwitchState = KillSwitchState()

        if not self._token:
            log.error("[relay] TELEGRAM_BOT_TOKEN not set — relay cannot send alerts")
        else:
            self._validate_token_on_startup()

        if not self._trading_ops_dsn:
            log.warning("[relay] TRADING_OPS_DSN not set — PG subscriber will be skipped")

        log.info("[relay] Initialized")

    def _validate_token_on_startup(self) -> None:
        """
        Call Telegram getMe synchronously at startup.
        A bad token is immediately visible in logs rather than silently
        failing minutes later inside a debug-level bot poller exception.
        """
        import json as _json
        import urllib.request as _urllib
        token = self._token

        # Structural check: valid token is "<digits>:<35+ chars>"
        parts = token.split(":", 1)
        if len(parts) != 2 or not parts[0].isdigit():
            log.error(
                "[relay] INVALID TOKEN FORMAT — expected '<bot_id>:<secret>' "
                f"(e.g. 7123456789:AAFxxx...). Got {len(token)}-char string. "
                "Get the full token from @BotFather → /mybots → API Token."
            )
            return

        url = f"https://api.telegram.org/bot{token}/getMe"
        try:
            with _urllib.urlopen(url, timeout=10) as resp:
                data = _json.loads(resp.read())
            if data.get("ok"):
                bot = data["result"]
                log.info(
                    f"[relay] Bot token VALID — @{bot.get('username')} "
                    f"(id={bot.get('id')})"
                )
            else:
                log.error(
                    f"[relay] Bot token REJECTED by Telegram: {data.get('description')} "
                    "— re-generate in @BotFather → /mybots → Revoke token"
                )
        except Exception as exc:
            log.warning(f"[relay] getMe check failed (network?): {exc} — will retry via poller")

    # ── Public: receive event ──────────────────────────────────────────────────

    async def on_event(self, event_type: str, data: dict) -> None:
        """
        Central event handler — called by pg_subscriber, docker_listener,
        restart_poller.
        """
        # T-P1-06: control-integrity SAFETY events are validated against the RAW
        # caller payload BEFORE normalization — the setdefault below injects
        # strategy_id/ts, which would otherwise MASK a producer that omitted a
        # required key (F3). A malformed safety event is REJECTED: a corrupted
        # kill/margin alert on the fund-touching path must not be trusted to
        # format/route correctly, so quarantine it + alert the operator instead
        # of forwarding.
        if event_type in SAFETY_EVENT_TYPES:
            safety_missing = check_required_keys(event_type, data)
            if safety_missing:
                await self._quarantine_safety_event(event_type, dict(data), safety_missing)
                return

        # NTI-070: normalize — copy dict (never mutate caller's), inject ts if absent
        data = {**data}
        data.setdefault("ts", time.time())
        data.setdefault("strategy_id", "system")

        # Advisory schema check for NON-safety events — warn-and-continue.
        missing = check_required_keys(event_type, data)
        if missing:
            log.warning(f"[relay] {event_type!r} missing required keys: {missing} | event_type={event_type} error_code=MISSING_EVENT_KEYS component=TelegramRelay severity=WARNING")

        strategy_id = data["strategy_id"]

        # Rate-limit key: scoped per strategy for per-strategy events
        rate_key = f"{strategy_id}:{event_type}"
        if not self._limiter.is_allowed(rate_key):
            log.debug(f"[relay] Rate-limited: {rate_key}")
            try:
                import commands_writer as _cw
                _cw.write_notification_log(event_type=event_type, strategy_id=strategy_id, state="rate_limited")
            except Exception:
                pass
            return

        # Mute check — suppress non-critical alerts if operator has muted
        if self._mute_state.is_muted(event_type):
            log.debug(f"[relay] Muted: {event_type} for {strategy_id}")
            try:
                import commands_writer as _cw
                _cw.write_notification_log(event_type=event_type, strategy_id=strategy_id, state="muted")
            except Exception:
                pass
            return

        # Format message
        msg = formatter.format_event(event_type, data)
        if msg is None:
            log.debug(f"[relay] No formatter for event_type={event_type!r}")
            return

        # Track container state for /status responses
        container = data.get("container")
        if container:
            if event_type == "ONLINE":
                self._monitored_containers[container] = strategy_id
            elif event_type == "OFFLINE":
                self._monitored_containers.pop(container, None)

        # Send in thread executor (urllib is blocking)
        chat_id = self._store.load()
        if not chat_id:
            log.debug(f"[relay] No chat_id registered — skipping {event_type}")
            return

        loop = asyncio.get_running_loop()
        ok: bool = await loop.run_in_executor(
            self._executor,
            sender.send_message, self._token, chat_id, msg
        )
        if ok:
            log.info(f"[relay] Sent {event_type!r} for {strategy_id!r}")
        else:
            log.warning(f"[relay] Send FAILED {event_type!r} for {strategy_id!r} | event_type={event_type} strategy_id={strategy_id} error_code=TELEGRAM_SEND_FAIL component=TelegramRelay severity=WARNING")

        # NTI-063: persist delivery state for observability and retry diagnostics
        try:
            import commands_writer as _cw
            _cw.write_notification_log(
                event_type  = event_type,
                strategy_id = strategy_id,
                payload     = {k: str(v) for k, v in data.items() if k not in ("raw",)},
                state       = "sent" if ok else "failed",
            )
        except Exception:
            pass

        # Auto-remediation: evaluate event against rule engine
        def _send_auto(text: str) -> None:
            sender.send_message(self._token, chat_id, text)

        try:
            await loop.run_in_executor(
                self._executor,
                auto_remediation.evaluate_event, event_type, data, _send_auto,
            )
        except Exception as exc:
            log.debug(f"[relay] auto_remediation error: {exc}")

    # ── T-P1-06: malformed safety-event quarantine ─────────────────────────────

    async def _quarantine_safety_event(self, event_type: str, data: dict, missing: list) -> None:
        """Block a malformed control-integrity event and surface it to the operator.

        Persists a durable quarantine row and sends ONE operator alert, both
        rendered from the event_type + missing keys ALONE — never from the absent
        fields — so a corrupted kill/margin event is surfaced, not silently
        swallowed. The event is NOT formatted/forwarded.

        The blocking PG write and Telegram send are offloaded to the executor
        (R1 audit F1) so a slow/unreachable PG or Telegram cannot stall the shared
        relay event loop. The durable row + alert are throttled per event_type
        (F2) so a broken producer looping malformed events cannot flood; the
        forward-BLOCK and the log line are unconditional (every occurrence recorded).
        """
        strategy_id = data.get("strategy_id") or "system"
        missing = list(missing)
        log.error(
            f"[relay] QUARANTINED malformed safety event {event_type!r} "
            f"(missing {sorted(missing)}) for {strategy_id!r} — NOT forwarded | "
            f"event_type={event_type} error_code=SAFETY_EVENT_QUARANTINED "
            f"component=TelegramRelay severity=ERROR"
        )
        # Cooldown key = (event_type, defect shape) so a genuinely DISTINCT malformed
        # shape still surfaces once, while a producer looping the SAME malformed
        # event is throttled (R2 audit N1).
        now = time.monotonic()
        cooldown_key = (event_type, tuple(sorted(missing)))
        last = self._quarantine_last.get(cooldown_key, 0.0)
        if (now - last) < self._QUARANTINE_COOLDOWN_S:
            log.warning(f"[relay] quarantine row+alert for {event_type!r} missing "
                        f"{sorted(missing)} throttled (< {self._QUARANTINE_COOLDOWN_S:.0f}s "
                        "since last identical) — event still blocked")
            return
        self._quarantine_last[cooldown_key] = now

        loop = asyncio.get_running_loop()
        try:
            import commands_writer as _cw
            await loop.run_in_executor(
                self._executor,
                lambda: _cw.write_quarantined_event(
                    event_type=event_type,
                    strategy_id=strategy_id,
                    payload=data,
                    missing_keys=missing,
                ),
            )
        except Exception as exc:
            log.error(f"[relay] quarantine persistence raised unexpectedly: {exc}")
        try:
            await loop.run_in_executor(self._executor, self._send_quarantine_alert, event_type, missing)
        except Exception as exc:
            log.error(f"[relay] quarantine alert dispatch raised unexpectedly: {exc}")

    def _send_quarantine_alert(self, event_type: str, missing) -> None:
        """Operator alert for a quarantined safety event.

        Rendered from event_type + missing keys ONLY (never the absent fields) and
        it deliberately BYPASSES the mute/rate-limit gates — a malformed safety
        event must always reach the operator. Best-effort on the Telegram side.
        """
        chat_id = self._store.load()
        if not chat_id:
            log.error("[relay] No chat_id registered — cannot alert operator to "
                      f"quarantined safety event {event_type!r}")
            return
        text = (
            "⚠️ MALFORMED SAFETY EVENT BLOCKED\n"
            f"Type: {event_type}\n"
            f"Missing required fields: {', '.join(sorted(missing))}\n"
            "It was NOT forwarded because it could not be trusted to format "
            "correctly. Check the producer that emitted it and the "
            "quarantined_event rows in the events table."
        )
        try:
            sender.send_message(self._token, chat_id, text)
        except Exception as exc:
            log.error(f"[relay] FAILED to send quarantine alert for {event_type!r}: {exc}")

    # ── Bot poll loop ──────────────────────────────────────────────────────────

    async def _run_bot_poller(self) -> None:
        """Long-poll Telegram for incoming commands."""
        log.info("[relay] Starting bot command poller")
        while True:
            try:
                loop = asyncio.get_running_loop()
                updates = await loop.run_in_executor(
                    self._executor,
                    sender.get_updates, self._token, self._update_offset
                )
                if updates:
                    log.info(f"[relay] Bot poller got {len(updates)} update(s), offset={self._update_offset}")
                new_offset = self._update_offset
                for update in updates:
                    new_offset = max(new_offset, update.get("update_id", 0) + 1)
                    await self._handler.handle_update(update)

                # NTI-073: persist offset after processing all updates in batch
                # so a restart after this point will not re-deliver these updates.
                if new_offset != self._update_offset:
                    self._update_offset = new_offset
                    try:
                        import commands_writer as _cw
                        _cw.write_update_offset(new_offset)
                    except Exception:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # WARNING not DEBUG — bot poller failure is visible in production logs.
                # Common causes: invalid token (404), Telegram outage (network), rate limit.
                log.warning(f"[relay] Bot poller error ({type(exc).__name__}): {exc}")
                await asyncio.sleep(5)

    # ── Main run ───────────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Start all tasks and run until cancelled."""
        log.info("[relay] Starting telegram-relay")

        async def _startup_announce() -> None:
            await asyncio.sleep(5)
            chat_id = self._store.load()
            if chat_id:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    self._executor,
                    self._handler.send_startup_announcement, chat_id
                )

        async def _auto_remediation_poller() -> None:
            """Periodically check for prolonged offline containers (R8)."""
            await asyncio.sleep(60)  # initial delay
            while True:
                try:
                    chat_id = self._store.load()
                    if chat_id:
                        def _send_auto(text: str) -> None:
                            sender.send_message(self._token, chat_id, text)
                        loop = asyncio.get_running_loop()
                        await loop.run_in_executor(
                            self._executor,
                            auto_remediation.check_prolonged_offline, _send_auto,
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    log.debug(f"[relay] auto_remediation poller error: {exc}")
                await asyncio.sleep(60)

        tasks = [
            asyncio.create_task(_startup_announce(),           name="startup-announce"),
            asyncio.create_task(self._run_bot_poller(),        name="bot-poller"),
            asyncio.create_task(
                run_docker_listener(self.on_event, self._sock),
                name="docker-events"
            ),
            asyncio.create_task(
                run_restart_poller(self.on_event, self._sock),
                name="restart-poller"
            ),
            asyncio.create_task(
                run_data_staleness_poller(
                    self.on_event,
                    dsn_file=self._pg_marketdata_dsn_file,
                ),
                name="staleness-poller"
            ),
            asyncio.create_task(
                run_stats_poller(self.on_event, self._sock),
                name="stats-poller"
            ),
            asyncio.create_task(
                run_daily_summary_task(self),
                name="daily-summary"
            ),
            asyncio.create_task(
                run_kill_switch_daemon(self, self._kill_switch_state),
                name="kill-switch"
            ),
            asyncio.create_task(
                run_margin_poller(self.on_event),
                name="margin-poller"
            ),
            asyncio.create_task(
                _auto_remediation_poller(),
                name="auto-remediation"
            ),
        ]

        if self._trading_ops_dsn:
            tasks.append(asyncio.create_task(
                run_pg_subscriber(self._trading_ops_dsn, self.on_event),
                name="pg-sub"
            ))
        else:
            log.warning("[relay] PG subscriber skipped (no TRADING_OPS_DSN)")

        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            log.info("[relay] Shutting down...")
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            self._executor.shutdown(wait=True, cancel_futures=False)
            log.info("[relay] Stopped")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    relay = Relay()
    try:
        asyncio.run(relay.run())
    except KeyboardInterrupt:
        log.info("[relay] KeyboardInterrupt — exiting")
