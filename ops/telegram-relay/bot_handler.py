"""
bot_handler.py — Telegram bot command and callback_query handler.

Institutional-grade UX redesign:
  - Business-level display names (not container names)
  - Progressive disclosure: /status → /details → /expert
  - /menu inline button grid
  - All strategy references resolved via StrategyNameResolver

Commands:
  Business (read-only):
    /start, /help, /menu — Registration + navigation
    /status — Strategy overview (names, mode, positions, PnL, equity)
    /details [alias] — Per-strategy drill-down
    /positions, /pnl [Nd], /count, /balance, /profitfactor — Portfolio

  Expert (read-only):
    /expert — Container-level technical view (CPU, mem, restarts)
    /health, /logs [N], /version, /locks, /show_config

  Analytics:
    /profit [N], /performance, /daily [N], /weekly [N], /monthly [N], /stats

  Action (Yes/No inline confirm):
    /kill_all, /kill [alias], /stop_entries <alias>, /pause_all,
    /resume <alias>, /resume_all,
    /force_exit [sym|all], /cancel_open_order [sym],
    /reload_config, /set <param> <value>,
    /blacklist <sym>, /blacklist_delete <sym>, /marketdir [dir],
    /mute [minutes], /mute_warn, /mute_info, /unmute

All action commands use inline button confirmation (60s expiry).
"""
# A3.T3: import-tolerance-allowlist:ops-container-fallback — local-import shim for ops-container vs dev-shell

from __future__ import annotations

import asyncio
import html as _html
import logging
import time
import uuid
from collections.abc import Callable
from decimal import Decimal, InvalidOperation

from formatter import mode_badge

log = logging.getLogger(__name__)

# Pending confirmations: {key -> (action_fn, expire_ts, message_id, chat_id)}
_pending_confirms: dict[str, tuple[Callable, float, str, str]] = {}
_CONFIRM_TTL = 60.0


class CommandEnqueueError(RuntimeError):
    """
    Raised when a safety-critical action could not be durably enqueued
    (e.g., NautilusUI DB unavailable/locked). The relay must NOT advance
    the Telegram update offset for this update, otherwise the operator
    command is lost (NTI-073 hardening).
    """


class BotHandler:
    """
    Routes incoming Telegram updates to command/callback handlers.
    Dependencies injected to avoid circular imports.
    """

    def __init__(
        self,
        chat_id_store,
        sender_module,
        token:  str,
        relay,
    ) -> None:
        self._store   = chat_id_store
        self._sender  = sender_module
        self._token   = token
        self._relay   = relay

    def get_token(self) -> str:
        return self._token

    # ── Dispatch ───────────────────────────────────────────────────────────────

    async def handle_update(self, update: dict) -> None:
        if "message" in update:
            await self._handle_message(update["message"])
        elif "callback_query" in update:
            await self._handle_callback(update["callback_query"])

    # ── Message handler ────────────────────────────────────────────────────────

    async def _handle_message(self, msg: dict) -> None:
        chat_id = str(msg.get("chat", {}).get("id", ""))
        text    = (msg.get("text") or "").strip()
        log.info(f"[bot] Incoming message: chat_id={chat_id!r} text={text!r}")

        # Audit: log every incoming command
        if text.startswith("/"):
            try:
                import commands_writer as _cw
                _cw.write_audit(
                    action=text.split()[0],
                    source="telegram",
                    actor=chat_id,
                    payload={"text": text, "args": text.split()[1:]} if len(text.split()) > 1 else None,
                    result="received",
                )
            except Exception:
                pass

        # Sprint 9 F87: check if there's a pending confirm prompt — reply with guidance
        if not text.startswith("/"):
            if _has_pending_confirm_for_chat(chat_id):
                self._send(chat_id, "Please use the [OK] / [FAIL] buttons above to confirm or cancel.")
            return

        parts = text.split()
        cmd   = parts[0].split("@")[0].lower()
        args  = parts[1:]

        # /start always succeeds
        if cmd == "/start":
            await self._cmd_start(chat_id)
            return
        # /recover is allowed pre-auth (token-gated) to restore operator binding
        if cmd == "/recover":
            await self._cmd_recover(chat_id, args)
            return

        # Verify chat_id for all other commands
        known = self._store.load()
        if not known:
            self._send(chat_id, "[WARN] Not registered. Send /start to activate alerts.")
            return
        if str(known) != str(chat_id):
            # Sprint 9 F86: log and silently ignore (don't confirm bot exists)
            log.info(f"[bot] Unauthorised access attempt from chat_id={chat_id!r}")
            return

        if await self._handle_safety_command(chat_id, cmd, args):
            return

        # ── Route commands ────────────────────────────────────────────────────
        if cmd == "/help":
            await self._cmd_help(chat_id)
        elif cmd == "/menu":
            await self._cmd_menu(chat_id)

        # ── Business-level read-only ──────────────────────────────────────────
        elif cmd == "/status":
            if args and args[0].lower() == "table":
                await self._cmd_status_table(chat_id)
            else:
                await self._cmd_status(chat_id)
        elif cmd == "/details":
            alias = args[0] if args else ""
            await self._cmd_details(chat_id, alias)
        elif cmd == "/expert":
            await self._cmd_expert(chat_id)
        elif cmd == "/positions":
            await self._cmd_positions(chat_id)
        elif cmd == "/health":
            await self._cmd_health(chat_id)
        elif cmd == "/pnl":
            n = _parse_days_arg(args[0]) if args else None
            await self._cmd_pnl(chat_id, n)
        elif cmd == "/logs":
            n = int(args[0]) if args and args[0].isdigit() else 20
            await self._cmd_logs(chat_id, min(n, 50))
        elif cmd == "/version":
            await self._cmd_version(chat_id)
        elif cmd == "/count":
            await self._cmd_count(chat_id)

        # ── Per-strategy status (legacy aliases) ──────────────────────────────
        elif cmd == "/status_s6":
            await self._cmd_details(chat_id, "s6")
        elif cmd == "/status_s7":
            await self._cmd_details(chat_id, "s7")
        elif cmd == "/locks":
            await self._cmd_locks(chat_id)

        # ── Sprint 6: Analytics ───────────────────────────────────────────────
        elif cmd == "/profit":
            n = int(args[0]) if args and args[0].isdigit() else None
            await self._cmd_profit(chat_id, n)
        elif cmd == "/performance":
            await self._cmd_performance(chat_id)
        elif cmd == "/daily":
            n = int(args[0]) if args and args[0].isdigit() else 7
            await self._cmd_daily(chat_id, n)
        elif cmd == "/weekly":
            n = int(args[0]) if args and args[0].isdigit() else 4
            await self._cmd_weekly(chat_id, n)
        elif cmd == "/monthly":
            n = int(args[0]) if args and args[0].isdigit() else 3
            await self._cmd_monthly(chat_id, n)
        elif cmd == "/stats":
            await self._cmd_stats(chat_id)
        elif cmd == "/balance":
            await self._cmd_balance(chat_id)
        elif cmd == "/profitfactor":
            await self._cmd_profitfactor(chat_id)

        # ── Audit log ───────────────────────────────────────────────────────────
        elif cmd == "/audit":
            n = int(args[0]) if args and args[0].isdigit() else 20
            source_filter = args[1] if len(args) > 1 else None
            await self._cmd_audit(chat_id, min(n, 50), source_filter)

        # ── Sprint 7: Config ──────────────────────────────────────────────────
        elif cmd == "/show_config":
            await self._cmd_show_config(chat_id, args)
        elif cmd == "/reload_config":
            await self._cmd_confirm(
                chat_id,
                title="Reload Config",
                description="Re-read all strategy YAML configs and apply changes.",
                fn=lambda: self._do_reload_config(chat_id),
                key_prefix="reload_cfg",
            )
        elif cmd == "/set":
            if len(args) < 2:
                self._send(chat_id, "Usage: /set &lt;param&gt; &lt;value&gt;\nExample: /set max_long_trades 8")
            else:
                await self._cmd_confirm(
                    chat_id,
                    title=f"Set {args[0]}",
                    description=f"Change <b>{_html.escape(args[0])}</b> to <code>{_html.escape(args[1])}</code>.",
                    fn=lambda: self._do_set_param(chat_id, args[0], args[1]),
                    key_prefix="set_param",
                )
        elif cmd == "/marketdir":
            direction = args[0].lower() if args else ""
            if direction not in ("bullish", "bearish", "neutral", "even"):
                self._send(chat_id, "Usage: /marketdir [bullish|bearish|neutral|even]")
            else:
                await self._cmd_confirm(
                    chat_id,
                    title=f"Set Market Direction: {direction}",
                    description=f"Will set global market direction to <b>{direction}</b> on all strategies.",
                    fn=lambda: self._do_set_param(chat_id, "market_direction", direction),
                    key_prefix="marketdir",
                )

        # ── Sprint 8: Universe & Pair Controls ───────────────────────────────
        elif cmd == "/whitelist":
            await self._cmd_whitelist(chat_id)
        elif cmd == "/blacklist":
            if not args:
                self._send(chat_id, "Usage: /blacklist <SYMBOL>")
            else:
                sym = args[0].upper()
                await self._cmd_confirm(
                    chat_id,
                    title=f"Blacklist {sym}",
                    description=f"Block <code>{_html.escape(sym)}</code> from new entries on all strategies.",
                    fn=lambda: self._do_blacklist(chat_id, sym, delete=False),
                    key_prefix="blacklist",
                )
        elif cmd == "/blacklist_delete":
            if not args:
                self._send(chat_id, "Usage: /blacklist_delete <SYMBOL>")
            else:
                sym = args[0].upper()
                await self._cmd_confirm(
                    chat_id,
                    title=f"Remove {sym} from blacklist",
                    description=f"Re-enable <code>{_html.escape(sym)}</code> for entries on all strategies.",
                    fn=lambda: self._do_blacklist(chat_id, sym, delete=True),
                    key_prefix="blacklist_del",
                )

        # ── Sprint 5: Position controls ───────────────────────────────────────
        elif cmd in ("/cancel_open_order", "/cancel_entry"):
            sym = args[0].upper() if args else ""
            if not sym:
                self._send(chat_id, "Usage: /cancel_open_order <SYMBOL>")
            else:
                await self._cmd_cancel_open_order(chat_id, sym)

        # ── Docker Operations ─────────────────────────────────────────────────
        elif cmd == "/diagnose":
            await self._cmd_diagnose(chat_id)
        elif cmd == "/restart":
            force = "--force" in args or "-f" in args
            filtered_args = [a for a in args if a not in ("--force", "-f")]
            target = filtered_args[0] if filtered_args else ""
            if not target:
                self._send(chat_id, "Usage: /restart &lt;name&gt; [--force]\nExample: /restart s6, /restart data-updater --force")
            elif force:
                await self._cmd_docker_action(chat_id, "restart", target)
            else:
                await self._cmd_graceful_restart(chat_id, target)
        elif cmd == "/stop":
            target = args[0] if args else ""
            if not target:
                self._send(chat_id, "Usage: /stop &lt;name&gt;\nExample: /stop s6")
            else:
                await self._cmd_docker_action(chat_id, "stop", target)
        elif cmd == "/startc":
            target = args[0] if args else ""
            if not target:
                self._send(chat_id, "Usage: /startc &lt;name&gt;\nExample: /startc s6")
            else:
                await self._cmd_docker_action(chat_id, "start", target)
        elif cmd == "/pause_all":
            await self._cmd_pause_all(chat_id)
        elif cmd == "/resume_all":
            await self._cmd_resume_all(chat_id)
        elif cmd == "/auto_off":
            await self._cmd_auto_toggle(chat_id, enabled=False)
        elif cmd == "/auto_on":
            await self._cmd_auto_toggle(chat_id, enabled=True)

        else:
            # Sprint 9 F85: unknown command handler
            self._send(
                chat_id,
                f"Unknown command: <code>{_html.escape(cmd)}</code>\n"
                f"Send /help for all available commands."
            )

    async def _handle_safety_command(self, chat_id: str, cmd: str, args: list[str]) -> bool:
        """Handle safety-critical commands before the main monolithic dispatch."""
        try:
            if cmd == "/kill_all":
                await self._cmd_kill_all(chat_id)
                return True

            if cmd == "/kill":
                target = args[0].lower() if args else ""
                if target not in ("s6", "s7"):
                    self._send(chat_id, "Usage: /kill s6 or /kill s7")
                else:
                    await self._cmd_kill_strategy(chat_id, target)
                return True

            if cmd in ("/stop_entries", "/stopentry"):
                if not args:
                    self._send(chat_id, "Usage: /stop_entries <name>\nUse /pause_all for an explicit confirmed fleet pause.")
                elif args[0].lower() in ("all", "*", "system", "systemwide"):
                    self._send(chat_id, "Usage: /stop_entries <name>\nUse /pause_all for an explicit confirmed fleet pause.")
                else:
                    await self._cmd_stop_entries(chat_id, args[0].lower())
                return True

            if cmd == "/resume":
                if not args:
                    self._send(chat_id, "Usage: /resume <name>\nUse /resume_all for an explicit confirmed fleet resume.")
                elif args[0].lower() in ("all", "*", "system", "systemwide"):
                    self._send(chat_id, "Usage: /resume <name>\nUse /resume_all for an explicit confirmed fleet resume.")
                else:
                    await self._cmd_resume(chat_id, args[0].lower())
                return True

            if cmd == "/resume_all":
                await self._cmd_resume_all(chat_id)
                return True

            if cmd in ("/mute", "/mute_warn", "/mute_info"):
                level = "all" if cmd == "/mute" else cmd.lstrip("/").replace("mute_", "")
                duration = int(args[0]) if args and args[0].isdigit() else 60
                await self._cmd_mute(chat_id, level, duration)
                return True

            if cmd == "/unmute":
                await self._cmd_unmute(chat_id)
                return True

            if cmd in ("/force_exit", "/forceexit"):
                sym = args[0].upper() if args else "ALL"
                await self._cmd_force_exit(chat_id, sym)
                return True
        except Exception as exc:
            log.exception(f"[bot] safety command failed: cmd={cmd!r} chat_id={chat_id!r}")
            self._send(
                chat_id,
                f"[FAIL] Safety command failed: {_html.escape(cmd)} — {_html.escape(str(exc))}",
            )
            return True

        return False

    # ── Callback handler (inline button taps) ─────────────────────────────────

    async def _handle_callback(self, cq: dict) -> None:
        cq_id      = cq.get("id", "")
        chat_id    = str(cq.get("message", {}).get("chat", {}).get("id", ""))
        message_id = str(cq.get("message", {}).get("message_id", ""))
        data       = cq.get("data", "")

        known = self._store.load()
        if not known or str(known) != str(chat_id):
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id, "Not authorised.")
            return

        if ":" not in data:
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id)
            return

        # Menu button callbacks: "menu:<command>"
        if data.startswith("menu:"):
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id)
            menu_cmd = data[5:]
            if menu_cmd == "status":
                await self._cmd_status(chat_id)
            elif menu_cmd == "positions":
                await self._cmd_positions(chat_id)
            elif menu_cmd == "pnl":
                await self._cmd_pnl(chat_id, None)
            elif menu_cmd == "health":
                await self._cmd_health(chat_id)
            elif menu_cmd == "expert":
                await self._cmd_expert(chat_id)
            elif menu_cmd == "help":
                await self._cmd_help(chat_id)
            elif menu_cmd.startswith("details:"):
                await self._cmd_details(chat_id, menu_cmd[8:])
            return

        action, key = data.split(":", 1)
        pending     = _pending_confirms.pop(key, None)

        if pending is None:
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id, "Expired or already handled.")
            self._fire_sender(self._sender.edit_message_reply_markup, self._token, chat_id, message_id)
            return

        action_fn, expire_ts, stored_msg_id, _ = pending

        # Sprint 9 F82: always remove buttons after tap (even if expired)
        self._fire_sender(self._sender.edit_message_reply_markup, self._token, chat_id, stored_msg_id)

        if time.time() > expire_ts:
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id, "Confirmation expired.")
            return

        if action == "confirm":
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id, "[OK] Executing...")
            try:
                await action_fn()
                # Audit: confirmation executed successfully
                try:
                    import commands_writer as _cw
                    _cw.write_audit(
                        action=f"confirm:{key}",
                        source="telegram",
                        actor=chat_id,
                        result="success",
                        detail="confirmed and executed",
                    )
                except Exception:
                    pass
            except Exception as exc:
                self._send(chat_id, f"[FAIL] Action failed: {_html.escape(str(exc))}")
                # Audit: confirmation failed
                try:
                    import commands_writer as _cw
                    _cw.write_audit(
                        action=f"confirm:{key}",
                        source="telegram",
                        actor=chat_id,
                        result="failed",
                        detail=str(exc),
                    )
                except Exception:
                    pass
                # Fail-closed for safety actions: do not ack the Telegram offset
                # when the underlying command could not be durably enqueued.
                if isinstance(exc, CommandEnqueueError):
                    raise
        else:
            self._fire_sender(self._sender.answer_callback_query, self._token, cq_id, "[FAIL] Cancelled.")
            self._send(chat_id, "Action cancelled. No changes made.")
            # Audit: confirmation cancelled
            try:
                import commands_writer as _cw
                _cw.write_audit(
                    action=f"cancel:{key}",
                    source="telegram",
                    actor=chat_id,
                    result="denied",
                    detail="user cancelled",
                )
            except Exception:
                pass

    def register_confirm(self, key: str, action_fn: Callable, message_id: str, chat_id: str) -> None:
        _pending_confirms[key] = (action_fn, time.time() + _CONFIRM_TTL, message_id, chat_id)
        try:
            asyncio.get_running_loop().call_later(
                _CONFIRM_TTL + 5,
                _pending_confirms.pop, key, None,
            )
        except RuntimeError:
            # No running event loop (e.g. called from a sync context in tests).
            # Fall back to a daemon timer so the entry is still cleaned up.
            import threading
            t = threading.Timer(_CONFIRM_TTL + 5, _pending_confirms.pop, args=(key, None))
            t.daemon = True
            t.start()

    # ── Generic confirm prompt ─────────────────────────────────────────────────

    async def _cmd_confirm(
        self,
        chat_id:     str,
        title:       str,
        description: str,
        fn:          Callable,
        key_prefix:  str = "action",
    ) -> None:
        """Send a Yes/No inline confirm prompt then register the pending action."""
        key = f"{key_prefix}_{uuid.uuid4().hex[:8]}"
        text = (
            f"[WARN] <b>CONFIRM: {_html.escape(title)}</b>\n\n"
            f"{description}\n\n"
            f"Expires in 60 seconds"
        )
        buttons = [[
            {"text": "[OK] Yes, proceed",  "callback_data": f"confirm:{key}"},
            {"text": "[FAIL] No, cancel",    "callback_data": f"cancel:{key}"},
        ]]
        loop = asyncio.get_running_loop()
        message_id = await loop.run_in_executor(
            self._relay._executor,
            self._sender.send_message_with_inline_buttons,
            self._token, chat_id, text, buttons,
        )
        if message_id:
            self.register_confirm(key, fn, message_id, chat_id)

    # ── /start ─────────────────────────────────────────────────────────────────

    async def _cmd_start(self, chat_id: str) -> None:
        existing = self._store.load()
        if existing and str(existing) == str(chat_id):
            self._send(chat_id,
                "[OK] <b>Already connected.</b>\n"
                "Send /menu for quick access or /status for overview.")
            return
        if existing and str(existing) != str(chat_id):
            self._send(
                chat_id,
                "[FAIL] This bot is already bound to an operator chat.\n"
                "Recovery required: use /recover <token> (see runbook).",
            )
            return
        ok = self._store.save(chat_id)
        if ok:
            self._send(chat_id,
                "[OK] <b>Connected to NautilusTrader.</b>\n\n"
                "You'll receive alerts for:\n"
                "  [ON] Strategy online/offline\n"
                "  Trade entries & exits\n"
                "  [ALERT] Circuit breakers & kill switches\n"
                "  [WARN] Errors & warnings\n\n"
                "Send /menu for quick access or /help for all commands.")
            log.info(f"[bot] chat_id={chat_id!r} registered via /start")
        else:
            self._send(chat_id,
                "[FAIL] Failed to save registration. Alerts will not send until this succeeds.")

    async def _cmd_recover(self, chat_id: str, args: list[str]) -> None:
        """
        Token-gated recovery for the single-operator binding.

        Token source:
          - Docker secret: /run/secrets/telegram_recovery_token (preferred)
          - Env var: TELEGRAM_RECOVERY_TOKEN (dev fallback)
        """
        token = (args[0].strip() if args else "")
        if not token:
            self._send(chat_id, "Usage: /recover <token>")
            return

        expected = ""
        try:
            import os
            from pathlib import Path

            token_file = os.environ.get("TELEGRAM_RECOVERY_TOKEN_FILE", "/run/secrets/telegram_recovery_token")
            try:
                expected = Path(token_file).read_text().strip()
            except Exception:
                expected = ""
            if not expected:
                expected = os.environ.get("TELEGRAM_RECOVERY_TOKEN", "").strip()
        except Exception:
            expected = ""

        if not expected:
            self._send(
                chat_id,
                "[FAIL] Recovery is not configured. Set TELEGRAM_RECOVERY_TOKEN (dev) "
                "or mount /run/secrets/telegram_recovery_token (prod).",
            )
            return

        if token != expected:
            self._send(chat_id, "[FAIL] Invalid recovery token.")
            return

        ok = self._store.save(chat_id)
        if ok:
            # Best-effort audit (never raise)
            try:
                import commands_writer as _cw

                _cw.write_audit(
                    action="/recover",
                    source="telegram",
                    actor=chat_id,
                    payload={"result": "rebinding_operator"},
                    result="success",
                )
            except Exception:
                pass

            self._send(chat_id, "[OK] Recovery successful. Operator binding updated.")
            log.warning(f"[bot] chat_id={chat_id!r} re-bound via /recover")
        else:
            self._send(chat_id, "[FAIL] Recovery failed (could not persist binding).")

    # ── /help ──────────────────────────────────────────────────────────────────

    async def _cmd_help(self, chat_id: str) -> None:
        msg = (
            "<b>NautilusTrader Commands</b>\n\n"
            "<b>Overview</b>\n"
            "/menu — Interactive button menu\n"
            "/status — Strategy overview (positions, PnL, equity)\n"
            "/details &lt;name&gt; — Drill down into one strategy\n"
            "/positions — All open positions\n"
            "/pnl — Today's PnL · /pnl 7d — Last 7 days\n"
            "/count — Position count · /balance — Equity\n"
            "/profitfactor — Profit factor per strategy\n\n"
            "<b>Analytics</b>\n"
            "/profit [N] — Closed trade summary\n"
            "/performance — Per-symbol PnL breakdown\n"
            "/daily [N] · /weekly [N] · /monthly [N]\n"
            "/stats — Exit reason breakdown\n\n"
            "<b>Expert</b>\n"
            "/expert — Container health, CPU, memory, uptime\n"
            "/health — Data freshness (OHLCV, funding)\n"
            "/logs [N] — Last N log lines\n"
            "/version — Image digests · /locks — Pair locks\n"
            "/show_config [id] — Current config\n\n"
            "<b>[WARN] Actions</b> (Yes/No confirm)\n"
            "/stop_entries &lt;name&gt; — Pause new entries for one strategy\n"
            "/pause_all — Pause entries on all strategies (confirmed)\n"
            "/resume &lt;name&gt; — Resume entries for one strategy\n"
            "/resume_all — Resume entries on all strategies (confirmed)\n"
            "/kill_all — Close all + pause all (confirmed)\n"
            "/kill &lt;name&gt; — Halt one strategy\n"
            "/force_exit [sym|all] — Close position(s)\n"
            "/cancel_open_order &lt;sym&gt; — Cancel pending\n"
            "/reload_config — Re-apply YAML configs\n"
            "/set &lt;param&gt; &lt;value&gt; — Change one param\n"
            "/blacklist &lt;sym&gt; · /blacklist_delete &lt;sym&gt;\n"
            "/whitelist — Active universe\n"
            "/marketdir [bullish|bearish|neutral]\n\n"
            "<b>Docker Operations</b> (Yes/No confirm)\n"
            "/diagnose — System health diagnostic\n"
            "/restart &lt;name&gt; — Graceful restart (--force for immediate)\n"
            "/stop &lt;name&gt; — Stop a container\n"
            "/startc &lt;name&gt; — Start a stopped container\n"
            "/auto_off · /auto_on — Toggle auto-remediation\n\n"
            "<b>Alerts</b>\n"
            "/mute [minutes] · /mute_warn · /mute_info\n"
            "/unmute — Restore all alerts\n\n"
            "<i>Tip: Use /details with a short name like \"s6\", \"trend\", \"carry\"</i>"
        )
        self._send(chat_id, msg)

    # ── /menu — Inline button grid ─────────────────────────────────────────────

    async def _cmd_menu(self, chat_id: str) -> None:
        """Interactive button menu — one row per strategy + system buttons."""
        import queries as _q
        loop = asyncio.get_running_loop()
        strategies = await loop.run_in_executor(None, _q.get_all_strategies)

        buttons = []
        # One button per strategy → /details drill-down
        for s in strategies:
            name = s["display_name"]
            badge = mode_badge(s["mode"])
            buttons.append([{
                "text": f"{badge} {name}",
                "callback_data": f"menu:details:{s['id']}",
            }])

        # System buttons row
        buttons.append([
            {"text": "Status",    "callback_data": "menu:status"},
            {"text": "Positions", "callback_data": "menu:positions"},
            {"text": "PnL",       "callback_data": "menu:pnl"},
        ])
        buttons.append([
            {"text": "Health",   "callback_data": "menu:health"},
            {"text": "Expert",   "callback_data": "menu:expert"},
            {"text": "Help",     "callback_data": "menu:help"},
        ])

        text = "<b>NautilusTrader</b>\nTap a strategy for details, or use the buttons below."
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            self._relay._executor,
            self._sender.send_message_with_inline_buttons,
            self._token, chat_id, text, buttons,
        )

    # ── /status — Business-level overview ────────────────────────────────────

    async def _cmd_status(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        strategies = await loop.run_in_executor(None, _q.get_all_strategies)
        states     = await loop.run_in_executor(None, _get_strategy_states)
        open_pos   = await loop.run_in_executor(None, _get_open_positions)
        pnl_stmt   = await loop.run_in_executor(None, lambda: _q.get_pnl_statement(1))
        equity_map = await loop.run_in_executor(None, _q.get_nui_equity)
        account = await loop.run_in_executor(None, _q.get_accounting_account_summary)
        # NT-AUDIT-P1-002 — degraded-mode marker; best-effort, never blocks /status.
        try:
            health = await loop.run_in_executor(None, _q.get_subsystem_health)
        except Exception:
            health = None

        if not strategies and not states:
            self._send(chat_id, "[WARN] No strategies registered.")
            return

        # Build lookup by strategy_id
        state_map = {s["id"]: s for s in states}

        account_status = str(account.get("status") or "missing").upper()
        source = _html.escape(str(account.get("source") or "unknown"))
        epoch = account.get("epoch") or {}
        epoch_id = _html.escape(str(epoch.get("id") or "none"))
        source_time = _html.escape(str(account.get("source_event_time") or "unknown"))
        fetched_at = _html.escape(str(account.get("fetched_at") or "unknown"))
        lines = ["<b>Strategy Overview</b>\n"]
        if account.get("display_authoritative"):
            lines.append(
                f"<b>Binance account [{account_status}]</b> · "
                f"Wallet {_fmt_usdt(account.get('wallet_balance'))} · "
                f"Available {_fmt_usdt(account.get('available_balance'))} · "
                f"Realized {_fmt_usdt(account.get('realized_pnl'))} · "
                f"uPnL {_fmt_usdt(account.get('unrealized_pnl'))}\n"
                f"<i>source {source} · epoch {epoch_id} · event {source_time} · "
                f"fetched {fetched_at}</i>\n"
            )
        else:
            lines.append(
                f"<b>Binance account [{account_status}]</b> · no authoritative "
                f"headline ({_html.escape(str(account.get('accounting_mode') or 'off'))} mode)\n"
                f"<i>source {source} · epoch {epoch_id} · event {source_time} · "
                f"fetched {fetched_at}</i>\n"
            )
        if health and not health.get("ok", True):
            bad = [
                f"{name.upper()} ({sub.get('reason') or 'degraded'})"
                for name, sub in (health.get("subsystems") or {}).items()
                if sub.get("configured", True) and not sub.get("ok")
            ]
            if bad:
                lines.append(f"<b>[DEGRADED]</b> {_html.escape(' · '.join(bad))}\n")
        total_pos = 0
        total_equity = 0.0

        for s in strategies:
            sid  = s["id"]
            name = _html.escape(s["display_name"])
            mode = s["mode"]

            state = state_map.get(sid, {})
            status = state.get("status", "unknown")
            hb_age = state.get("hb_age_s", 9999)

            # Status icon
            if status == "online" and hb_age < 700:
                icon = "[ON]"
            elif status == "online":
                icon = "[STALE]"
            else:
                icon = "[OFF]"

            m_badge = mode_badge(mode)
            n_pos = sum(1 for p in open_pos if p["strategy_id"] == sid)
            pnl_row = _pnl_statement_row(pnl_stmt, sid)
            pnl_unavailable = _pnl_statement_is_unavailable(pnl_row)
            realized = float(pnl_row.get("realized_pnl_usdt") or 0.0)
            upnl = float(pnl_row.get("open_upnl_usdt") or 0.0)
            net = float(pnl_row.get("known_net_pnl_usdt") or (realized + upnl))
            unknown_open = int(pnl_row.get("open_unpriced_count") or 0)
            unknown_closed = int(pnl_row.get("closed_unknown_count") or 0)
            eq    = equity_map.get(sid, 0.0)
            paused = _is_paused(sid)
            paused_badge = "  <b>[PAUSED]</b>" if paused else ""

            total_pos += n_pos
            total_equity += eq

            eq_str = f"${eq:,.0f}" if eq > 0 else "—"
            gap = ""
            if unknown_open or unknown_closed:
                gap = f"  · Unknown: {unknown_open} open/{unknown_closed} closed"

            pnl_text = (
                "PnL: unavailable — multiple accounting pools"
                if pnl_unavailable else
                f"Realized: {_fmt_usdt(realized)}  · uPnL: {_fmt_usdt(upnl)}  "
                f"· Known net: {_fmt_usdt(net)}"
            )

            lines.append(
                f"{icon} <b>{name}</b>  {m_badge}{paused_badge}\n"
                f"  Positions: {n_pos}  · {pnl_text}  · Equity: {eq_str}{gap}"
            )

        # Portfolio totals
        total_realized = sum(float(r.get("realized_pnl_usdt") or 0.0) for r in pnl_stmt.values())
        total_upnl = sum(float(r.get("open_upnl_usdt") or 0.0) for r in pnl_stmt.values())
        total_net = sum(float(r.get("known_net_pnl_usdt") or 0.0) for r in pnl_stmt.values())
        total_unknown_open = sum(int(r.get("open_unpriced_count") or 0) for r in pnl_stmt.values())
        total_unknown_closed = sum(int(r.get("closed_unknown_count") or 0) for r in pnl_stmt.values())
        gap = ""
        if total_unknown_open or total_unknown_closed:
            gap = f" · Unknown: {total_unknown_open} open/{total_unknown_closed} closed"
        lines.append(
            f"\n<b>Legacy strategy diagnostics</b>: {total_pos} positions ·  "
            f"Realized: {_fmt_usdt(total_realized)}  · uPnL: {_fmt_usdt(total_upnl)}  "
            f"· Known net: {_fmt_usdt(total_net)}  · Equity: ${total_equity:,.0f}{gap}"
        )
        lines.append("<i>legacy journal estimate — not account authority</i>")
        lines.append("\n<i>Use /details &lt;name&gt; for drill-down · /expert for containers</i>")

        self._send(chat_id, "\n".join(lines))

    async def _cmd_status_table(self, chat_id: str) -> None:
        """Compact tabular /status table — business names."""
        import queries as _q
        loop = asyncio.get_running_loop()
        strategies = await loop.run_in_executor(None, _q.get_all_strategies)
        open_pos   = await loop.run_in_executor(None, _get_open_positions)
        pnl_stmt   = await loop.run_in_executor(None, lambda: _q.get_pnl_statement(1))
        equity_map = await loop.run_in_executor(None, _q.get_nui_equity)

        if not strategies:
            self._send(chat_id, "[WARN] No strategies registered.")
            return

        lines = ["<b>Status Table</b>\n<pre>"]
        lines.append(f"{'Strategy':<24}{'Mode':<6}{'Pos':<5}{'Real$':>10}{'uPnL$':>10}{'Net$':>10}{'Equity':>10}")
        lines.append("─" * 75)
        for s in strategies:
            sid  = s["id"]
            name = s["display_name"][:23]
            mode = s["mode"][:5]
            n    = sum(1 for p in open_pos if p["strategy_id"] == sid)
            pnl_row = _pnl_statement_row(pnl_stmt, sid)
            pnl_unavailable = _pnl_statement_is_unavailable(pnl_row)
            pnl = float(pnl_row.get("realized_pnl_usdt") or 0.0)
            upnl = float(pnl_row.get("open_upnl_usdt") or 0.0)
            net = float(pnl_row.get("known_net_pnl_usdt") or (pnl + upnl))
            eq   = equity_map.get(sid, 0.0)
            if pnl_unavailable:
                lines.append(
                    f"{name:<24}{mode:<6}{n:<5}{'N/A':>10}{'N/A':>10}{'N/A':>10}{eq:>9,.0f}$"
                )
            else:
                lines.append(
                    f"{name:<24}{mode:<6}{n:<5}{pnl:>+10.2f}{upnl:>+10.2f}{net:>+10.2f}{eq:>9,.0f}$"
                )
        lines.append("</pre>")
        self._send(chat_id, "\n".join(lines))

    # ── /details — Per-strategy drill-down ───────────────────────────────────

    async def _cmd_details(self, chat_id: str, alias: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()

        if not alias:
            # No alias given — list available strategies
            strategies = await loop.run_in_executor(None, _q.get_all_strategies)
            if not strategies:
                self._send(chat_id, "[WARN] No strategies registered.")
                return
            names = "\n".join(
                f"  · <code>{s['id']}</code> — {_html.escape(s['display_name'])}"
                for s in strategies
            )
            self._send(chat_id,
                f"Usage: /details &lt;name&gt;\n\n"
                f"Available strategies:\n{names}\n\n"
                f"<i>Tip: short aliases work too — \"s6\", \"trend\", \"carry\"</i>")
            return

        # Resolve alias → strategy_id
        sid = await loop.run_in_executor(None, _q.find_strategy_by_alias, alias)
        if not sid:
            self._send(chat_id,
                f"[WARN] No strategy matching <code>{_html.escape(alias)}</code>.\n"
                f"Try /details to see available strategies.")
            return

        summary = await loop.run_in_executor(None, _q.get_strategy_summary, sid)
        if not summary:
            self._send(chat_id, f"[WARN] No data for <code>{_html.escape(sid)}</code>.")
            return

        name    = _html.escape(summary["display_name"])
        mode    = summary["mode"]
        status  = summary["status"]
        hb_age  = summary["hb_age_s"]
        eq      = summary["equity"]
        n_pos   = summary["n_positions"]
        pnl_stmt = await loop.run_in_executor(None, lambda: _q.get_pnl_statement(1))
        pnl_row = _pnl_statement_row(pnl_stmt, sid)
        pnl_unavailable = _pnl_statement_is_unavailable(pnl_row)
        realized = float(pnl_row.get("realized_pnl_usdt") or 0.0)
        upnl = float(pnl_row.get("open_upnl_usdt") or 0.0)
        net = float(pnl_row.get("known_net_pnl_usdt") or (realized + upnl))
        unknown_open = int(pnl_row.get("open_unpriced_count") or 0)
        unknown_closed = int(pnl_row.get("closed_unknown_count") or 0)
        regime  = _html.escape(str(summary["regime"]))

        # Status line
        if status == "online" and hb_age < 700:
            status_str = "[ON] Online"
        elif status == "online":
            status_str = "[STALE] Online (heartbeat stale)"
        else:
            status_str = "[OFF] Offline"

        m_badge = mode_badge(mode)
        paused = _is_paused(sid)
        paused_str = "\n<b>Entries paused</b>" if paused else ""

        pnl_text = (
            "PnL: <b>unavailable — multiple accounting pools</b>"
            if pnl_unavailable else
            f"Realized today: <b>{_fmt_usdt(realized)}</b> "
            f"· uPnL: <b>{_fmt_usdt(upnl)}</b> · Known net: <b>{_fmt_usdt(net)}</b>"
        )
        lines = [
            f"<b>{name}</b>  {m_badge}\n",
            f"Status: {status_str}  · Regime: State {regime}",
            f"Equity: <b>${eq:,.2f}</b> · {pnl_text}",
            f"Positions: {n_pos}{paused_str}",
        ]
        if unknown_open or unknown_closed:
            lines.append(f"Unknown PnL: {unknown_open} open positions · {unknown_closed} closed rows")

        # Open positions
        if summary["positions"]:
            lines.append("")
            for p in summary["positions"]:
                dir_icon = "LONG " if p["direction"] == "long" else "SHORT"
                stop_str = f"  SL:{p['current_stop']:.4g}" if p.get("current_stop") else ""
                upnl_str = f"  uPnL:{_fmt_usdt(p.get('unrealized_pnl') or 0.0)}"
                lines.append(
                    f"  {dir_icon} <code>{_html.escape(p['symbol'])}</code>  "
                    f"@ {p['entry_price']:.4g}  {p['bars_held']}bars"
                    f"{upnl_str}{stop_str}"
                )

        # Recent closed trades
        if summary.get("recent_trades"):
            lines.append("\n<b>Recent trades:</b>")
            for t in summary["recent_trades"]:
                icon = "[OK]" if t["pnl_pct"] >= 0 else "[FAIL]"
                lines.append(
                    f"  {icon} <code>{_html.escape(t['symbol'])}</code>  "
                    f"{t['pnl_pct']:+.2%}  {t.get('exit_reason', '')}"
                )

        self._send(chat_id, "\n".join(lines))

    # ── /expert — Container-level technical view ─────────────────────────────

    async def _cmd_expert(self, chat_id: str) -> None:
        """Technical container view (CPU, mem, restarts, uptime)."""
        import queries as _q
        loop = asyncio.get_running_loop()
        containers = await loop.run_in_executor(None, _get_containers)
        open_pos   = await loop.run_in_executor(None, _get_open_positions)
        pnl_stmt   = await loop.run_in_executor(None, lambda: _q.get_pnl_statement(1))

        if not containers:
            self._send(chat_id, "[WARN] No monitored containers found.")
            return

        lines = ["<b>Container Status (Expert)</b>\n"]
        for c in containers:
            cname  = _html.escape(c["name"])
            sid    = c["strategy_id"]
            status = c["status"]
            health = c["health"]

            # Resolve display name
            display = _html.escape(_q.resolve_name(sid)) if sid else cname

            icon = ("[OK]" if status == "running" and health in ("healthy", "unknown", "none")
                    else ("[WARN]" if status == "running" else "[OFF]"))
            uptime = _fmt_uptime(c["uptime_h"])
            n_pos  = sum(1 for p in open_pos if p["strategy_id"] == sid)
            pnl_row = _pnl_statement_row(pnl_stmt, sid)
            pnl_unavailable = _pnl_statement_is_unavailable(pnl_row)
            pnl = float(pnl_row.get("realized_pnl_usdt") or 0.0)
            upnl = float(pnl_row.get("open_upnl_usdt") or 0.0)
            net = float(pnl_row.get("known_net_pnl_usdt") or (pnl + upnl))

            pnl_text = (
                "PnL unavailable — multiple accounting pools"
                if pnl_unavailable else
                f"Realized: {_fmt_usdt(pnl)}  uPnL: {_fmt_usdt(upnl)}  "
                f"Net: {_fmt_usdt(net)}"
            )
            lines.append(
                f"{icon} <b>{display}</b> <code>{cname}</code>\n"
                f"  Status: {status}  Health: {health}  Up: {uptime}\n"
                f"  Pos: {n_pos}  {pnl_text}  "
                f"CPU: {c['cpu_pct']:.1f}% Mem: {c['mem_mb']:.0f}/{c['mem_limit_mb']:.0f}MB  "
                f"Restarts: {c['restart_count']}"
            )

        self._send(chat_id, "\n".join(lines))

    async def _cmd_positions(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)

        if not positions:
            self._send(chat_id, "No open positions.")
            return

        # Group by strategy
        by_strat: dict[str, list] = {}
        for p in positions:
            by_strat.setdefault(p["strategy_id"], []).append(p)

        lines = [f"<b>Open Positions ({len(positions)} total)</b>\n"]
        for sid, pos_list in sorted(by_strat.items()):
            display = _html.escape(_q.resolve_name(sid))
            lines.append(f"<b>{display}</b> ({len(pos_list)})")
            for p in pos_list:
                dir_icon = "LONG " if p["direction"] == "long" else "SHORT"
                stop_str = (
                    f"  SL:{p['current_stop']:.4g}"
                    if p.get("current_stop") else ""
                )
                lines.append(
                    f"  {dir_icon} <code>{_html.escape(p['symbol'])}</code>  "
                    f"@ {p['entry_price']:.4g}  "
                    f"{p['bars_held']}bars ({p['held_h']:.0f}h)  "
                    f"uPnL:{_fmt_usdt(p.get('unrealized_pnl') or 0.0)}{stop_str}"
                )
        self._send(chat_id, "\n".join(lines))

    async def _cmd_health(self, chat_id: str) -> None:
        loop = asyncio.get_running_loop()
        fresh = await loop.run_in_executor(None, _get_freshness)

        c_age = fresh.get("candles_age_h", 999)
        f_age = fresh.get("funding_age_h", 999)
        db_mb = fresh.get("db_size_mb", 0)
        c_icon = "[OK]" if c_age < 26   else "[WARN]"
        f_icon = "[OK]" if f_age < 25   else "[WARN]"

        self._send(chat_id,
            f"<b>Data Health</b>\n\n"
            f"{c_icon} OHLCV candles: <b>{c_age:.1f}h ago</b> (threshold: 26h)\n"
            f"{f_icon} Funding rates: <b>{f_age:.1f}h ago</b> (threshold: 25h)\n"
            f"DB size: {db_mb:.1f} MB"
        )

    async def _cmd_pnl(self, chat_id: str, n_days: int | None) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        days = max(1, int(n_days or 1))
        statement = await loop.run_in_executor(None, lambda: _q.get_pnl_statement(days))
        drawdown_evidence = await loop.run_in_executor(None, _q.get_operator_drawdown_evidence)
        self._send(
            chat_id,
            _build_pnl_statement_message(
                statement,
                n_days=days,
                resolve_name=_q.resolve_name,
                drawdown_evidence=drawdown_evidence,
            ),
        )

    async def _cmd_logs(self, chat_id: str, n: int) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        containers = await loop.run_in_executor(None, _get_containers)
        if not containers:
            self._send(chat_id, "[WARN] No monitored containers.")
            return
        # Send one message per container to stay under Telegram's 4096-char limit
        for c in containers[:4]:  # cap to 4 containers to avoid flooding
            sid = c.get("strategy_id", "")
            display = _html.escape(_q.resolve_name(sid)) if sid else _html.escape(c["name"])
            log_text = await loop.run_in_executor(
                None, _q.get_container_logs, c["id"], n
            )
            if log_text:
                short = _html.escape(log_text[-3500:])  # cap per Telegram limit
                self._send(chat_id, f"<b>{display}</b> — last {n} lines\n<pre>{short}</pre>")

    async def _cmd_audit(self, chat_id: str, n: int, source_filter: str | None = None) -> None:
        """Show recent audit log entries from V3 nui_audit_log."""
        try:
            import psycopg2
            import psycopg2.extras
            # AUD-025 canonical resolver. Returns None on miss → graceful user
            # error message preserves prior behavior.
            from dsn import resolve_dsn_or_none
            dsn = resolve_dsn_or_none("trading_ops")
            if not dsn:
                self._send(chat_id, "Audit query failed: POSTGRES_DSN not configured")
                return
            sql = ("SELECT ts, source, actor, strategy_id, action, result, detail "
                   "FROM nui_audit_log WHERE TRUE")
            params: list[object] = []
            if source_filter:
                sql += " AND source = %s"
                params.append(source_filter)
            sql += " ORDER BY ts DESC LIMIT %s"
            params.append(n)
            conn = psycopg2.connect(dsn, connect_timeout=3, options="-c statement_timeout=5000")
            try:
                with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                    cur.execute(sql, params)
                    rows = cur.fetchall()
            finally:
                conn.close()
        except Exception as exc:
            self._send(chat_id, f"Audit query failed: {_html.escape(str(exc))}")
            return

        if not rows:
            self._send(chat_id, "No audit log entries found.")
            return

        from datetime import datetime
        lines = [f"<b>Audit Log</b> (last {len(rows)} entries)\n"]
        for r in rows:
            ts_str = datetime.utcfromtimestamp(r["ts"]).strftime("%m-%d %H:%M") if r["ts"] else "?"
            src = r["source"] or "?"
            act = _html.escape(r["action"] or "?")
            res = r["result"] or "?"
            sid = r["strategy_id"] or ""
            detail = _html.escape((r["detail"] or "")[:80])
            line = f"<code>{ts_str}</code> [{src}] {act}"
            if sid:
                line += f" <i>{_html.escape(sid)}</i>"
            line += f" → {res}"
            if detail:
                line += f"\n   {detail}"
            lines.append(line)

        # Cap total message to 4000 chars (Telegram limit)
        msg = "\n".join(lines)
        if len(msg) > 4000:
            msg = msg[:3990] + "\n..."
        self._send(chat_id, msg)

    async def _cmd_version(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        containers = await loop.run_in_executor(None, _get_containers)
        if not containers:
            self._send(chat_id, "[WARN] No monitored containers.")
            return
        lines = ["<b>Versions</b>\n"]
        for c in containers:
            sid = c.get("strategy_id", "")
            display = _html.escape(_q.resolve_name(sid)) if sid else _html.escape(c["name"])
            img   = await loop.run_in_executor(None, _q.get_container_image, c["id"])
            image   = _html.escape(img.get("image", "?"))
            digest  = _html.escape(img.get("digest", "?"))
            version = _html.escape(img.get("version", "?"))
            lines.append(
                f"  <b>{display}</b>\n"
                f"    Image: {image}  [{digest}]\n"
                f"    Version: {version}"
            )
        self._send(chat_id, "\n".join(lines))

    async def _cmd_count(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)
        by_strat: dict[str, int] = {}
        for p in positions:
            by_strat[p["strategy_id"]] = by_strat.get(p["strategy_id"], 0) + 1
        lines = ["<b>Position Count</b>\n"]
        for sid, cnt in sorted(by_strat.items()):
            display = _html.escape(_q.resolve_name(sid))
            lines.append(f"  {display}:  {cnt} open")
        if not by_strat:
            lines.append("  No open positions.")
        lines.append(f"\n Total: {sum(by_strat.values())}")
        self._send(chat_id, "\n".join(lines))

    # ── Locks ────────────────────────────────────────────────────────────────

    async def _cmd_locks(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        locks = await loop.run_in_executor(None, _q.get_pair_locks)
        if not locks:
            self._send(chat_id, "[UNLOCKED] No active pair locks.")
            return
        lines = [f"[LOCKED] <b>Active Pair Locks ({len(locks)})</b>\n"]
        for lk in locks:
            display = _html.escape(_q.resolve_name(lk['strategy_id']))
            lines.append(
                f"  <code>{_html.escape(lk['pair'])}</code>  "
                f"[{display}]\n"
                f"  Reason: {_html.escape(lk['reason'] or '')}  "
                f"Until: {_html.escape(lk['locked_until'] or 'indefinite')}"
            )
        self._send(chat_id, "\n".join(lines))

    # ── Sprint 6: Analytics commands ──────────────────────────────────────────

    async def _cmd_profit(self, chat_id: str, n: int | None) -> None:
        loop  = asyncio.get_running_loop()
        import queries as _q
        limit = n or 9999
        trades = await loop.run_in_executor(None, lambda: _q.get_closed_trades(limit))
        if not trades:
            self._send(chat_id, "No closed trades found.")
            return
        wins  = sum(1 for t in trades if t["pnl_pct"] > 0)
        total = len(trades)
        wr    = wins / total if total else 0
        avg   = sum(t["pnl_pct"] for t in trades) / total if total else 0
        best  = max(t["pnl_pct"] for t in trades)
        worst = min(t["pnl_pct"] for t in trades)
        suffix = f" (last {n})" if n else ""
        # Fractional pnl_pct — format as percent for user-facing display.
        # See ``pg_live_trades.get_pnl_today_all`` docstring for the unit
        # contract; the 2026-06-04 incident is what re-aligned it.
        self._send(chat_id,
            f"<b>Profit Summary{suffix}</b>\n\n"
            f"Trades: {total}   Win rate: {wr:.1%}\n"
            f"Avg PnL: {avg:+.2%}   Best: {best:+.2%}   Worst: {worst:+.2%}"
        )

    async def _cmd_performance(self, chat_id: str) -> None:
        loop = asyncio.get_running_loop()
        import queries as _q
        stats = await loop.run_in_executor(None, _q.get_performance_by_symbol)
        if not stats:
            self._send(chat_id, "No closed trades to analyze.")
            return
        lines = ["<b>Performance by Symbol (top 20)</b>\n"]
        for row in stats[:20]:
            # total_pnl / avg_pnl carry fractional returns per
            # pg_live_trades.get_performance_by_symbol_all; format as
            # percent to match operator's reading habit.
            lines.append(
                f"  <code>{_html.escape(row['symbol'])}</code>  "
                f"n={row['trades']}  wr={row['win_rate']:.0%}  "
                f"total={row['total_pnl']:+.2%}  avg={row['avg_pnl']:+.2%}"
            )
        self._send(chat_id, "\n".join(lines))

    async def _cmd_daily(self, chat_id: str, n: int) -> None:
        loop = asyncio.get_running_loop()
        pnl_map = await loop.run_in_executor(None, lambda: _get_pnl_ndays(n))
        # Build combined day totals
        all_dates: set[str] = set()
        for dm in pnl_map.values():
            all_dates.update(dm.keys())
        lines = [f"<b>Daily PnL — Last {n} days</b>\n"]
        for date in sorted(all_dates, reverse=True)[:n]:
            day_total = sum(dm.get(date, 0.0) for dm in pnl_map.values())
            bar = _ascii_bar(day_total)
            lines.append(f"  {date}  {bar} {day_total:+.4f}")
        self._send(chat_id, "\n".join(lines))

    async def _cmd_weekly(self, chat_id: str, n: int) -> None:
        loop = asyncio.get_running_loop()
        pnl_map = await loop.run_in_executor(None, lambda: _get_pnl_ndays(n * 7))
        # Bucket into weeks
        week_totals: dict[str, float] = {}
        for dm in pnl_map.values():
            for date, pnl in dm.items():
                import datetime as _dt
                d = _dt.date.fromisoformat(date)
                mon = d - _dt.timedelta(days=d.weekday())
                week_key = f"Week of {mon.isoformat()}"
                week_totals[week_key] = week_totals.get(week_key, 0.0) + pnl
        lines = [f"<b>Weekly PnL — Last {n} weeks</b>\n"]
        for wk, total in sorted(week_totals.items(), reverse=True)[:n]:
            lines.append(f"  {wk}:  {total:+.4f}")
        self._send(chat_id, "\n".join(lines))

    async def _cmd_monthly(self, chat_id: str, n: int) -> None:
        loop = asyncio.get_running_loop()
        pnl_map = await loop.run_in_executor(None, lambda: _get_pnl_ndays(n * 31))
        month_totals: dict[str, float] = {}
        for dm in pnl_map.values():
            for date, pnl in dm.items():
                month_key = date[:7]  # "YYYY-MM"
                month_totals[month_key] = month_totals.get(month_key, 0.0) + pnl
        lines = [f"<b>Monthly PnL — Last {n} months</b>\n"]
        for month, total in sorted(month_totals.items(), reverse=True)[:n]:
            lines.append(f"  {month}:  {total:+.4f}")
        self._send(chat_id, "\n".join(lines))

    async def _cmd_stats(self, chat_id: str) -> None:
        loop = asyncio.get_running_loop()
        import queries as _q
        stats = await loop.run_in_executor(None, _q.get_exit_reason_stats)
        if not stats:
            self._send(chat_id, "No closed trades.")
            return
        total = sum(stats.values())
        lines = [f"<b>Exit Reason Breakdown ({total} total)</b>\n"]
        for reason, cnt in stats.items():
            pct = cnt / total if total else 0
            lines.append(f"  <code>{_html.escape(reason)}</code>:  {cnt} ({pct:.1%})")
        self._send(chat_id, "\n".join(lines))

    async def _cmd_balance(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        equity = await loop.run_in_executor(None, _q.get_nui_equity)
        states = await loop.run_in_executor(None, _get_strategy_states)
        if not equity and not states:
            self._send(chat_id, "[WARN] No equity data available.")
            return
        lines = ["<b>Strategy Equity</b>\n"]
        total = 0.0
        for s in states:
            eq = equity.get(s["id"], 0.0)
            display = _html.escape(_q.resolve_name(s["id"]))
            lines.append(f"  {display}: ${eq:,.2f}")
            total += eq
        if not states:
            for sid, eq in equity.items():
                display = _html.escape(_q.resolve_name(sid))
                lines.append(f"  {display}: ${eq:,.2f}")
                total += eq
        lines.append(f"\n <b>Total: ${total:,.2f}</b>")
        self._send(chat_id, "\n".join(lines))

    async def _cmd_profitfactor(self, chat_id: str) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        trades = await loop.run_in_executor(None, lambda: _q.get_closed_trades(9999))
        if not trades:
            self._send(chat_id, "No closed trades.")
            return
        by_strat: dict[str, list[float]] = {}
        for t in trades:
            by_strat.setdefault(t["strategy_id"], []).append(t["pnl_pct"])
        lines = ["<b>Profit Factor</b>\n"]
        for sid, pnls in sorted(by_strat.items()):
            display = _html.escape(_q.resolve_name(sid))
            gross_profit = sum(p for p in pnls if p > 0)
            gross_loss   = abs(sum(p for p in pnls if p < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else float("inf")
            icon = "[OK]" if pf >= 1.0 else "[WARN]"
            pf_str = f"{pf:.2f}" if pf != float("inf") else "∞"
            lines.append(f"  {icon} {display}:  {pf_str}")
        self._send(chat_id, "\n".join(lines))

    # ── Sprint 7: Config commands ──────────────────────────────────────────────

    async def _cmd_show_config(self, chat_id: str, args: list[str]) -> None:
        import queries as _q
        loop = asyncio.get_running_loop()
        # If alias given, resolve it; else show all monitored
        if args:
            sid = await loop.run_in_executor(None, _q.find_strategy_by_alias, args[0])
            strategy_ids = [sid] if sid else [args[0]]
        else:
            strategy_ids = list(
                getattr(self._relay, "_monitored_containers", {}).values()
            )
        lines = ["<b>Active Config</b>\n"]
        for sid in strategy_ids[:3]:
            display = _html.escape(_q.resolve_name(sid))
            cfg = await loop.run_in_executor(None, lambda s=sid: _q.get_strategy_config(s))
            if not cfg:
                lines.append(f"  {display}: config not found")
                continue
            venue = cfg.get("venue", "?")
            timeframe = cfg.get("timeframe", "?")
            runtime_mode = str(
                cfg.get("runtime_mode")
                or ("dry" if cfg.get("dry_run", True) else "live")
            ).upper()

            capital_label = str(cfg.get("configured_capital_label") or "Capital")
            capital_value = cfg.get("configured_capital")
            if isinstance(capital_value, (int, float)):
                capital_line = f"{capital_label}: ${capital_value:,.0f}"
            elif isinstance(cfg.get("initial_equity"), (int, float)):
                capital_line = f"Initial Equity: ${cfg['initial_equity']:,.0f}"
            elif isinstance(cfg.get("notional_usdt"), (int, float)):
                capital_line = f"Notional: ${cfg['notional_usdt']:,.0f}/leg"
            else:
                capital_line = "Capital: ?"

            detail_parts: list[str] = []
            if isinstance(cfg.get("lookback_days"), (int, float)):
                detail_parts.append(f"Lookback: {int(cfg['lookback_days'])}d")
            if isinstance(cfg.get("warmup_bars"), (int, float)):
                detail_parts.append(f"Warmup: {int(cfg['warmup_bars'])} bars")
            if cfg.get("capital_model") == "notional_usdt":
                notional = cfg.get("notional_usdt")
                configured_assets = cfg.get("configured_assets")
                gross_notional = cfg.get("gross_notional_usdt")
                if isinstance(notional, (int, float)) and isinstance(configured_assets, int):
                    detail_parts.append(
                        f"Notional: ${notional:,.0f}/leg x {configured_assets} assets"
                    )
                if isinstance(gross_notional, (int, float)):
                    detail_parts.append(f"Gross: ${gross_notional:,.0f}")

            details = ""
            if detail_parts:
                details = "\n  " + "  ".join(detail_parts)
            lines.append(
                f"<b>{display}</b>\n"
                f"  Venue: {venue}  Timeframe: {timeframe}  Mode: {runtime_mode}\n"
                f"  {capital_line}{details}"
            )
        self._send(chat_id, "\n".join(lines))

    async def _do_reload_config(self, chat_id: str) -> None:
        import commands_writer as _cw
        count = _cw.write_command_all_strategies("RELOAD_CONFIG")
        self._send(chat_id, f"[OK] RELOAD_CONFIG issued to {count} strategies.")

    async def _do_set_param(self, chat_id: str, param: str, value: str) -> None:
        import commands_writer as _cw
        count = _cw.write_command_all_strategies(
            "SET_PARAM", {"param": param, "value": value}
        )
        self._send(chat_id,
            f"[OK] SET_PARAM <code>{_html.escape(param)}</code> = "
            f"<code>{_html.escape(value)}</code> issued to {count} strategies.")

    # ── Sprint 8: Universe commands ────────────────────────────────────────────

    async def _cmd_whitelist(self, chat_id: str) -> None:
        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)
        locks     = await loop.run_in_executor(None, _get_pair_locks_simple)
        n_pos  = len(positions)
        n_lock = len(locks)
        locked_syms = {lk["pair"] for lk in locks}
        pos_syms    = {p["symbol"] for p in positions}
        eligible = (pos_syms | locked_syms) or {"(no data — run strategy first)"}
        lines = ["<b>Whitelist / Active Universe</b>\n"]
        for sym in sorted(eligible):
            status = "[LOCKED] locked" if sym in locked_syms else (" open" if sym in pos_syms else "[OK]")
            lines.append(f"  <code>{_html.escape(sym)}</code>: {status}")
        lines.append(f"\n  {n_pos} open positions  {n_lock} locks")
        self._send(chat_id, "\n".join(lines))

    async def _do_blacklist(self, chat_id: str, sym: str, delete: bool) -> None:
        import commands_writer as _cw
        cmd = "BLACKLIST_DELETE" if delete else "BLACKLIST"
        count = _cw.write_command_all_strategies(cmd, {"symbol": sym})
        action = "removed from" if delete else "added to"
        self._send(chat_id,
            f"[OK] <code>{_html.escape(sym)}</code> {action} blacklist "
            f"(issued to {count} strategies).")

    # ── Sprint 4: Emergency controls ──────────────────────────────────────────

    async def _cmd_kill_all(self, chat_id: str) -> None:
        import queries as _q
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = list(monitored.values())
        missing_pause = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_pause_entries")]
        missing_force = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_force_exit_all")]
        if missing_pause or missing_force:
            missing = sorted(set(missing_pause + missing_force))
            short = ", ".join(missing[:6]) + (" ..." if len(missing) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: kill requires strategy support.\n"
                "Missing capabilities: <code>cap_pause_entries=true</code> and <code>cap_force_exit_all=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)
        n = len(positions)
        syms = ", ".join(
            f"{p['symbol']} {p['direction']}"
            for p in positions[:6]
        )
        if n > 6:
            syms += f"... (+{n-6} more)"

        await self._cmd_confirm(
            chat_id,
            title="Kill All Strategies",
            description=(
                f"This will <b>close all {n} open positions</b> and <b>pause entries</b> "
                f"on all strategies.\n\n"
                f"Positions: {_html.escape(syms) or 'none'}\n\n"
                f"Strategies keep running — use /resume <name> for one strategy or /resume_all for confirmed fleet resume."
            ),
            fn=lambda: self._do_kill(chat_id, scope="all"),
            key_prefix="kill_all",
        )

    async def _cmd_kill_strategy(self, chat_id: str, scope: str) -> None:
        import queries as _q
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = [sid for sid in monitored.values() if scope in sid.lower()]
        missing_pause = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_pause_entries")]
        missing_force = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_force_exit_all")]
        if missing_pause or missing_force:
            missing = sorted(set(missing_pause + missing_force))
            short = ", ".join(missing[:6]) + (" ..." if len(missing) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: kill requires strategy support.\n"
                "Missing capabilities: <code>cap_pause_entries=true</code> and <code>cap_force_exit_all=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)
        filtered  = [p for p in positions if scope in p["strategy_id"].lower()]
        n = len(filtered)
        syms = ", ".join(
            f"{p['symbol']} {p['direction']}"
            for p in filtered[:6]
        )

        await self._cmd_confirm(
            chat_id,
            title=f"Kill {scope.upper()} Strategies",
            description=(
                f"This will <b>close {n} open positions</b> and <b>pause entries</b> "
                f"on {scope.upper()} strategies.\n\n"
                f"Positions: {_html.escape(syms) or 'none'}"
            ),
            fn=lambda: self._do_kill(chat_id, scope=scope),
            key_prefix=f"kill_{scope}",
        )

    async def _do_kill(self, chat_id: str, scope: str) -> None:
        import commands_writer as _cw
        # Get strategy ids matching scope
        monitored = getattr(self._relay, "_monitored_containers", {})
        if scope == "all":
            targets = list(monitored.values())
        else:
            targets = [sid for sid in monitored.values() if scope in sid.lower()]

        failures: list[str] = []
        for sid in targets:
            # Canonical FORCE_EXIT payload form is `{"tradeid": "all"}` per
            # strategies/shared/nui_pg_wiring.py:_build_force_exit_callback.
            # The historic `{"symbol": "all"}` was refused with
            # "missing tradeid/trade_row_id" on every strategy using the
            # default callback (S2, S3, S4, S5, S8) — see the 2026-06-03
            # kill-switch incident report. Command names are normalised to
            # UPPERCASE for audit-log consistency with the daemon path and
            # the manager's durable command bus.
            if _cw.write_command(sid, "FORCE_EXIT", {"tradeid": "all"}) is None:
                failures.append(f"{sid}:FORCE_EXIT")
            if _cw.write_command(sid, "PAUSE_ENTRIES", {}) is None:
                failures.append(f"{sid}:PAUSE_ENTRIES")

        if failures:
            short = ", ".join(failures[:6]) + (" ..." if len(failures) > 6 else "")
            raise CommandEnqueueError(
                f"Failed to enqueue kill commands for {len(failures)} write(s): {short}"
            )

        self._send(chat_id,
            f"[OFF] <b>Kill {scope.upper()} executed</b>\n"
            f"force_exit all + pause issued to {len(targets)} strategies.\n"
            f"Use /resume <name> for one strategy or /resume_all for confirmed fleet resume."
        )

    async def _cmd_stop_entries(self, chat_id: str, scope: str) -> None:
        import queries as _q
        if scope in ("all", "*", "system", "systemwide"):
            self._send(chat_id, "Usage: /stop_entries <name>\nUse /pause_all for an explicit confirmed fleet pause.")
            return
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = [sid for sid in monitored.values() if scope in sid.lower()]
        if not targets:
            resolved = _q.find_strategy_by_alias(scope)
            targets = [resolved] if resolved else []
        if not targets:
            self._send(chat_id, f"[WARN] No strategy matching <code>{_html.escape(scope)}</code>.")
            return

        unsupported = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_pause_entries")]
        if unsupported:
            short = ", ".join(unsupported[:6]) + (" ..." if len(unsupported) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: pause/stop_entries is not enabled for one or more strategies.\n"
                "Missing capability: <code>cap_pause_entries=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        n = len(targets)
        await self._cmd_confirm(
            chat_id,
            title=f"Stop Entries — {scope.upper()}",
            description=(
                f"Will pause new entries on <b>{n} matching strategy</b>.\n"
                f"Open positions and exits continue normally."
            ),
            fn=lambda: self._do_stop_entries(chat_id, targets),
            key_prefix="stop_entries",
        )

    async def _do_stop_entries(self, chat_id: str, targets: list[str]) -> None:
        import commands_writer as _cw
        failures: list[str] = []
        for sid in targets:
            if _cw.write_command(sid, "pause", {}) is None:
                failures.append(sid)
        if failures:
            short = ", ".join(failures[:6]) + (" ..." if len(failures) > 6 else "")
            raise CommandEnqueueError(
                f"Failed to enqueue pause for {len(failures)}/{len(targets)} strategy(ies): {short}"
            )
        self._send(chat_id,
            f"pause issued to {len(targets)} strategies.\n"
            f"Use /resume <name> to re-enable.")

    async def _cmd_resume(self, chat_id: str, scope: str) -> None:
        import queries as _q
        if scope in ("all", "*", "system", "systemwide"):
            self._send(chat_id, "Usage: /resume <name>\nUse /resume_all for an explicit confirmed fleet resume.")
            return
        # Check kill switch cooldown
        ks_state = getattr(self._relay, "_kill_switch_state", None)
        cooldown_msg = ""
        if ks_state and ks_state.in_cooldown:
            remaining = max(0, int((ks_state.cooldown_until - time.time()) / 60))
            cooldown_msg = (
                f"\n\n[WARN] Kill switch triggered {remaining}m ago: <i>{_html.escape(ks_state.last_trigger)}</i>"
            )

        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = [sid for sid in monitored.values() if scope in sid.lower()]
        if not targets:
            resolved = _q.find_strategy_by_alias(scope)
            targets = [resolved] if resolved else []
        if not targets:
            self._send(chat_id, f"[WARN] No strategy matching <code>{_html.escape(scope)}</code>.")
            return
        killed, unknown = _resume_terminal_kill_guard(targets)
        if killed or unknown:
            self._send(chat_id, _resume_terminal_kill_block_message(killed, unknown))
            return
        unsupported = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_pause_entries")]
        if unsupported:
            short = ", ".join(unsupported[:6]) + (" ..." if len(unsupported) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: resume is not enabled for one or more strategies.\n"
                "Missing capability: <code>cap_pause_entries=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        n = len(targets)
        await self._cmd_confirm(
            chat_id,
            title=f"Resume Entries — {scope.upper()}",
            description=(
                f"Will re-enable new entries on <b>{n} matching strategy</b>.{cooldown_msg}"
            ),
            fn=lambda: self._do_resume(
                chat_id, targets, ks_state, clear_kill_cooldown=False,
            ),
            key_prefix="resume",
        )

    async def _do_resume(
        self, chat_id: str, targets: list[str], ks_state, *,
        clear_kill_cooldown: bool,
    ) -> None:
        killed, unknown = _resume_terminal_kill_guard(targets)
        if killed or unknown:
            self._send(chat_id, _resume_terminal_kill_block_message(killed, unknown))
            return
        import commands_writer as _cw
        failures: list[str] = []
        for sid in targets:
            if _cw.write_reactivation_command(sid, "resume", {}) is None:
                failures.append(sid)
        if failures:
            short = ", ".join(failures[:6]) + (" ..." if len(failures) > 6 else "")
            raise CommandEnqueueError(
                f"Failed to enqueue resume for {len(failures)}/{len(targets)} strategy(ies): {short}"
            )
        if ks_state and clear_kill_cooldown:
            ks_state.clear_cooldown()
        self._send(chat_id,
            f"resume issued to {len(targets)} strategy(ies). Entries re-enabled.")

    async def _cmd_resume_all(self, chat_id: str) -> None:
        import queries as _q
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = list(monitored.values())
        killed, unknown = _resume_terminal_kill_guard(targets)
        if killed or unknown:
            self._send(chat_id, _resume_terminal_kill_block_message(killed, unknown))
            return
        unsupported = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_pause_entries")]
        if unsupported:
            short = ", ".join(unsupported[:6]) + (" ..." if len(unsupported) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: resume_all is not enabled for one or more strategies.\n"
                "Missing capability: <code>cap_pause_entries=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        ks_state = getattr(self._relay, "_kill_switch_state", None)
        await self._cmd_confirm(
            chat_id,
            title="Resume All Entries",
            description=(
                f"Will re-enable new entries on <b>all {len(targets)} strategies</b>.\n"
                "This is a systemwide user command and will only execute after this confirmation."
            ),
            fn=lambda: self._do_resume(
                chat_id, targets, ks_state, clear_kill_cooldown=True,
            ),
            key_prefix="resume_all",
        )

    async def _cmd_mute(self, chat_id: str, level: str, duration: int) -> None:
        mute = getattr(self._relay, "_mute_state", None)
        current = mute.describe() if mute else "unknown"
        await self._cmd_confirm(
            chat_id,
            title=f"Mute Alerts — {level}",
            description=(
                f"Mute level: <b>{level}</b> Duration: <b>{duration} minutes</b>\n"
                f"CRITICAL and OFFLINE alerts will still fire regardless.\n"
                f"Current state: {_html.escape(current)}"
            ),
            fn=lambda: self._do_mute(chat_id, level, duration),
            key_prefix="mute",
        )

    async def _do_mute(self, chat_id: str, level: str, duration: int) -> None:
        mute = getattr(self._relay, "_mute_state", None)
        if mute:
            mute.set_mute(level, duration)
        self._send(chat_id, f"[MUTED] Alerts muted ({level}) for {duration} minutes.")

    async def _cmd_unmute(self, chat_id: str) -> None:
        mute = getattr(self._relay, "_mute_state", None)
        if mute:
            mute.clear()
        self._send(chat_id, "All alerts restored.")

    # ── Sprint 5: Position control ─────────────────────────────────────────────

    async def _cmd_force_exit(self, chat_id: str, sym: str) -> None:
        import queries as _q

        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = list(monitored.values())
        unsupported = [sid for sid in targets if not _q.strategy_capability_enabled(sid, "cap_force_exit_all")]
        if unsupported:
            short = ", ".join(unsupported[:6]) + (" ..." if len(unsupported) > 6 else "")
            self._send(
                chat_id,
                "[FAIL] Unsupported: force_exit is not enabled for one or more strategies.\n"
                "Missing capability: <code>cap_force_exit_all=true</code>\n"
                f"Unsupported: <code>{_html.escape(short) or 'unknown'}</code>",
            )
            return

        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, _get_open_positions)
        if sym == "ALL":
            n = len(positions)
            desc = f"Force-close ALL {n} open positions across all strategies."
        else:
            matching = [p for p in positions if p["symbol"].upper() == sym.upper()]
            if not matching:
                self._send(chat_id, f"[WARN] No open position for <code>{_html.escape(sym)}</code>.")
                return
            desc = (
                f"Force-close <code>{_html.escape(sym)}</code>:\n"
                + "\n".join(
                    f"  {p['strategy_id']}: {p['direction']} @ {p['entry_price']:.4g}"
                    for p in matching
                )
            )

        await self._cmd_confirm(
            chat_id,
            title=f"Force Exit {sym}",
            description=desc,
            fn=lambda: self._do_force_exit(chat_id, sym),
            key_prefix="force_exit",
        )

    async def _do_force_exit(self, chat_id: str, sym: str) -> None:
        import commands_writer as _cw
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = list(monitored.values())

        # The SDK's default force_exit callback (per
        # strategies/shared/nui_pg_wiring.py:_build_force_exit_callback)
        # supports only two payload shapes:
        #   {"tradeid": "all"}  — close every open position
        #   {"tradeid": <int>}  — close one live_trades row by id
        # There is no native "close-by-symbol" path. Telegram does not
        # know the live_trades row id for an arbitrary symbol, so the
        # per-symbol form has to be served from the web dashboard
        # (which has the row id) or via the JSON API directly.
        if sym.upper() == "ALL":
            payload = {"tradeid": "all"}
            count = _cw.write_command_all_strategies(
                "FORCE_EXIT", payload, strategy_ids=targets,
            )
            if targets and count != len(targets):
                raise CommandEnqueueError(
                    f"Failed to enqueue FORCE_EXIT for {len(targets)-count}/{len(targets)} strategies"
                )
            self._send(
                chat_id,
                f"[OK] FORCE_EXIT issued to {count} strategies — closing every "
                "open position.",
            )
            return

        # Per-symbol close from Telegram is not yet supported. Surface a
        # clear refusal so the operator knows where to go next, rather
        # than silently enqueueing a payload the SDK will refuse.
        self._send(
            chat_id,
            (
                f"[REJECTED] FORCE_EXIT <code>{_html.escape(sym)}</code> — per-symbol "
                "close is not supported via Telegram because the strategy "
                "SDK requires a trade-row id (which Telegram does not "
                "know). Two options:\n"
                "• Close the specific position from the web dashboard "
                "(it has the row id available).\n"
                "• Use <code>/force_exit ALL</code> to close every open "
                "position on every strategy."
            ),
        )

    async def _cmd_cancel_open_order(self, chat_id: str, sym: str) -> None:
        await self._cmd_confirm(
            chat_id,
            title=f"Cancel Open Order — {sym}",
            description=f"Cancel any pending (unfilled) order for <code>{_html.escape(sym)}</code>.",
            fn=lambda: self._do_cancel_open_order(chat_id, sym),
            key_prefix="cancel_order",
        )

    async def _do_cancel_open_order(self, chat_id: str, sym: str) -> None:
        import commands_writer as _cw
        monitored = getattr(self._relay, "_monitored_containers", {})
        targets = list(monitored.values())
        count = _cw.write_command_all_strategies(
            "CANCEL_OPEN_ORDER",
            {"symbol": sym},
            strategy_ids=targets,
        )
        if targets and count != len(targets):
            raise CommandEnqueueError(
                f"Failed to enqueue CANCEL_OPEN_ORDER for {len(targets)-count}/{len(targets)} strategies"
            )
        self._send(chat_id,
            f"[OK] CANCEL_OPEN_ORDER <code>{_html.escape(sym)}</code> issued to {count} strategies.")

    # ── Docker Operations ─────────────────────────────────────────────────────

    async def _cmd_diagnose(self, chat_id: str) -> None:
        """System diagnostic — shows all monitored containers + warnings."""
        import queries as _q
        loop = asyncio.get_running_loop()
        diag = await loop.run_in_executor(
            self._relay._executor, _q.get_system_diagnostic
        )
        from formatter import format_diagnostic
        msg = format_diagnostic(diag)
        self._send(chat_id, msg)

    async def _cmd_docker_action(self, chat_id: str, action: str, target: str) -> None:
        """Confirm and execute a container lifecycle action (restart/stop/start)."""
        import queries as _q
        loop = asyncio.get_running_loop()
        info = await loop.run_in_executor(
            self._relay._executor, _q.resolve_container_info, target
        )
        if not info:
            self._send(
                chat_id,
                f"Container not found: <code>{_html.escape(target)}</code>\n"
                f"Use /diagnose to see available containers."
            )
            return
        resolved = info["name"]
        container_id = info["id"]
        strategy_id = info.get("strategy_id", "")
        is_strategy = bool(info.get("is_strategy", strategy_id))
        expected_client_addr = str(info.get("postgres_client_addr") or "").strip()

        if is_strategy and not expected_client_addr:
            self._send(
                chat_id,
                f"Blocked: <b>{_html.escape(resolved)}</b> has no exact PostgreSQL "
                "network address; no lifecycle action was attempted.",
            )
            return

        # F17.5: Block lifecycle ops on infrastructure containers
        _INFRA_BLOCKED = {"nautilus-postgres", "docker-socket-proxy"}
        if resolved.lower() in _INFRA_BLOCKED:
            self._send(
                chat_id,
                f"Blocked: <b>{_html.escape(resolved)}</b> is an infrastructure container.\n"
                f"Use SSH for direct infra management."
            )
            return

        action_labels = {"restart": "Restart", "stop": "Stop", "start": "Start"}
        label = action_labels.get(action, action.title())

        async def _do_action():
            if action == "restart":
                if is_strategy:
                    ok, detail, event_id = await loop.run_in_executor(
                        self._relay._executor,
                        _q.restart_strategy_with_baseline,
                        container_id,
                        strategy_id,
                        expected_client_addr,
                    )
                else:
                    ok, detail = await loop.run_in_executor(
                        self._relay._executor, _q.container_action_exact, container_id, resolved, "restart"
                    )
            elif action == "stop":
                ok, detail = await loop.run_in_executor(
                    self._relay._executor, _q.container_action_exact, container_id, resolved, "stop"
                )
            else:  # start
                if is_strategy:
                    ok, detail, event_id = await loop.run_in_executor(
                        self._relay._executor,
                        _q.restart_strategy_with_baseline,
                        container_id,
                        strategy_id,
                        expected_client_addr,
                        "operator",
                        "start",
                    )
                else:
                    ok, detail = await loop.run_in_executor(
                        self._relay._executor, _q.container_action_exact, container_id, resolved, "start"
                    )
            if ok:
                suffix = (
                    f"; event <code>{_html.escape(event_id)}</code> ACTUATED — "
                    "awaiting first post-restart equity"
                    if is_strategy else ""
                )
                self._send(chat_id, f"[OK] {label}ed <b>{_html.escape(resolved)}</b>{suffix}")
            else:
                self._send(chat_id, f"[FAIL] {label} failed: {_html.escape(detail)}")

        await self._cmd_confirm(
            chat_id,
            title=f"{label} {resolved}",
            description=f"{label} container <b>{_html.escape(resolved)}</b>?",
            fn=_do_action,
            key_prefix=f"docker_{action}",
        )

    async def _cmd_graceful_restart(self, chat_id: str, target: str) -> None:
        """Graceful restart: send NUI stop command → wait for exit → auto-restart.

        Flow:
          1. Resolve container name + strategy_id
          2. Send 'stop' command via NUI command bus
          3. Strategy processes stop → runs pre_exit_hook → exits
          4. Docker restart: unless-stopped auto-restarts the container
          5. Timeout (60s): force restart via Docker API

        Use /restart --force for immediate Docker restart (skip graceful).
        """
        import queries as _q
        loop = asyncio.get_running_loop()

        info = await loop.run_in_executor(
            self._relay._executor, _q.resolve_container_info, target
        )
        if not info:
            self._send(
                chat_id,
                f"Container not found: <code>{_html.escape(target)}</code>\n"
                f"Use /diagnose to see available containers."
            )
            return

        container_name = info["name"]
        strategy_id = info["strategy_id"]
        container_id = info["id"]
        is_strategy = bool(info.get("is_strategy", strategy_id))
        expected_client_addr = str(info.get("postgres_client_addr") or "").strip()

        if is_strategy and not expected_client_addr:
            self._send(
                chat_id,
                f"Blocked: <b>{_html.escape(container_name)}</b> has no exact PostgreSQL "
                "network address; no restart was attempted.",
            )
            return

        # Block infra containers
        _INFRA_BLOCKED = {"nautilus-postgres", "docker-socket-proxy"}
        if container_name.lower() in _INFRA_BLOCKED:
            self._send(
                chat_id,
                f"Blocked: <b>{_html.escape(container_name)}</b> is an infrastructure container.\n"
                f"Use SSH for direct infra management."
            )
            return

        async def _do_graceful():
            # Infrastructure containers have no terminal strategy latch. Keep
            # their explicit operator action available, but pin it to the ID
            # resolved before confirmation.
            if not is_strategy:
                ok, detail = await loop.run_in_executor(
                    self._relay._executor, _q.container_action_exact, container_id, container_name, "restart"
                )
                if ok:
                    self._send(chat_id, f"[OK] Restarted <b>{_html.escape(container_name)}</b>")
                else:
                    self._send(chat_id, f"[FAIL] Restart failed: {_html.escape(detail)}")
                return

            # A cooperative stop exits under Docker's ``unless-stopped`` policy,
            # which can auto-start the container outside the terminal-latch lock.
            # Use the exact guarded restart instead: it holds the strategy row
            # lock through the only Docker actuation and serializes with a kill.
            self._send(
                chat_id,
                f"Graceful stop is disabled for strategy <b>{_html.escape(container_name)}</b>; "
                "performing a terminal-latch-guarded restart...",
            )
            ok, detail, event_id = await loop.run_in_executor(
                self._relay._executor,
                _q.restart_strategy_with_baseline,
                container_id,
                strategy_id,
                expected_client_addr,
            )
            if ok:
                self._send(
                    chat_id,
                    f"[OK] Restarted <b>{_html.escape(container_name)}</b>; event "
                    f"<code>{_html.escape(event_id)}</code> ACTUATED — awaiting first "
                    "post-restart equity",
                )
            else:
                self._send(chat_id, f"[FAIL] Restart failed: {_html.escape(detail)}")
            return

        await self._cmd_confirm(
            chat_id,
            title=f"Graceful Restart {container_name}",
            description=(
                f"Graceful restart <b>{_html.escape(container_name)}</b>?\n\n"
                f"This sends a stop command, waits for clean exit (up to 60s), "
                f"then auto-restarts. Use /restart --force for immediate restart."
            ),
            fn=_do_graceful,
            key_prefix="docker_graceful_restart",
        )

    async def _cmd_pause_all(self, chat_id: str) -> None:
        """Pause new entries on all strategies via commands_writer."""
        async def _do_pause():
            import commands_writer as _cw
            monitored = getattr(self._relay, "_monitored_containers", {})
            targets = list(monitored.values())
            count = _cw.write_command_all_strategies(
                "PAUSE_ENTRIES", {}, strategy_ids=targets,
            )
            self._send(chat_id, f"[OK] PAUSE_ENTRIES issued to {count} strategies.")

        await self._cmd_confirm(
            chat_id,
            title="Pause All Entries",
            description="Stop new trade entries on <b>all</b> running strategies.",
            fn=_do_pause,
            key_prefix="pause_all",
        )

    async def _cmd_auto_toggle(self, chat_id: str, enabled: bool) -> None:
        """Toggle auto-remediation on/off."""
        try:
            from auto_remediation import set_enabled
            set_enabled(enabled)
            state = "ENABLED" if enabled else "DISABLED"
            self._send(chat_id, f"[OK] Auto-remediation <b>{state}</b>")
        except ImportError:
            self._send(chat_id, "[WARN] Auto-remediation module not available.")

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _fire_sender(self, fn, *args) -> None:
        """Non-blocking fire-and-forget: schedules fn(*args) in executor from async callers."""
        try:
            loop = asyncio.get_running_loop()
            loop.run_in_executor(getattr(self._relay, "_executor", None), fn, *args)
        except RuntimeError:
            # Called from a thread (not the event loop) — invoke directly
            fn(*args)

    def _send(self, chat_id: str, text: str) -> None:
        """Non-blocking send — schedules in executor when event loop is running."""
        self._fire_sender(self._sender.send_message, self._token, chat_id, text)

    def send_startup_announcement(self, chat_id: str) -> None:
        """Startup announcement — uses display names, not container names."""
        import queries as _q
        running = _q.list_monitored_containers()

        # Seed the in-memory tracker so on_event doesn't re-announce
        tracked = getattr(self._relay, "_monitored_containers", {})
        for c in running:
            if c.get("status") == "running":
                tracked[c["name"]] = c.get("strategy_id", c["name"])

        online = [c for c in running if c.get("status") == "running"]

        if not online:
            msg = "[ON] <b>NautilusTrader relay started.</b> No strategies online yet."
        else:
            # Resolve display names
            strat_lines = []
            for c in online:
                sid = c.get("strategy_id", c["name"])
                display = _html.escape(_q.resolve_name(sid))
                badge = mode_badge(_q.resolve_mode(sid))
                strat_lines.append(f"  {badge} {display}")
            strat_str = "\n".join(strat_lines)
            msg = (
                f"[ON] <b>NautilusTrader relay started</b>\n\n"
                f"<b>Strategies online:</b>\n{strat_str}\n\n"
                f"Send /menu for quick access or /status for overview."
            )
        self._send(chat_id, msg)


# ── Module-level data access wrappers (run in executor) ─────────────────────

def _get_containers():
    import queries as _q
    return _q.list_monitored_containers()

def _get_open_positions():
    import queries as _q
    return _q.get_open_positions()

def _get_pnl_today():
    import queries as _q
    return _q.get_pnl_today()

def _get_unrealized_pnl_open():
    import queries as _q
    return _q.get_unrealized_pnl_open()

def _get_pnl_ndays(n: int):
    import queries as _q
    return _q.get_pnl_ndays(n)

def _get_freshness():
    import queries as _q
    return _q.get_data_freshness()

def _get_strategy_states():
    import queries as _q
    return _q.get_strategy_states()

def _get_pair_locks_simple():
    import queries as _q
    return _q.get_pair_locks()


def _terminal_kill_state(strategy_id: str):
    """Return a typed terminal result, treating all lookup faults as UNKNOWN."""
    try:
        from kill_switch_daemon import TerminalKilledState, get_terminal_killed_state

        state = get_terminal_killed_state(strategy_id)
        if state in (
            TerminalKilledState.KILLED,
            TerminalKilledState.NOT_KILLED,
            TerminalKilledState.UNKNOWN,
        ):
            return state
    except Exception:
        log.exception("[bot] terminal killed-state lookup failed for %r", strategy_id)
    try:
        from kill_switch_daemon import TerminalKilledState
        return TerminalKilledState.UNKNOWN
    except Exception:
        return "UNKNOWN"


def _resume_terminal_kill_guard(targets: list[str]) -> tuple[list[str], list[str]]:
    """Classify every target; only explicit NOT_KILLED permits a resume."""
    killed: list[str] = []
    unknown: list[str] = []
    for strategy_id in targets:
        state = _terminal_kill_state(strategy_id)
        value = getattr(state, "value", state)
        if value == "KILLED":
            killed.append(str(strategy_id))
        elif value != "NOT_KILLED":
            unknown.append(str(strategy_id))
    return killed, unknown


def _resume_terminal_kill_block_message(killed: list[str], unknown: list[str]) -> str:
    details: list[str] = []
    if killed:
        details.append("KILLED: <code>" + _html.escape(", ".join(killed[:6])) + "</code>")
    if unknown:
        details.append("UNKNOWN: <code>" + _html.escape(", ".join(unknown[:6])) + "</code>")
    return (
        "[BLOCKED] Resume was not sent because terminal kill state is "
        + "; ".join(details)
        + ". Resolve the kill state explicitly before resuming entries."
    )

def _is_paused(strategy_id: str) -> bool:
    """Check if entries are paused for a strategy via V3 PG metadata."""
    import psycopg2
    # AUD-025 canonical resolver. Returns None on miss → returns False
    # (assume not paused) preserves prior behavior.
    from dsn import resolve_dsn_or_none
    dsn = resolve_dsn_or_none("trading_ops")
    if not dsn:
        return False
    try:
        conn = psycopg2.connect(dsn, connect_timeout=3, options="-c statement_timeout=3000")
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT value
                      FROM metadata
                     WHERE strategy_id=%s
                       AND key IN ('paused', 'entries_paused')
                     ORDER BY CASE WHEN key='paused' THEN 0 ELSE 1 END
                     LIMIT 1
                    """,
                    (strategy_id,),
                )
                row = cur.fetchone()
                value = str(row[0]).strip().lower() if row and row[0] is not None else ""
                return value in ("1", "true", "yes", "on")
        finally:
            conn.close()
    except Exception:
        return False

def _has_pending_confirm_for_chat(chat_id: str) -> bool:
    """Return True if there's an unexpired confirm prompt for this chat."""
    now = time.time()
    return any(
        stored_chat == chat_id and now < expire_ts
        for (_, expire_ts, _, stored_chat) in _pending_confirms.values()
    )

def _fmt_uptime(hours: float) -> str:
    if hours < 1:
        return f"{hours*60:.0f}m"
    if hours < 24:
        return f"{hours:.0f}h"
    return f"{hours/24:.0f}d {hours%24:.0f}h"

def _fmt_usdt(value) -> str:
    try:
        v = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        v = Decimal("0")
    return f"${v:+,.2f}"


def _money_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _coverage_text(row: dict) -> str:
    coverage = row.get("closed_pnl_coverage") if isinstance(row, dict) else None
    if not isinstance(coverage, dict):
        coverage = {
            "verified": int(row.get("closed_verified_count") or 0),
            "unknown": int(row.get("closed_unknown_count") or 0),
            "total": int(row.get("closed_total_count") or 0),
        }
    total = int(coverage.get("total") or 0)
    if not total:
        return ""
    verified = int(coverage.get("verified") or 0)
    return f"closed coverage {verified}/{total}"


def _build_pnl_statement_message(
    statement: dict[str, dict],
    *,
    n_days: int,
    resolve_name,
    drawdown_evidence: dict[str, dict] | None = None,
    server_time: float | None = None,
) -> str:
    title = "Today" if int(n_days or 1) <= 1 else f"Last {int(n_days)} days"
    lines = [f"<b>PnL — {title}</b> — USDT only · no conversion\n"]

    total_realized = Decimal("0")
    total_upnl = Decimal("0")
    total_net = Decimal("0")
    total_open = 0
    total_priced = 0
    total_unpriced = 0
    total_unknown_closed = 0
    total_wallet_unknown = 0

    if not statement:
        return "\n".join(lines + ["No PnL rows found."])

    projection_statuses = {
        str(row.get("strategy_accounting_status"))
        for row in statement.values()
        if row.get("strategy_accounting_status")
    }
    if "shadow" in projection_statuses:
        lines.append("<b>SHADOW DIAGNOSTIC</b> — strategy allocation truth is not authoritative.\n")
    elif "unavailable" in projection_statuses:
        lines.append("<b>UNAVAILABLE</b> — authoritative strategy wallet prerequisites are not met.\n")

    evidence_by_strategy = drawdown_evidence or {}
    now = time.time() if server_time is None else float(server_time)
    for sid, row in sorted(statement.items()):
        strategy_id = str(row.get("strategy_id") or sid)
        display = _html.escape(str(resolve_name(strategy_id)))
        realized = _money_decimal(
            row.get("realized_pnl", row.get("realized_pnl_usdt")) or 0
        )
        wallet_unknown = row.get("coverage_status") == "UNREALIZED_AND_DEPLOYED_UNAVAILABLE"
        upnl = None if wallet_unknown else _money_decimal(
            row.get("open_unrealized_pnl", row.get("open_upnl_usdt")) or 0
        )
        net_raw = row.get("known_net_pnl", row.get("known_net_pnl_usdt"))
        net = None if wallet_unknown else (
            _money_decimal(net_raw)
            if net_raw
            else realized + (upnl or Decimal("0"))
        )
        open_count = int(row.get("open_count") or 0)
        priced = int(row.get("open_priced_count") or 0)
        unpriced = int(row.get("open_unpriced_count") or 0)
        unknown_closed = int(row.get("closed_unknown_count") or 0)

        total_realized += realized
        total_upnl += upnl or Decimal("0")
        total_net += net or Decimal("0")
        total_open += open_count
        total_priced += priced
        total_unpriced += unpriced
        total_unknown_closed += unknown_closed
        total_wallet_unknown += int(wallet_unknown)

        quality_bits = []
        if open_count:
            quality_bits.append(f"priced {priced}/{open_count}")
        if unpriced:
            quality_bits.append(f"unpriced open {unpriced}")
        coverage = _coverage_text(row)
        if coverage:
            quality_bits.append(coverage)
        if unknown_closed:
            quality_bits.append(f"unknown closed {unknown_closed}")
        if row.get("loss_contribution_rank") is not None:
            quality_bits.append(f"loss rank #{int(row['loss_contribution_rank'])}")
        if row.get("pool_key"):
            quality_bits.append(f"pool {_html.escape(str(row['pool_key']))}")
        quality = " · " + " · ".join(quality_bits) if quality_bits else ""

        if wallet_unknown:
            pnl_text = "uPnL:unknown  · Net:unknown"
        else:
            pnl_text = f"uPnL: {_fmt_usdt(upnl)}  · Known net: {_fmt_usdt(net)}"
        lines.append(
            f"  <b>{display}</b>\n"
            f"    Realized: {_fmt_usdt(realized)}  · {pnl_text}{quality}"
        )
        reservation = row.get("reservation_health")
        if isinstance(reservation, dict):
            def _known_money(name: str) -> str:
                value = reservation.get(name)
                return "unknown" if value is None else _fmt_usdt(value)
            lines.append(
                "    Opening: " + _known_money("opening_allocation")
                + " · Net contributed: " + _known_money("net_contributed_capital")
                + " · Trading contribution: " + _known_money("trading_contribution")
                + " · Wallet: " + _known_money("realized_wallet")
                + "\n    Held: " + _known_money("held")
                + " · Committed: " + _known_money("committed")
                + " · Max deployable: " + _known_money("max_deployable")
            )
            if reservation.get("block_reason"):
                lines.append(
                    "    Recovery blocked: "
                    + _html.escape(str(reservation["block_reason"]))
                )
            # strategy_accounting_display_max_age_seconds is carried by the
            # query result; the formatter never extends its authority lifetime.
        evidence = evidence_by_strategy.get(strategy_id) or {}
        lifetime = evidence.get("lifetime_high_water") or {}
        operator = evidence.get("operator_approval") or {}
        restart = evidence.get("container_restart") or {}

        lifetime_text = (
            f"<b>{float(lifetime['drawdown']):.2%}</b> · peak "
            f"{_fmt_usdt(float(lifetime.get('baseline_equity') or 0.0))}"
            if lifetime.get("available") and lifetime.get("drawdown") is not None
            else "<b>Unavailable</b>"
        )
        operator_text = (
            f"<b>{float(operator['drawdown']):.2%}</b>"
            if operator.get("available") and operator.get("drawdown") is not None
            else "<b>Unavailable — no typed approval baseline</b>"
        )
        restart_state = str(restart.get("state") or "MISSING")
        if restart.get("available") and restart.get("drawdown") is not None:
            restart_text = f"<b>{float(restart['drawdown']):.2%}</b>"
        elif restart_state in {"PENDING", "ACTUATED"}:
            restart_text = "<b>Unavailable — awaiting first post-restart equity</b>"
        elif restart_state == "MISSING":
            restart_text = "<b>Unavailable — no trusted restart event</b>"
        else:
            restart_text = f"<b>Unavailable — {restart_state.lower()}</b>"
        details = [restart_state]
        if restart.get("source"):
            details.append(str(restart["source"]))
        if restart.get("event_id"):
            details.append(f"event {restart['event_id']}")
        established_at = restart.get("established_at")
        if established_at is not None:
            established_epoch = float(established_at)
            details.append(
                "established "
                + time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime(established_epoch))
            )
            age_s = max(0, int(now - established_epoch))
            age = f"{age_s // 60}m" if age_s < 3600 else f"{age_s / 3600:.1f}h"
            details.append(f"age {age}")
        lines.append(
            f"    Lifetime high-water: {lifetime_text}\n"
            f"    Since approved resume: {operator_text}\n"
            f"    Since container restart: {restart_text} · "
            + " · ".join(_html.escape(part) for part in details)
        )

    portfolio_quality = []
    if total_open:
        portfolio_quality.append(f"priced {total_priced}/{total_open}")
    if total_unpriced:
        portfolio_quality.append(f"unpriced open {total_unpriced}")
    if total_unknown_closed:
        portfolio_quality.append(f"unknown closed {total_unknown_closed}")
    quality = " · " + " · ".join(portfolio_quality) if portfolio_quality else ""

    if total_wallet_unknown:
        portfolio_pnl = "uPnL: <b>unknown</b>  · Net: <b>unknown</b>"
    else:
        portfolio_pnl = (
            f"uPnL: <b>{_fmt_usdt(total_upnl)}</b>  · "
            f"Known net: <b>{_fmt_usdt(total_net)}</b>"
        )
    lines.append(
        f"\n<b>Portfolio</b>\n"
        f"  Realized: <b>{_fmt_usdt(total_realized)}</b>  · "
        f"{portfolio_pnl}{quality}"
    )
    if total_unpriced or total_unknown_closed:
        lines.append(
            "\n<i>Coverage: closed PnL verified/total is shown above. "
            "Known net excludes positions or closes whose PnL is unknown.</i>"
        )
    return "\n".join(lines)


def _pnl_statement_row(statement: dict[str, dict], sid: str) -> dict:
    import queries as _queries

    selected = _queries.get_strategy_pnl_statement_row(statement, sid)
    if selected:
        return selected
    return {
        "realized_pnl": 0.0,
        "realized_pnl_usdt": 0.0,
        "open_unrealized_pnl": 0.0,
        "open_upnl_usdt": 0.0,
        "known_net_pnl": 0.0,
        "known_net_pnl_usdt": 0.0,
        "closed_verified_count": 0,
        "closed_unknown_count": 0,
        "closed_total_count": 0,
        "open_count": 0,
        "open_priced_count": 0,
        "open_unpriced_count": 0,
        "currency": "USDT",
        "conversion_applied": False,
        "closed_pnl_coverage": {"verified": 0, "unknown": 0, "total": 0},
    }


def _pnl_statement_is_unavailable(row: dict) -> bool:
    return bool(row.get("strategy_accounting_ambiguous"))

def _ascii_bar(pnl: float, width: int = 8) -> str:
    """Simple ASCII bar for daily PnL display."""
    bars = min(int(abs(pnl) * 200), width)  # scale: 5% = full bar
    if pnl >= 0:
        return "█" * bars + "░" * (width - bars)
    return "░" * (width - bars) + "▂" * bars

def _parse_days_arg(arg: str) -> int | None:
    """Parse '7d', '7', '30d' → int. Returns None on failure."""
    try:
        s = arg.lower().rstrip("d")
        return int(s)
    except Exception:
        return None
