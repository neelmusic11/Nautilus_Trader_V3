"""
formatter.py — Business-level HTML message templates for Telegram alerts.

All messages use Telegram's HTML parse_mode. Bold = <b>...</b>,
monospace = <code>...</code>. No Markdown to avoid escaping issues.

Design principles:
  - Lead with strategy display name, not container/ID
  - Business language: "went offline" not "container exited"
  - Progressive disclosure: critical info first, technical detail hidden
  - All strategy_ids resolved via StrategyNameResolver from NUI DB
  - Omit absent / degenerate fields rather than rendering misleading
    defaults (the 2026-06-04 incident-class rule — see
    `project_telegram_killswitch_incident_2026_06_04.md` §3.B)

Event types handled:
  ONLINE / OFFLINE / UNHEALTHY / RESTART
  TRADE_ENTRY / TRADE_EXIT
  CIRCUIT_BREAKER
  MONTH_PLAN
  ERROR / WARNING / CALIBRATION_FAILED
  STALE_DATA / CONTAINER_CPU / CONTAINER_MEM
  REGIME_CHANGE / SOFTWARE_SL_ARMED / SOFTWARE_SL_TRIGGER
  Recovery events (*_RECOVERED)
  KILL_SWITCH_TRIGGERED / DAILY_SUMMARY
"""
from __future__ import annotations

import html
import logging
import math
from typing import Any

log = logging.getLogger(__name__)


# ── Known venue suffixes for NT-core instrument-id stripping ─────────────────
# Used by `_fmt_trade_exit` when shipping NT-native payloads whose
# `instrument_id` is the fully-qualified NT-core form ("SYM.BINANCE").
# Only strip when the suffix is a known venue — instrument symbols may
# legitimately contain dots (some weighted-index instruments).
#
# **Sorted longest-first** at module load (R2 finding R2-4): if a future
# entry shadows a longer one (e.g. ".BIN" before ".BINANCE"), the
# longest-matching-suffix discipline keeps the canonical form correct
# regardless of insertion order in the tuple below.
_KNOWN_VENUE_SUFFIXES: tuple[str, ...] = tuple(sorted((
    ".BINANCE",
    ".BINANCE_US",
    ".BYBIT",
    ".COINBASE",
    ".KRAKEN",
    ".OKX",
    ".SIMULATED",
    ".BACKTEST",
), key=len, reverse=True))


def _strip_venue_suffix(instrument_id_str: str) -> str:
    """Strip a known venue suffix from an NT-core instrument id.

    "SPORTFUNUSDT-PERP.BINANCE" -> "SPORTFUNUSDT-PERP".
    Multi-dot symbols ("FOO.BAR.BINANCE") strip only the venue tail
    -> "FOO.BAR". Unknown suffix is left intact rather than greedy-
    stripping (would corrupt index-style symbols). Walks the
    `_KNOWN_VENUE_SUFFIXES` tuple longest-first so a hypothetical
    short prefix (".BIN") would never shadow its longer canonical
    form (".BINANCE").
    """
    for suffix in _KNOWN_VENUE_SUFFIXES:
        if instrument_id_str.endswith(suffix):
            return instrument_id_str[: -len(suffix)]
    return instrument_id_str


# Module-level once-flags for noisy fallbacks (don't repeat WARN every event)
_LOGGED_ONCE: set[str] = set()


def _log_once(key: str, message: str) -> None:
    """Emit a WARN log the first time we hit `key`; silent thereafter."""
    if key in _LOGGED_ONCE:
        return
    _LOGGED_ONCE.add(key)
    log.warning(message)


def _esc(s: Any) -> str:
    """HTML-escape any value."""
    return html.escape(str(s))


def _suggest(action: str) -> str:
    """Append a suggestion line to a notification."""
    return f"\n\n<i>Suggested: {html.escape(action)}</i>"


# ── Mode → display-badge mapping ──────────────────────────────────────────────
# Single source of truth for how strategy `mode` values are rendered in user-
# facing messages. The NUI DB stores raw runtime values ("dry", "live", "demo")
# and we collapse them to display badges here at the presentation boundary —
# nowhere else.
#
#   DEMO is the Nautilus runtime's label for paper-trading / dry-run; it is
#   NOT a stale-heartbeat signal. [STALE] is reserved for genuinely unknown /
#   missing mode values (e.g. a strategy registered without setting mode).
_MODE_BADGES: dict[str, str] = {
    "LIVE": "[ON] LIVE",
    "DRY":  "[DRY]",
    "DEMO": "[DRY]",
}


def mode_badge(mode: str | None) -> str:
    """Return the display badge for a strategy mode string (case-insensitive).

    Unknown / missing modes render as ``[STALE]``.
    """
    return _MODE_BADGES.get((mode or "").upper(), "[STALE]")


def _badge(dry_run: bool) -> str:
    return "[DRY]" if dry_run else "[ON] LIVE"


def _name(d: dict) -> str:
    """Resolve strategy display name from event data.

    When the `queries` module / NUI DB is unavailable, falls back to
    the raw strategy_id and logs a one-time WARN so operators see the
    DB-down signal (instead of silently rendering bare ids forever).
    """
    try:
        from queries import resolve_container, resolve_name
        sid = d.get("strategy_id", "")
        container = d.get("container", "")
        if sid:
            return _esc(resolve_name(sid))
        if container:
            return _esc(resolve_container(container, sid))
    except Exception as exc:
        _log_once(
            "formatter_name_resolution_failed",
            f"[formatter] strategy name resolution via queries module failed: "
            f"{type(exc).__name__}: {exc} — falling back to raw strategy_id; "
            f"messages will show bare ids until the NUI DB is reachable.",
        )
    return _esc(d.get("strategy_id", d.get("container", "?")))


def _mode_str(d: dict) -> str:
    """Return mode badge string for an event dict.

    Prefers the explicit ``mode`` field if present; falls back to the
    ``dry_run`` boolean; finally queries NUI DB for the strategy's mode
    (trigger-sourced events from live_trades don't carry mode/dry_run).
    On DB failure, emits a one-time WARN and omits the badge.
    """
    raw_mode = d.get("mode")
    if raw_mode:
        return mode_badge(raw_mode)
    if "dry_run" in d:
        return _badge(d["dry_run"])
    # Trigger-sourced events lack mode/dry_run — look up from NUI DB
    sid = d.get("strategy_id", "")
    if sid:
        try:
            from queries import get_strategy_mode
            looked_up = get_strategy_mode(sid)
            if looked_up:
                return mode_badge(looked_up)
        except Exception as exc:
            _log_once(
                "formatter_mode_lookup_failed",
                f"[formatter] strategy mode lookup via queries module failed: "
                f"{type(exc).__name__}: {exc} — omitting mode badge.",
            )
    return ""  # omit badge rather than show misleading [STALE]


_ERROR_TRANSLATIONS: list[tuple[tuple[str, ...], tuple[str, ...], str]] = [
    # (exc_type keywords, detail keywords, human-readable message)
    (("connection",), ("timeout",), "Exchange connection lost — will auto-reconnect"),
    (("calibration",), ("calibration",), "Monthly calibration issue — using previous plan"),
    ((), ("insufficient", "balance"), "Insufficient margin for trade"),
    ((), ("rejected",), "Exchange rejected the order"),
    ((), ("rate limit", "429"), "Exchange rate limit hit — will retry"),
]


def _translate_error(exc_type: str, detail: str) -> str:
    """Translate technical exceptions to business language."""
    exc_lower = exc_type.lower()
    detail_lower = detail.lower()
    for exc_keys, detail_keys, message in _ERROR_TRANSLATIONS:
        if any(k in exc_lower for k in exc_keys) or any(k in detail_lower for k in detail_keys):
            return message
    return _esc(detail[:300]) if detail else "Unknown error"


def format_event(event_type: str, data: dict[str, Any]) -> str | None:
    """
    Return a formatted HTML message string for the given event_type + data dict.
    Returns None if the event type is unrecognised (relay should skip it).
    """
    fn = _FORMATTERS.get(event_type)
    if fn is None:
        return None
    try:
        return fn(data)
    except Exception as exc:
        log.warning(f"[formatter] Format error for {event_type!r} ({type(exc).__name__}: {exc})")
        return (
            f"[WARN] <b>RELAY FORMAT ERROR</b>\n"
            f"Event: <code>{_esc(event_type)}</code>\n"
            f"Data: <code>{_esc(str(data)[:400])}</code>"
        )


# ── Individual formatters ──────────────────────────────────────────────────────

def _fmt_online(d: dict) -> str:
    name  = _name(d)
    mode  = _mode_str(d)
    eq    = d.get("equity")
    if eq in (None, 0, 0.0):
        # Docker-sourced ONLINE events lack equity; enrich from NUI equity_snapshots.
        try:
            from queries import get_nui_equity
            sid = d.get("strategy_id", "")
            if sid:
                nui = get_nui_equity().get(sid)
                if nui:
                    eq = nui
        except Exception:
            pass
    eq = eq if eq is not None else 0.0
    pos   = d.get("open_positions", 0)
    regime = _esc(d.get("regime", "?"))
    return (
        f"[ON] <b>{name}</b> is online\n"
        f"Mode: {mode}   Equity: ${eq:,.2f}\n"
        f"Open positions: {pos}   Regime: State {regime}"
    )


def _fmt_offline(d: dict) -> str:
    name   = _name(d)
    mode   = _mode_str(d)
    reason = _esc(d.get("reason", "process exit"))
    exit_code = d.get("exit_code")
    suffix = ""
    if exit_code not in (None, "0", 0):
        suffix = f"\n Exit code: {_esc(exit_code)}"
    return (
        f"[OFF] <b>{name}</b> went offline\n"
        f"Mode: {mode}   Reason: {reason}{suffix}"
    )


def _fmt_unhealthy(d: dict) -> str:
    name = _name(d)
    return (
        f"[DEGR] <b>{name}</b> may have stalled\n"
        f"Bar processing stopped — check /logs for details"
        + _suggest(f"/logs then /restart {d.get('strategy_id', '')}")
    )


def _fmt_restart(d: dict) -> str:
    name  = _name(d)
    count = d.get("restart_count", "?")
    return (
        f"<b>{name}</b> restarted (attempt #{count})\n"
        f"Investigating cause — check /logs"
    )


def _fmt_trade_entry(d: dict) -> str:
    name  = _name(d)
    instrument_id = d.get("instrument_id")
    if instrument_id:
        raw_sym = _strip_venue_suffix(str(instrument_id))
    else:
        raw_sym = str(d.get("sym") or "?")   # `or` so a present-but-null sym → "?", not "None"
    sym = _esc(raw_sym)

    direction = d.get("direction")
    if direction is None:
        side = str(d.get("side", "")).upper()
        if side in {"SELL", "2"}:
            direction = "short"
        elif side in {"BUY", "1"}:
            direction = "long"
    direction = str(direction or "").lower()
    price = _coerce_useful_price(d.get("price", d.get("avg_px_open")))
    stop = _coerce_useful_price(d.get("stop"))
    try:
        weight = float(d.get("weight", 0.0) or 0.0)
    except (TypeError, ValueError):
        weight = 0.0
    regime = _esc(d.get("regime", "?"))
    mode  = _mode_str(d)

    dir_icon = "SHORT" if direction == "short" else "LONG" if direction == "long" else "ENTRY"
    lines = [
        f"{dir_icon}  <code>{sym}</code>  {mode}",
        f"<b>{name}</b>",
    ]
    if stop is not None and price is not None:
        stop_pct = abs(price - stop) / price * 100
        lines.append(
            f"Price: {price:.5g}\n"
            f"Stop: {stop:.5g} ({stop_pct:.1f}% away) Weight: {weight:.3f}   Regime: {regime}"
        )
    elif price is not None:
        lines.append(f"Price: {price:.5g}")
    return "\n".join(lines)


# Caps + guards for `_fmt_duration_ns` and the fractional-PnL sanity check.
# `_MAX_DURATION_DAYS` clamps NT-core `duration_ns` values that would
# otherwise render absurd (e.g. a 64-bit-wraparound stale init → ~106k years).
# `_MAX_FRACTIONAL_PNL` (=1000% on stake) is the upper bound for what a
# legitimate single-trade close can reasonably represent; anything beyond
# is almost certainly a units bug like the 2026-06-04 P0 kill-switch
# incident, where a percent-point value was misread as a fraction.
_MAX_DURATION_DAYS: int = 999
_MAX_FRACTIONAL_PNL: float = 10.0


def _fmt_duration_ns(ns: Any) -> str:
    """Render a nanosecond duration in operator-readable form.

    Output ladder: '5s' / '12m' / '2h 13m' / '1d 4h'. Used by
    `_fmt_trade_exit` when the producer ships `duration_ns` (the NT-core
    `PositionClosed.duration_ns` shape used by `nui_bridge_actor`).
    Clamps to `_MAX_DURATION_DAYS` so a stale-init wraparound renders
    `"?"` instead of `"1157407d 9h"`. `bool` is explicitly excluded —
    `True` would coerce through `int()` to `1` (=1ns) and silently
    render `"0s"`; the bool case is treated as malformed.
    """
    # bool is a subclass of int in Python — reject before the int coercion
    # so True/False don't silently coerce to 1/0 ns.
    if ns is None or isinstance(ns, bool):
        return "0s"
    try:
        if isinstance(ns, float) and not math.isfinite(ns):
            return "?"
        ns_int = int(ns)
    except (TypeError, ValueError):
        return "?"
    if ns_int <= 0:
        return "0s"
    total_seconds = ns_int // 1_000_000_000
    days, rem = divmod(total_seconds, 86400)
    if days > _MAX_DURATION_DAYS:
        return "?"
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


def _coerce_useful_price(v: Any) -> float | None:
    """Return a positive finite float for a price field, else None.

    Used by `_fmt_trade_exit` to distinguish "price unavailable" from
    "price genuinely zero". The PG trigger writes
    ``COALESCE(NEW.entry_price, 0)`` on legacy payloads — a NULL price
    arrives as 0.0 and previously rendered ``Exit: 0`` (the incident
    class). Treating 0 as "unavailable" omits the misleading line.
    """
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f <= 0:
        return None
    return f


def _coerce_fractional_pnl(raw: Any) -> tuple[float, bool]:
    """Return (pnl_pct, valid) for a TRADE_EXIT fractional return.

    Valid only when the value is finite AND ``|value| < _MAX_FRACTIONAL_PNL``
    (1000% on stake). A producer regression that shipped percent-points
    here (e.g. ``-1.72`` for -1.72%) would otherwise re-create the
    2026-06-04 P0 kill-switch units incident at the display layer.

    Rejects ``bool`` explicitly (R2 finding R2-1) — Python's bool-is-int
    trap would otherwise let ``True`` / ``False`` coerce through
    ``float()`` and render as ``+100.00%`` / ``+0.00%`` with a
    confident ``[OK]`` icon if a producer ever shipped a "did we make
    money" flag instead of the fractional value. This mirrors the
    same guard `_fmt_duration_ns` uses (R1 finding F7).
    """
    if raw is None:
        return (0.0, False)
    # bool subclasses int; reject before the float coercion so True/False
    # don't render as definite percentages.
    if isinstance(raw, bool):
        return (0.0, False)
    try:
        pnl = float(raw)
    except (TypeError, ValueError):
        return (0.0, False)
    if not math.isfinite(pnl):
        return (0.0, False)
    if abs(pnl) >= _MAX_FRACTIONAL_PNL:
        _log_once(
            "fmt_trade_exit_pnl_out_of_range",
            f"[formatter] TRADE_EXIT realized_return / pnl_pct value "
            f"{pnl!r} exceeds ±{_MAX_FRACTIONAL_PNL} — almost certainly a "
            f"percent-points vs fraction units bug (see 2026-06-04 P0 "
            f"kill-switch incident). Rendering as 'unknown' to avoid "
            f"falsified Telegram surface.",
        )
        return (0.0, False)
    return (pnl, True)


def _coerce_realized_pnl_text(raw: Any) -> str | None:
    """Return escaped realized-PnL text when the producer sent a useful value."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in ("none", "nan"):
        return None
    return _esc(text)


def _fmt_trade_exit(d: dict) -> str:
    """Format a TRADE_EXIT event for either of the two payload shapes.

    Two TRADE_EXIT producers ship into ``relay.on_event``:

    - **NT-native** (NUI bridge ``_on_position_event`` ➜ `_pg_notify`):
      ``instrument_id`` / ``realized_pnl`` / ``realized_return`` /
      ``duration_ns``. The bridge mirrors NT-core's `PositionClosed`
      event shape; no ``direction`` or ``entry/exit_price`` are emitted.
    - **Legacy NUI-v2** (PG trigger on ``live_trades`` UPDATE,
      backtester replay): ``sym`` / ``direction`` / ``entry_price`` /
      ``exit_price`` / ``pnl_pct`` / ``hold_bars`` / ``reason``.

    Both are valid TRADE_EXIT payloads. When both are present the
    NT-native fields win (the bridge is the production source of
    truth). Fields that are genuinely absent — including
    ``realized_return``/``pnl_pct`` themselves (NS4DCA's known-NULL
    closes today) — render as **omitted tokens** rather than
    misleading defaults. The 2026-06-04 incident's
    ``[OK] EXIT ? LONG EXTERNAL PnL: +0.00%`` garbage line came from
    defaulting ``direction='long'`` / ``pnl_pct=0.0`` /
    ``exit_price=0.0`` for an NT-native payload that had none of
    them. See ``project_telegram_killswitch_incident_2026_06_04.md``
    §3.B.

    Hostile-input guards applied (R1 audit, 2026-06-04):

    - NaN / inf in `realized_return` / `pnl_pct` → PnL rendered
      as ``unknown`` + neutral icon (NaN >= 0 is False, inf >= 0 is
      True, both would lie via the icon).
    - `|pnl_pct| >= 1000%` → treated as percent-points-vs-fraction
      units bug; PnL rendered as ``unknown``.
    - `instrument_id` venue suffix stripped only when it matches a
      known venue (`_KNOWN_VENUE_SUFFIXES`); multi-dot symbols and
      bare-symbol forms pass through intact.
    - Price line rendered only when BOTH `entry_price` and
      `exit_price` are positive finite (legacy `COALESCE(_, 0)` →
      0 arrives as "no useful price").
    - `duration_ns` clamped to `_MAX_DURATION_DAYS`; absurd values
      render ``?``.

    Unit contract is FRACTIONAL: both ``realized_return`` (NT-native,
    a Python float) and ``pnl_pct`` (legacy, written by `PgTradeWriter`
    + the PG trigger) are fractions on stake (-0.0172 for -1.72%);
    rendered with ``:+.2%`` (Python ``%`` formatter ×100 for display).
    Locked by `event_schema.TradeExitEvent` docstring + the
    `pg_live_trades` unit tests (NT-V3 #53).
    """
    name = _name(d)
    mode = _mode_str(d)

    # ── Symbol: NT-native instrument_id strips known-venue suffix ──────
    instrument_id = d.get("instrument_id")
    if instrument_id:
        raw_sym = _strip_venue_suffix(str(instrument_id))
    else:
        raw_sym = str(d.get("sym") or "?")   # `or` so a present-but-null sym → "?", not "None"
    sym = _esc(raw_sym)

    # ── Fractional PnL: prefer realized_return, fall back to pnl_pct ──
    # The "no useful PnL" case (NS4DCA's NULL-pnl closes today, and
    # any future payload that doesn't ship either field) is honored:
    # we render `PnL: unknown` with a neutral icon instead of the
    # incident-class `[OK] PnL: +0.00%` lie.
    pnl_raw = d.get("realized_return")
    if pnl_raw is None:
        pnl_raw = d.get("pnl_pct")
    pnl_pct, pnl_valid = _coerce_fractional_pnl(pnl_raw)

    # ── Held duration: NT-native ns wins; legacy bars fallback ────────
    duration_ns = d.get("duration_ns")
    if duration_ns is not None:
        held_label = _fmt_duration_ns(duration_ns)
    else:
        hold_bars = d.get("hold_bars", 0)
        try:
            hold_bars_int = int(hold_bars) if hold_bars is not None else 0
        except (TypeError, ValueError):
            hold_bars_int = 0
        held_label = f"{hold_bars_int} bars" if hold_bars_int > 0 else "?"

    # ── Direction: legacy-only field. Omit when NT-native (bridge
    # does not populate this; defaulting to "LONG" lies on shorts). ──
    direction = d.get("direction")
    if direction == "long":
        dir_label = "LONG"
    elif direction == "short":
        dir_label = "SHORT"
    else:
        dir_label = ""

    # ── Prices: legacy-only fields. Treat None AND zero as "missing":
    # the PG trigger does `COALESCE(NEW.entry_price, 0)`, so NULL prices
    # land as 0.0 in the payload and the prior code rendered "Exit: 0".
    # Render the price line ONLY when both are positive + finite. ──
    entry_price = _coerce_useful_price(d.get("entry_price"))
    exit_price  = _coerce_useful_price(d.get("exit_price"))
    if entry_price is not None and exit_price is not None:
        price_part = f"   Entry: {entry_price:.5g} → Exit: {exit_price:.5g}"
    else:
        price_part = ""

    # `or ""` (matching _fmt_instrument_alert / _fmt_reconciliation_alert):
    # a producer may send an explicit reason=None (key present, value null).
    # The old PG trigger always coalesced to '', so this never surfaced; the
    # consolidated bridge exit sends None when there is no meaningful reason.
    # Without the guard, None would render the misleading "Reason: None" line
    # — the same no-default discipline the rest of this formatter enforces.
    reason = _esc(d.get("reason") or "")
    reason_part = f"   Reason: {reason}" if reason else ""

    # Icon: neutral when PnL unknown; sign-driven otherwise.
    if not pnl_valid:
        icon = "[EXIT]"
        pnl_line = "PnL: <b>unknown</b>"
    else:
        icon = "[OK]" if pnl_pct >= 0 else "[FAIL]"
        realized_text = _coerce_realized_pnl_text(d.get("realized_pnl"))
        if realized_text:
            pnl_line = f"PnL: <b>{realized_text}</b> ({pnl_pct:+.2%})"
        else:
            pnl_line = f"PnL: <b>{pnl_pct:+.2%}</b>"

    # Join header tokens with double-space, dropping empty ones so the
    # line doesn't carry "  " padding around an omitted dir_label.
    header_tokens = [
        f"{icon} <b>EXIT</b> <code>{sym}</code>",
        dir_label,
        mode,
    ]
    header = "  ".join(t for t in header_tokens if t)

    return (
        f"{header}\n"
        f"<b>{name}</b>\n"
        f"{pnl_line}{price_part}\n"
        f"Held: {held_label}{reason_part}"
    )


def _fmt_circuit_breaker(d: dict) -> str:
    name   = _name(d)
    dd_pct = d.get("drawdown_pct")
    equity = d.get("equity", 0.0)
    try:
        dd_value = float(dd_pct)
    except (TypeError, ValueError):
        dd_value = float("nan")
    dd_label = f"{dd_value:.1%}" if math.isfinite(dd_value) else "Unavailable"
    return (
        f"[ALERT] <b>{name}: ENTRIES HALTED</b>\n"
        f"Drawdown: <b>{dd_label}</b> Equity: ${equity:,.2f}\n"
        f"New entries blocked. Stops active on open positions."
        + _suggest("/positions then /diagnose")
    )


def _fmt_circuit_breaker_recovered(d: dict) -> str:
    name   = _name(d)
    equity = d.get("equity", 0.0)
    return (
        f"[OK] <b>{name}: ENTRIES RESUMED</b>\n"
        f"Peak equity: ${equity:,.2f}\n"
        f"Circuit breaker cleared — new entries allowed."
    )


def _fmt_risk_state_change(d: dict) -> str:
    name = _name(d)
    new_state = _esc(str(d.get("new_state", d.get("state", "UNKNOWN"))).upper())
    old_state = _esc(str(d.get("old_state", d.get("from_state", "UNKNOWN"))).upper())
    reason = _esc(d.get("reason", ""))
    icon = "[OK]" if new_state == "ACTIVE" else ("[WARN]" if new_state == "REDUCING" else "[ALERT]")
    msg = (
        f"{icon} <b>{name}: RISK STATE CHANGED</b>\n"
        f"{old_state} → <b>{new_state}</b>"
    )
    if reason:
        msg += f"\nReason: {reason[:240]}"
    return msg


def _fmt_margin_warning(d: dict) -> str:
    name    = _name(d)
    pct     = d.get("margin_pct", 0.0)
    used    = d.get("margin_used", 0.0)
    balance = d.get("balance_total", 0.0)
    return (
        f"[WARN] <b>{name}: MARGIN {pct:.0f}%</b>\n"
        f"Used: ${used:,.2f}  Balance: ${balance:,.2f}\n"
        f"Approaching liquidation zone. Monitor closely."
    )


def _fmt_margin_critical(d: dict) -> str:
    name    = _name(d)
    pct     = d.get("margin_pct", 0.0)
    used    = d.get("margin_used", 0.0)
    balance = d.get("balance_total", 0.0)
    return (
        f"[ALERT] <b>{name}: MARGIN {pct:.0f}% — CRITICAL</b>\n"
        f"Used: ${used:,.2f}  Balance: ${balance:,.2f}\n"
        f"Immediate action required — risk of liquidation."
        + _suggest("/positions then reduce exposure")
    )


def _fmt_margin_recovered(d: dict) -> str:
    name = _name(d)
    pct  = d.get("margin_pct", 0.0)
    return (
        f"[OK] <b>{name}: MARGIN {pct:.0f}%</b>\n"
        f"Margin utilization returned to safe levels."
    )


def _fmt_month_plan(d: dict) -> str:
    name       = _name(d)
    month_key  = _esc(d.get("month_key", "?"))
    regime     = _esc(d.get("regime", "?"))
    n_long     = d.get("n_long", 0)
    n_short    = d.get("n_short", 0)
    long_mult  = d.get("long_mult", 1.0)
    short_mult = d.get("short_mult", 1.0)
    regime_icons = {"A": "", "B": "[STALE]", "C": "[DEGR]", "D": "[OFF]"}
    icon = regime_icons.get(str(regime), "[ ]")
    return (
        f"{icon} <b>NEW MONTH</b>  {month_key}\n"
        f"<b>{name}</b>\n"
        f"Regime: State {regime}   "
        f"Long x{long_mult:.2f}  Short x{short_mult:.2f}\n"
        f"Universe: {n_long}L / {n_short}S"
    )


def _fmt_error(d: dict) -> str:
    name     = _name(d)
    exc_type = d.get("exc_type", "")
    detail   = d.get("detail", "")[:400]
    msg = _translate_error(exc_type, detail)
    return f"[WARN] <b>{name}</b>\n{msg}" + _suggest(f"/logs {d.get('strategy_id', '')}")


def _fmt_warning(d: dict) -> str:
    name   = _name(d)
    detail = _esc(d.get("detail", "")[:400])
    return f"[WARN] <b>{name}</b>\n{detail}"


def _fmt_calibration_failed(d: dict) -> str:
    name      = _name(d)
    month_key = _esc(d.get("month_key", "?"))
    n_retries = d.get("n_retries", 0)
    return (
        f"[WARN] <b>{name}: Calibration failed</b> ({month_key})\n"
        f"Retries: {n_retries}. Using previous plan — no new entries this month."
    )


def _fmt_stale_data(d: dict) -> str:
    db_type = _esc(d.get("db_type", "data"))
    age_h   = d.get("age_hours", 0.0)
    threshold_h = d.get("threshold_hours", 3.0)
    return (
        f"<b>Data pipeline delayed</b> — {db_type}\n"
        f"Last update: <b>{age_h:.1f}h ago</b> (threshold: {threshold_h:.0f}h)\n"
        f"Signals may be stale."
        + _suggest("/restart data-updater")
    )


def _fmt_container_cpu(d: dict) -> str:
    name    = _name(d)
    cpu_pct = d.get("cpu_pct", 0.0)
    sid     = d.get("strategy_id", "")
    return (
        f"[WARN] <b>{name}: High resource usage</b>\n"
        f"CPU: <b>{cpu_pct:.1f}%</b> — calibration may be running"
        + _suggest(f"/restart {sid}" if cpu_pct > 95 else "wait for calibration to finish")
    )


def _fmt_container_mem(d: dict) -> str:
    name      = _name(d)
    mem_mb    = d.get("mem_mb", 0.0)
    mem_limit = d.get("mem_limit_mb", 0.0)
    mem_pct   = d.get("mem_pct", 0.0)
    sid       = d.get("strategy_id", "")
    return (
        f"[WARN] <b>{name}: Memory pressure</b>\n"
        f"{mem_mb:.0f} MB / {mem_limit:.0f} MB (<b>{mem_pct:.1f}%</b>)\n"
        f"Risk of automatic restart"
        + _suggest(f"/restart {sid}")
    )


def _fmt_stale_data_recovered(d: dict) -> str:
    db_type = _esc(d.get("db_type", "data"))
    return (
        f"[OK] <b>Data pipeline healthy</b> — {db_type}\n"
        f"Fresh data received"
    )


def _fmt_container_cpu_recovered(d: dict) -> str:
    name    = _name(d)
    cpu_pct = d.get("cpu_pct", 0.0)
    return f"[OK] <b>{name}</b>: CPU normal ({cpu_pct:.1f}%)"


def _fmt_container_mem_recovered(d: dict) -> str:
    name    = _name(d)
    mem_pct = d.get("mem_pct", 0.0)
    return f"[OK] <b>{name}</b>: Memory normal ({mem_pct:.1f}%)"


def _fmt_unhealthy_recovered(d: dict) -> str:
    name = _name(d)
    return f"[OK] <b>{name}</b>: Healthy — bar processing resumed"


def _fmt_kill_switch_triggered(d: dict) -> str:
    name     = _name(d)
    reason   = _esc(d.get("reason", "threshold breach"))
    cooldown = d.get("cooldown_s", 3600)
    mins     = cooldown // 60
    return (
        f"[ALERT] <b>KILL-SWITCH THRESHOLD — {name}</b>\n"
        f"Reason: {reason}\n"
        f"No systemwide trading command was executed automatically.\n"
        f"Cooldown: {mins} min. Confirm explicitly with /pause_all or /kill_all; "
        f"use /resume &lt;name&gt; or confirmed /resume_all after review."
        + _suggest("/diagnose then review /pnl 1")
    )


def _fmt_daily_summary(d: dict) -> str:
    return _esc(d.get("body", "Daily summary (no content)"))


def _fmt_regime_change(d: dict) -> str:
    name      = _name(d)
    old_state = _esc(d.get("old_state", "?"))
    new_state = _esc(d.get("new_state", "?"))
    trigger   = _esc(d.get("trigger", ""))
    mode      = _mode_str(d)
    regime_icons = {"A": "", "B": "[STALE]", "C": "[DEGR]", "D": "[OFF]"}
    icon = regime_icons.get(str(d.get("new_state", "")), "")
    suffix = f"\nTrigger: {trigger}" if trigger else ""
    return (
        f"{icon} <b>{name}: Regime Change</b>  {mode}\n"
        f"State {old_state} → <b>State {new_state}</b>{suffix}"
    )


def _fmt_software_sl_armed(d: dict) -> str:
    name     = _name(d)
    sym      = _esc(d.get("sym", "?"))
    sl_price = d.get("sl_price", 0.0)
    side     = _esc(d.get("side", "?"))
    mode     = _mode_str(d)
    return (
        f"[WARN] <b>{name}: Software SL armed</b>  {mode}\n"
        f"Exchange SL rejected — fallback active\n"
        f"{sym} {side.upper()}  SL at ${sl_price:,.4f}"
    )


def _fmt_software_sl_trigger(d: dict) -> str:
    name          = _name(d)
    sym           = _esc(d.get("sym", "?"))
    trigger_price = d.get("trigger_price", 0.0)
    sl_price      = d.get("sl_price", 0.0)
    mode          = _mode_str(d)
    return (
        f"[ALERT] <b>{name}: Software SL triggered</b>  {mode}\n"
        f"{sym}  Close ${trigger_price:,.4f} ≤ SL ${sl_price:,.4f}\n"
        f"Market exit submitted"
    )


# ── Tier 1 formatters (order rejections — blocks trading) ─────────────────────
# Apple-style: lead with what happened, show real data, explain impact simply.

def _fmt_margin_insufficient(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", ""))
    code = d.get("code", 0)
    sym_line = f"\nSymbol: <code>{sym}</code>" if sym else ""
    return (
        f"<b>{name}</b>\n"
        f"Order rejected — not enough margin.{sym_line}\n"
        f"Binance code {code}\n\n"
        f"No new trades can open until margin is available."
    )


def _fmt_reduce_only_rejected(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", ""))
    code = d.get("code", 0)
    sym_line = f"\nSymbol: <code>{sym}</code>" if sym else ""
    return (
        f"<b>{name}</b>\n"
        f"Order rejected — reduce-only constraint.{sym_line}\n"
        f"Binance code {code}\n\n"
        f"The exchange only allows orders that reduce your position."
    )


def _fmt_order_submit_rate_dropped(d: dict) -> str:
    # Phase I (I-1): a protective/exit ("safety") order was dropped LOCALLY by the
    # RiskEngine order-submit throttle and never reached the venue → the position
    # may be unprotected. Operator-actionable and safety-critical.
    name = _name(d)
    sym  = _esc(d.get("sym", ""))
    sym_line = f"\nSymbol: <code>{sym}</code>" if sym else ""
    return (
        f"<b>{name} — SAFETY ORDER DROPPED</b>\n"
        f"A protective/exit order was dropped locally by the order-submit rate "
        f"limiter and never reached the exchange.{sym_line}\n\n"
        f"⚠️ The position may be unprotected — check it and re-arm its stop or "
        f"close it if needed."
    )


def _fmt_risk_limit_exceeded(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", ""))
    code = d.get("code", 0)
    sym_line = f"\nSymbol: <code>{sym}</code>" if sym else ""
    return (
        f"<b>{name}</b>\n"
        f"Order rejected — risk limit exceeded.{sym_line}\n"
        f"Binance code {code}\n\n"
        f"Position size is at the exchange maximum for this symbol."
    )


def _fmt_max_open_orders(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", ""))
    code = d.get("code", 0)
    sym_line = f"\nSymbol: <code>{sym}</code>" if sym else ""
    return (
        f"<b>{name}</b>\n"
        f"Order rejected — too many open orders.{sym_line}\n"
        f"Binance code {code}\n\n"
        f"Cancel existing orders or wait for fills before placing new ones."
    )


# ── Tier 2 formatters (operator-actionable — degraded condition) ──────────────

def _fmt_rate_limit_hit(d: dict) -> str:
    name = _name(d)
    code = d.get("code", 0)
    return (
        f"<b>{name}</b>\n"
        f"Binance rate limit reached (code {code}).\n\n"
        f"Request speed will slow down automatically. "
        f"If this repeats, reduce poll frequency."
    )


def _fmt_clock_drift(d: dict) -> str:
    name = _name(d)
    code = d.get("code", 0)
    return (
        f"<b>{name}</b>\n"
        f"System clock is out of sync (code {code}).\n\n"
        f"Check NTP sync on the server: <code>timedatectl status</code>"
    )


def _fmt_instrument_filter(d: dict) -> str:
    name    = _name(d)
    sym     = _esc(d.get("sym", "?"))
    code    = d.get("code", 0)
    summary = _esc(d.get("summary", ""))
    return (
        f"<b>{name}</b>\n"
        f"Order rejected — exchange filter violation.\n"
        f"Symbol: <code>{sym}</code>  Binance code {code}\n"
        f"{summary}"
    )


def _fmt_symbol_delisted(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", "?"))
    code = d.get("code", 0)
    return (
        f"<b>{name}</b>\n"
        f"<code>{sym}</code> is no longer available for trading (code {code}).\n\n"
        f"Remove this symbol from the universe. "
        f"No further orders will be accepted."
    )


def _fmt_stop_would_trigger(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", "?"))
    code = d.get("code", 0)
    return (
        f"<b>{name}</b>\n"
        f"Stop order on <code>{sym}</code> would trigger immediately (code {code}).\n\n"
        f"Price moved past the stop level before it reached the exchange. "
        f"The strategy will re-evaluate on the next bar."
    )


def _fmt_unable_to_fill(d: dict) -> str:
    name = _name(d)
    sym  = _esc(d.get("sym", "?"))
    code = d.get("code", 0)
    return (
        f"<b>{name}</b>\n"
        f"Order on <code>{sym}</code> couldn't be filled (code {code}).\n\n"
        f"Not enough liquidity at this price. "
        f"The order was cancelled — no position change."
    )


def _fmt_instrument_alert(d: dict) -> str:
    name = _name(d)
    instrument_id = _esc(d.get("instrument_id", d.get("sym", "?")))
    action = _esc(d.get("action", "UNKNOWN"))
    reason = _esc(d.get("reason", "") or "")
    trading = d.get("is_trading")
    quoting = d.get("is_quoting")
    status = []
    if trading is not None:
        status.append(f"trading={bool(trading)}")
    if quoting is not None:
        status.append(f"quoting={bool(quoting)}")
    status_line = f"\nStatus: <code>{_esc(', '.join(status))}</code>" if status else ""
    reason_line = f"\nReason: {reason}" if reason else ""
    return (
        f"[ALERT] <b>{name}: Instrument {action}</b>\n"
        f"Instrument: <code>{instrument_id}</code>{status_line}{reason_line}\n\n"
        f"Verify open orders and position exposure before submitting new orders."
    )


def _fmt_reconciliation_alert(d: dict) -> str:
    name = _name(d)
    symbol = _esc(d.get("symbol", d.get("instrument_id", "?")))
    action = _esc(d.get("action_type", d.get("event_type", "RECONCILIATION")))
    severity = _esc(d.get("severity", "TIER_1"))
    direction = _esc(d.get("direction", "") or "")
    reason = _esc(d.get("reason", "") or "")
    direction_line = f"\nDirection: <code>{direction}</code>" if direction else ""
    reason_line = f"\nReason: {reason}" if reason else ""
    return (
        f"[ALERT] <b>{name}: Reconciliation {action}</b>\n"
        f"Symbol: <code>{symbol}</code>{direction_line}\n"
        f"Severity: <code>{severity}</code>{reason_line}\n\n"
        f"Review Binance venue truth, NT cache, and PG live_trades before manual action."
    )


def _fmt_ws_health(d: dict) -> str:
    name = _name(d)
    component_id = _esc(d.get("component_id", "?"))
    component_type = _esc(d.get("component_type", ""))
    status = _esc(d.get("status", "unknown"))
    severity = _esc(d.get("severity", "INFO"))
    reconnecting_for = int(d.get("reconnecting_for_secs", 0) or 0)
    reconnect_count = int(d.get("reconnect_count_window", 0) or 0)
    window_secs = int(d.get("window_secs", 300) or 300)

    return (
        f"[ALERT] <b>{name}: WS Health {status}</b>\n"
        f"Component: <code>{component_id}</code> {_esc(component_type)}\n"
        f"Severity: <code>{severity}</code>\n"
        f"Reconnecting: <code>{reconnecting_for}s</code>\n"
        f"Reconnects in window: <code>{reconnect_count}/{window_secs}s</code>\n\n"
        "Investigate adapter/network stability if this repeats."
    )


# ── Diagnostic formatter (for /diagnose command) ─────────────────────────────

def _fmt_uptime(hours: float) -> str:
    """Human-readable uptime from hours."""
    if hours < 1:
        return f"{hours * 60:.0f}m"
    if hours < 24:
        return f"{hours:.1f}h"
    days = int(hours // 24)
    rem_h = hours % 24
    return f"{days}d {rem_h:.0f}h"


def format_diagnostic(diag: dict) -> str:
    """Format system diagnostic dict into Telegram HTML."""
    containers = diag.get("containers", [])
    warnings = diag.get("warnings", [])

    if not containers:
        return "<b>System Diagnostic</b>\n\nNo monitored containers found."

    lines = ["<b>System Diagnostic</b>\n"]
    for c in containers:
        name = _esc(c["name"])
        health = c.get("health", "?")
        uptime = _fmt_uptime(c.get("uptime_h", 0.0))
        restarts = c.get("restart_count", 0)

        health_icon = "[OK]" if health == "healthy" else "[DEGR]" if health == "unhealthy" else "[ ]"
        restart_part = f"  restarts: {restarts}" if restarts > 0 else ""
        lines.append(f"  {health_icon} <code>{name}</code>  {uptime}{restart_part}")

    if warnings:
        lines.append(f"\n<b>Warnings ({len(warnings)})</b>")
        for w in warnings[:10]:
            lines.append(f"  [WARN] {_esc(w)}")
        if not warnings:
            lines.append("  None")
        lines.append("")
        lines.append(_suggest("/logs <name> to investigate, /restart <name> to recover").strip())
    else:
        lines.append("\nAll systems nominal.")

    return "\n".join(lines)


# ── Operator commands (item 47-A in CUTOVER_PORT_LOG.md) ─────────────────────
# Emitted from PG trigger trg_nui_audit_log_notify on cmd_executed:* rows so
# the operator gets confirmation of every command they issue (success AND
# failure — failures previously vanished silently).

_CMD_LABEL = {
    "force_exit":     "Force exit",
    "modify_stop":    "Modify stop",
    "reduce_position": "Reduce position",
    "resubmit_order": "Retry failed entry",
    "cancel_order":   "Cancel order",
    "reload_trade":   "Reload trade",
    "pause":          "Pause entries",
    "resume":         "Resume entries",
    "reset_halt":     "Reset halt",
    "set_risk_state": "Set risk state",
    "reconcile_now":  "Reconcile now",
    "add_lock":       "Add pair lock",
    "delete_lock":    "Delete pair lock",
    "reload_config":  "Reload config",
    "recon_adopt":    "Adopt unmanaged position",
}


def _fmt_operator_command(d: dict) -> str:
    sid     = str(d.get("strategy_id") or "?")
    action  = str(d.get("action") or "?")
    result  = str(d.get("result") or "?").lower()
    detail  = (d.get("detail") or "").strip()
    actor   = (d.get("actor") or d.get("source") or "operator").strip() or "operator"
    label   = _CMD_LABEL.get(action, action)
    icon    = "[OK]" if result == "success" else "[FAIL]" if result == "failed" else "[..]"
    head    = f"{icon} <b>{_esc(label)}</b> · <code>{_esc(sid)}</code>"
    body    = []
    if actor and actor != "operator":
        body.append(f"  by: <code>{_esc(actor)}</code>")
    body.append(f"  result: <b>{_esc(result.upper())}</b>")
    if detail:
        body.append(f"  detail: {_esc(detail[:300])}")
    return head + "\n" + "\n".join(body)


# ── Dispatcher map ─────────────────────────────────────────────────────────────

_FORMATTERS: dict[str, Any] = {
    "OPERATOR_COMMAND":    _fmt_operator_command,
    "ONLINE":              _fmt_online,
    "OFFLINE":             _fmt_offline,
    "UNHEALTHY":           _fmt_unhealthy,
    "RESTART":             _fmt_restart,
    "TRADE_ENTRY":         _fmt_trade_entry,
    "TRADE_EXIT":          _fmt_trade_exit,
    "CIRCUIT_BREAKER":     _fmt_circuit_breaker,
    "CIRCUIT_BREAKER_RECOVERED": _fmt_circuit_breaker_recovered,
    "RISK_STATE_CHANGE":   _fmt_risk_state_change,
    "MARGIN_WARNING":          _fmt_margin_warning,
    "MARGIN_CRITICAL":         _fmt_margin_critical,
    "MARGIN_RECOVERED":        _fmt_margin_recovered,
    "MONTH_PLAN":          _fmt_month_plan,
    "ERROR":               _fmt_error,
    "WARNING":             _fmt_warning,
    "CALIBRATION_FAILED":  _fmt_calibration_failed,
    "STALE_DATA":           _fmt_stale_data,
    "CONTAINER_CPU":        _fmt_container_cpu,
    "CONTAINER_MEM":        _fmt_container_mem,
    "REGIME_CHANGE":           _fmt_regime_change,
    "SOFTWARE_SL_ARMED":       _fmt_software_sl_armed,
    "SOFTWARE_SL_TRIGGER":     _fmt_software_sl_trigger,
    "STALE_DATA_RECOVERED":    _fmt_stale_data_recovered,
    "CONTAINER_CPU_RECOVERED": _fmt_container_cpu_recovered,
    "CONTAINER_MEM_RECOVERED": _fmt_container_mem_recovered,
    "UNHEALTHY_RECOVERED":     _fmt_unhealthy_recovered,
    "KILL_SWITCH_TRIGGERED":   _fmt_kill_switch_triggered,
    "DAILY_SUMMARY":           _fmt_daily_summary,
    # ── Tier 1: order rejections (blocks trading) ────────────────────────────
    "MARGIN_INSUFFICIENT":     _fmt_margin_insufficient,
    "REDUCE_ONLY_REJECTED":    _fmt_reduce_only_rejected,
    "ORDER_SUBMIT_RATE_DROPPED": _fmt_order_submit_rate_dropped,
    "RISK_LIMIT_EXCEEDED":     _fmt_risk_limit_exceeded,
    "MAX_OPEN_ORDERS":         _fmt_max_open_orders,
    # ── Tier 2: operator-actionable ──────────────────────────────────────────
    "RATE_LIMIT_HIT":          _fmt_rate_limit_hit,
    "CLOCK_DRIFT":             _fmt_clock_drift,
    "INSTRUMENT_FILTER":       _fmt_instrument_filter,
    "SYMBOL_DELISTED":         _fmt_symbol_delisted,
    "STOP_WOULD_TRIGGER":      _fmt_stop_would_trigger,
    "UNABLE_TO_FILL":          _fmt_unable_to_fill,
    "INSTRUMENT_ALERT":        _fmt_instrument_alert,
    "RECONCILIATION_ALERT":    _fmt_reconciliation_alert,
    "WS_HEALTH":               _fmt_ws_health,
}
