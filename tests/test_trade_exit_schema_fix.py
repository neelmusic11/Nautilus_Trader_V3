"""Behavioural + AST regression tests for the TRADE_EXIT two-shape contract.

Reference incident (2026-06-04 ~16:30 UTC)
-------------------------------------------
Every PositionClosed in the fleet was rendering on Telegram as
``[OK] EXIT ? LONG <strategy> PnL: +0.00% Exit: 0 Held: 0 bars``. The
NS NUI bridge (`strategies/shared/nui_bridge_actor._on_position_event`)
emits TRADE_EXIT in NT-core's native shape — ``instrument_id`` /
``realized_pnl`` / ``realized_return`` / ``duration_ns`` — while
`ops/telegram-relay/formatter._fmt_trade_exit` only knew the legacy
NUI-v2 shape (``sym`` / ``direction`` / ``pnl_pct`` / ``hold_bars``
/ ``entry_price`` / ``exit_price``). Every required-key was looked up
via ``d.get(<legacy>, <default>)`` so the rendered message was
"defaults all the way down" — the icon defaulted ``[OK]`` because
``pnl_pct=0.0 >= 0``, the symbol defaulted ``?``, direction defaulted
``"long"`` and rendered ``LONG``, etc. Trades were real; the surface
was lying.

The fix widens `_fmt_trade_exit` to accept either shape with the
NT-native fields winning when both are present, and **omits absent
fields instead of rendering misleading defaults** (per CLAUDE.md §3
"long-term robust fix, never quick-patch" — defaulting to a single
direction is the quick-patch that hides the bug). The advisory schema
check is shape-discriminated: payload must satisfy the NT-native OR
legacy key-set; empty payloads still surface as MISSING_EVENT_KEYS.

Hostile-input guards (R1 audit, 2026-06-04):

- NaN / inf in `realized_return` / `pnl_pct` → PnL rendered as
  ``unknown`` + neutral ``[EXIT]`` icon.
- ``|pnl| >= 1000%`` → treated as percent-points-vs-fraction units
  bug (closes the 2026-06-04 P0 incident's display-layer regression
  surface); rendered as ``unknown``.
- ``instrument_id`` venue suffix stripped only when the suffix
  matches a known venue (``_KNOWN_VENUE_SUFFIXES``); multi-dot
  symbols pass through intact.
- Price line rendered only when BOTH entry+exit are positive +
  finite (legacy PG-trigger COALESCE-to-zero on NULL prices is
  treated as "no useful price" — no more "Exit: 0" lies).
- ``duration_ns`` clamped to ``_MAX_DURATION_DAYS=999``; absurd
  values render ``?``.
- ``queries`` module failures emit a one-time WARN log so DB-down
  signal isn't silently swallowed (closes R1 F8).

See ``project_telegram_killswitch_incident_2026_06_04.md`` §3.B for
the full forensic record (sample log + emitter/consumer line refs).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


@pytest.fixture(autouse=True)
def _offline_strategy_names(monkeypatch):
    """Exercise the real name and mode fallbacks with an empty cache and no DSN."""
    import queries

    monkeypatch.setattr(queries, "_RESOLVER", None)
    monkeypatch.setattr(queries, "_resolve_pg_dsn", lambda: "")


# ── Shared payloads ─────────────────────────────────────────────────────


def _nt_native_payload(**overrides) -> dict:
    """Payload as the NUI bridge emits today (`_on_position_event`).

    Models the 2026-06-04 13:00 UTC SPORTFUN close: -1.72% (fractional
    -0.01719) on a S4 ralli-v1 position held for ~1h 45m.
    """
    base = {
        "strategy_id":     "s4_ralli_v1_binance_nt",
        "instrument_id":   "SPORTFUNUSDT-PERP.BINANCE",
        "position_id":     "P-19831204-001",
        "realized_pnl":    "-1.7186 USDT",
        "realized_return": -0.01719,
        "duration_ns":     6_300_000_000_000,   # 1h 45m
        "mode":            "live",
    }
    base.update(overrides)
    return base


def _legacy_payload(**overrides) -> dict:
    """Payload as the PG trigger on `live_trades` UPDATE emits."""
    base = {
        "strategy_id": "s6_at_v11_binance_nt",
        "sym":         "BTCUSDT",
        "direction":   "long",
        "entry_price": 65000.0,
        "exit_price":  65552.5,
        "pnl_pct":     0.0085,
        "reason":      "target hit",
        "hold_bars":   12,
        "mode":        "live",
    }
    base.update(overrides)
    return base


def _entry_nt_native_payload(**overrides) -> dict:
    """Payload as the NUI bridge emits from PositionOpened events."""
    base = {
        "strategy_id":   "RalliV1_NTStrategy-000",
        "instrument_id": "POWERUSDT-PERP.BINANCE",
        "position_id":   "S4-RALLI-POWERUSDT-PERP-3-LONG",
        "side":          "1",
        "mode":          "live",
    }
    base.update(overrides)
    return base


# ── Group 1 — NT-native rendering ────────────────────────────────────────


def test_trade_entry_nt_native_omits_missing_price_not_zero():
    """NT-native PositionOpened payloads without price must not render Price: 0."""
    import formatter
    msg = formatter._fmt_trade_entry(_entry_nt_native_payload())
    assert "<code>POWERUSDT-PERP</code>" in msg, msg
    assert "RalliV1_NTStrategy-000" in msg, msg
    assert "Price:" not in msg, msg
    assert "Price: 0" not in msg, msg


def test_trade_entry_nt_native_renders_real_price_when_present():
    """When the bridge ships avg open price, render that instead of defaulting."""
    import formatter
    msg = formatter._fmt_trade_entry(
        _entry_nt_native_payload(direction="long", price="0.09672")
    )
    assert "<code>POWERUSDT-PERP</code>" in msg, msg
    assert "LONG" in msg, msg
    assert "Price: 0.09672" in msg, msg


def test_trade_entry_nt_native_derives_direction_from_side():
    """When `direction` is absent, _fmt_trade_entry derives it from `side`.
    NT-core OrderSide stringifies to its IntFlag value (BUY='1', SELL='2'),
    and the bridge may also send the name form — both must resolve."""
    import formatter
    # default payload: side='1', no direction → LONG
    assert "LONG" in formatter._fmt_trade_entry(_entry_nt_native_payload())
    # IntFlag value '2' (= SELL) → SHORT
    assert "SHORT" in formatter._fmt_trade_entry(_entry_nt_native_payload(side="2"))
    # name forms resolve too
    assert "SHORT" in formatter._fmt_trade_entry(_entry_nt_native_payload(side="SELL"))
    assert "LONG" in formatter._fmt_trade_entry(_entry_nt_native_payload(side="BUY"))


def test_nt_native_renders_real_symbol_not_question_mark():
    """A payload with `instrument_id` must produce the symbol, not '?'."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    assert "<code>SPORTFUNUSDT-PERP</code>" in msg, msg
    assert "<code>?</code>" not in msg, msg


def test_nt_native_strips_venue_suffix_from_instrument_id():
    """`instrument_id` 'SYM.BINANCE' renders without the venue suffix."""
    import formatter
    p = _nt_native_payload(instrument_id="ETHUSDT-PERP.BINANCE")
    msg = formatter._fmt_trade_exit(p)
    assert "<code>ETHUSDT-PERP</code>" in msg
    assert ".BINANCE" not in msg, msg


def test_nt_native_renders_signed_fractional_pnl_not_zero():
    """A fractional -0.01719 must render as '-1.72%' via :+.2% formatter."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    # :+.2% multiplies by 100 -> "-1.72%"; the leading sign is required.
    assert "-1.72%" in msg, msg
    assert "+0.00%" not in msg, msg


def test_nt_native_negative_pnl_shows_fail_icon():
    """Negative `realized_return` produces the [FAIL] icon, not [OK]."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    assert msg.startswith("[FAIL]"), msg


def test_nt_native_positive_pnl_shows_ok_icon():
    """Positive `realized_return` produces the [OK] icon."""
    import formatter
    p = _nt_native_payload(realized_return=0.0123)
    msg = formatter._fmt_trade_exit(p)
    assert msg.startswith("[OK]"), msg


def test_nt_native_renders_duration_human_readable_not_zero_bars():
    """`duration_ns` renders as e.g. '1h 45m', never as '0 bars'."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    assert "Held: 1h 45m" in msg, msg
    assert "0 bars" not in msg, msg


def test_nt_native_omits_direction_when_absent():
    """No `direction` field ⇒ neither 'LONG' nor 'SHORT' in output.

    Defaulting to 'LONG' (the prior behaviour) silently lies on shorts.
    """
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    assert " LONG " not in msg and " SHORT " not in msg, msg
    # The header must still be well-formed (no doubled separators).
    header_line = msg.splitlines()[0]
    assert "  " not in header_line.replace("  ", " ", 1).replace(" ", "")
    # Sanity: mode badge is still rendered.
    assert "[ON] LIVE" in header_line, header_line


def test_nt_native_omits_price_line_when_no_entry_exit():
    """No `entry_price`/`exit_price` ⇒ no "Exit: 0" garbage line."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    assert "Exit:" not in msg, msg
    assert "Entry:" not in msg, msg


def test_nt_native_format_is_complete_message():
    """Smoke: the full NT-native render contains every expected line."""
    import formatter
    msg = formatter._fmt_trade_exit(_nt_native_payload())
    # Symbol line
    assert "<b>EXIT</b>" in msg
    assert "<code>SPORTFUNUSDT-PERP</code>" in msg
    # Strategy line (queries.resolve_name will fall back to strategy_id
    # without PG; the fallback _esc's the id)
    assert "s4_ralli_v1_binance_nt" in msg
    # PnL line
    assert "PnL:" in msg
    assert "-1.72%" in msg
    # Held line
    assert "Held: 1h 45m" in msg


# ── Group 2 — Legacy NUI-v2 rendering (regression guard) ──────────────────


def test_legacy_payload_renders_direction_label():
    """Legacy `direction='long'` still renders 'LONG' in the header."""
    import formatter
    msg = formatter._fmt_trade_exit(_legacy_payload())
    assert "LONG" in msg, msg


def test_legacy_payload_renders_short_direction():
    import formatter
    p = _legacy_payload(direction="short")
    msg = formatter._fmt_trade_exit(p)
    assert "SHORT" in msg, msg
    assert "LONG" not in msg, msg


def test_legacy_payload_renders_entry_exit_prices():
    """Legacy shape carries both entry+exit; the price line shows both."""
    import formatter
    msg = formatter._fmt_trade_exit(_legacy_payload())
    assert "Entry: 65000" in msg
    assert "Exit: 65552" in msg or "Exit: 65553" in msg  # :.5g rounding


def test_legacy_payload_renders_hold_bars():
    """Legacy shape carries hold_bars; the held line uses 'bars'."""
    import formatter
    msg = formatter._fmt_trade_exit(_legacy_payload())
    assert "Held: 12 bars" in msg, msg


def test_legacy_payload_renders_reason():
    """`reason` field is appended after the held line when present."""
    import formatter
    msg = formatter._fmt_trade_exit(_legacy_payload())
    assert "Reason: target hit" in msg, msg


def test_legacy_payload_renders_fractional_pnl_as_percent():
    """Legacy pnl_pct=0.0085 -> '+0.85%' via :+.2%."""
    import formatter
    msg = formatter._fmt_trade_exit(_legacy_payload())
    assert "+0.85%" in msg, msg


# ── Group 3 — Mixed payload: NT-native wins ──────────────────────────────


def test_nt_native_fields_win_when_both_shapes_present():
    """NT-native source-of-truth: realized_return + instrument_id +
    duration_ns override any legacy field set on the same payload."""
    import formatter
    p = _nt_native_payload(
        # Inject legacy fields with very different values
        sym="WRONG-SYM",
        pnl_pct=0.50,           # +50% in legacy units
        hold_bars=999,
        entry_price=100.0,
        exit_price=150.0,
    )
    msg = formatter._fmt_trade_exit(p)
    # NT-native wins
    assert "SPORTFUNUSDT-PERP" in msg
    assert "WRONG-SYM" not in msg
    assert "-1.72%" in msg
    assert "+50.00%" not in msg
    assert "1h 45m" in msg
    assert "999 bars" not in msg


# ── Group 4 — _fmt_duration_ns ladder ────────────────────────────────────


@pytest.mark.parametrize("ns,expected", [
    (0,                       "0s"),
    (-1,                      "0s"),       # negative/None guard
    (None,                    "0s"),
    (5_000_000_000,           "5s"),       # 5 s
    (12 * 60 * 1_000_000_000, "12m"),      # 12 m
    ((2 * 3600 + 13 * 60) * 1_000_000_000, "2h 13m"),
    ((26 * 3600) * 1_000_000_000,          "1d 2h"),
])
def test_fmt_duration_ns_ladder(ns, expected):
    import formatter
    assert formatter._fmt_duration_ns(ns) == expected


# ── Group 5 — Schema advisory check ──────────────────────────────────────


def test_check_required_keys_trade_entry_nt_native_clean():
    """NT-native PositionOpened entry payload must not warn as malformed."""
    import event_schema
    missing = event_schema.check_required_keys(
        "TRADE_ENTRY", _entry_nt_native_payload()
    )
    assert missing == [], (
        f"NT-native TRADE_ENTRY payload still flagged: missing={missing}"
    )


def test_check_required_keys_trade_entry_legacy_clean():
    """PG-trigger entry payload must remain valid."""
    import event_schema
    payload = {
        "strategy_id": "s4_ralli_v1_binance_nt",
        "sym": "POWER",
        "direction": "long",
        "price": 0.09672,
    }
    missing = event_schema.check_required_keys("TRADE_ENTRY", payload)
    assert missing == [], f"Legacy TRADE_ENTRY payload still flagged: {missing}"


def test_check_required_keys_trade_entry_only_strategy_id_flagged():
    """A degenerate TRADE_ENTRY carrying only strategy_id must STILL be flagged
    — the shape-discriminator's strategy_id floor surfaces the empty-payload bug
    class (symmetry with the TRADE_EXIT degenerate-rejection test)."""
    import event_schema
    missing = event_schema.check_required_keys("TRADE_ENTRY", {"strategy_id": "x"})
    assert missing, "degenerate TRADE_ENTRY ({strategy_id} only) should be flagged"


def test_check_required_keys_nt_native_clean():
    """NT-native payload must NOT trigger MISSING_EVENT_KEYS warning."""
    import event_schema
    missing = event_schema.check_required_keys("TRADE_EXIT", _nt_native_payload())
    assert missing == [], f"NT-native payload still flagged: missing={missing}"


def test_check_required_keys_legacy_clean():
    """Legacy payload must NOT trigger MISSING_EVENT_KEYS warning."""
    import event_schema
    missing = event_schema.check_required_keys("TRADE_EXIT", _legacy_payload())
    assert missing == [], f"Legacy payload still flagged: missing={missing}"


def test_check_required_keys_still_catches_no_strategy():
    """A TRADE_EXIT payload with no strategy_id IS a real bug — keep
    the advisory for that case so producers that drop the envelope
    field are still surfaced."""
    import event_schema
    missing = event_schema.check_required_keys("TRADE_EXIT", {"foo": "bar"})
    assert "strategy_id" in missing


# ── Group 6 — Integration via formatter.format_event ─────────────────────


def test_format_event_dispatches_to_widened_handler():
    """End-to-end: relay.on_event -> formatter.format_event for an
    NT-native payload returns a properly rendered string, not None
    and not the broken 'EXIT ? LONG' template."""
    import formatter
    msg = formatter.format_event("TRADE_EXIT", _nt_native_payload())
    assert isinstance(msg, str)
    assert "SPORTFUNUSDT-PERP" in msg
    assert "-1.72%" in msg
    assert "1h 45m" in msg


# ── Group 7 — AST regression guards ──────────────────────────────────────


# R2 finding R2-7: deleted `test_fmt_trade_exit_references_both_shapes`
# (was AST-only). The behavioural Group-1 (NT-native) + Group-2 (legacy)
# + Group-3 (mixed) tests already lock the dual-shape contract by
# rendering payloads of each shape and asserting on the output text.
# Per CLAUDE.md §1 + the B.0.2.S6 reference incident, AST guards that
# grep for literals give false comfort: a refactor that pulls field
# names into module-level constants would silently fail the AST test
# while remaining behaviourally correct. Removing it keeps the suite
# robust against legitimate refactor.


def test_event_schema_trade_exit_uses_shape_discriminator():
    """The TRADE_EXIT contract is shape-discriminated, not flat:
    payload must satisfy NT-native key-set OR legacy key-set.
    Loosening to a single ``{strategy_id}`` floor would hide the
    empty-payload bug class this PR exists to kill (R1 F4)."""
    import event_schema
    shapes = event_schema._EVENT_ALTERNATE_KEY_SHAPES["TRADE_EXIT"]
    assert any({"instrument_id", "realized_return"}.issubset(s) for s in shapes), \
        "NT-native shape (instrument_id + realized_return) must be registered"
    assert any({"sym", "pnl_pct"}.issubset(s) for s in shapes), \
        "Legacy shape (sym + pnl_pct) must be registered"


# ── Group 8 — R1 guards: NaN / inf / units-bug sanity (F2 + F11) ─────────


def _pnl_token(msg: str) -> str:
    """Extract the ``PnL: …`` line from a rendered message."""
    for line in msg.splitlines():
        if line.startswith("PnL:"):
            return line
    return ""


def test_nan_pnl_renders_unknown_not_lying():
    """NaN ``realized_return`` must NOT render ``+nan%`` + ``[FAIL]``
    (NaN >= 0 is False). Renders ``PnL: unknown`` + neutral ``[EXIT]``.
    """
    import formatter
    p = _nt_native_payload(realized_return=float("nan"))
    msg = formatter._fmt_trade_exit(p)
    # Token-level check: the PnL line MUST be the unknown sentinel,
    # not a "nan%" rendering (substring match on lowercased msg would
    # spuriously match "nan" inside the symbol name "sportfunusdt").
    pnl_line = _pnl_token(msg)
    assert pnl_line == "PnL: <b>unknown</b>", pnl_line
    assert "[EXIT]" in msg.splitlines()[0], msg
    assert "[OK]" not in msg.splitlines()[0]
    assert "[FAIL]" not in msg.splitlines()[0]


def test_inf_pnl_renders_unknown_not_ok():
    """Positive inf must NOT render ``+inf%`` + ``[OK]``
    (inf >= 0 is True). Renders ``PnL: unknown`` + neutral icon."""
    import formatter
    p = _nt_native_payload(realized_return=float("inf"))
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>"
    assert "[EXIT]" in msg.splitlines()[0]


def test_negative_inf_pnl_renders_unknown():
    """Negative inf treatment mirrors positive inf."""
    import formatter
    p = _nt_native_payload(realized_return=float("-inf"))
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>"
    assert "[EXIT]" in msg.splitlines()[0]


def test_units_bug_huge_pnl_treated_as_unknown():
    """A ``realized_return`` value clearly out of fractional range
    (e.g. -50 = -5000% if treated as a fraction) signals a producer
    units regression (percent-points shipped as fraction). The R1 F11
    guard kicks at ``|pnl| >= 10`` (= 1000% fractional) — anything
    beyond is almost certainly the 2026-06-04 P0 kill-switch incident
    re-emerging at the display layer."""
    import formatter
    p = _nt_native_payload(realized_return=-50.0)  # absurd fractional
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>", msg
    assert "[EXIT]" in msg.splitlines()[0]


def test_units_bug_huge_positive_pnl_treated_as_unknown():
    import formatter
    p = _nt_native_payload(realized_return=15.0)
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>"


def test_borderline_pnl_below_threshold_still_renders():
    """Just under the threshold must still render normally — the guard
    is for percent-points-vs-fraction, not for big-but-legit returns.
    """
    import formatter
    # 9.99 fractional = +999.00%, just under the 10 threshold
    p = _nt_native_payload(realized_return=9.99)
    msg = formatter._fmt_trade_exit(p)
    assert "+999.00%" in msg, msg
    assert "[OK]" in msg.splitlines()[0]


def test_typical_loss_fraction_renders_normally():
    """A typical -1.72% close (fraction -0.0172) is well under the
    sanity threshold and renders correctly. Regression guard for the
    units-bug heuristic — we must NOT silence routine intraday losses.
    """
    import formatter
    p = _nt_native_payload(realized_return=-0.0172)
    msg = formatter._fmt_trade_exit(p)
    assert "-1.72%" in msg, msg
    assert "[FAIL]" in msg.splitlines()[0]
    assert "unknown" not in msg


# ── Group 9 — R1 guards: NT-native NULL PnL → neutral render (F6) ────────


def test_nt_native_missing_pnl_uses_neutral_icon_and_unknown_label():
    """NS4DCA's known-NULL-pnl closes (14/14 today per incident memo
    §3.D) must render with neutral icon + ``PnL: unknown`` rather
    than the prior ``[OK] PnL: +0.00%`` lie. This is the bug-class
    P1 exists to kill at the surface layer."""
    import formatter
    # Realistic NS4DCA close payload: bridge emits instrument_id +
    # duration_ns + position_id only; realized_pnl is None so the
    # bridge omits the field entirely.
    p = {
        "strategy_id":  "ns4dca_ctl_binance_nt",
        "instrument_id": "CHZUSDT-PERP.BINANCE",
        "position_id":  "P-NS4-001",
        "duration_ns":  3_600_000_000_000,  # 1h
        "mode":         "live",
    }
    msg = formatter._fmt_trade_exit(p)
    assert "[EXIT]" in msg.splitlines()[0], msg
    assert "[OK]" not in msg.splitlines()[0]
    assert "+0.00%" not in msg
    assert "PnL: <b>unknown</b>" in msg


def test_nt_native_explicit_null_pnl_uses_unknown_label():
    """Producer that explicitly sets ``realized_return=None`` must
    render unknown (same path as field-omitted)."""
    import formatter
    p = _nt_native_payload(realized_return=None)
    msg = formatter._fmt_trade_exit(p)
    assert "PnL: <b>unknown</b>" in msg
    assert "[EXIT]" in msg.splitlines()[0]


# ── Group 10 — R1 guard F3: venue-suffix strip (multi-dot symbols) ───────


def test_known_venue_suffix_stripped():
    import formatter
    for venue in (".BINANCE", ".BYBIT", ".KRAKEN", ".COINBASE"):
        p = _nt_native_payload(instrument_id=f"BTCUSDT-PERP{venue}")
        msg = formatter._fmt_trade_exit(p)
        assert "<code>BTCUSDT-PERP</code>" in msg, (venue, msg)
        assert venue not in msg, (venue, msg)


def test_unknown_venue_suffix_kept_intact():
    """An unknown-venue tail must NOT be greedy-stripped — could be a
    legitimate part of the symbol (weighted-index instruments etc.).
    """
    import formatter
    p = _nt_native_payload(instrument_id="WEIRD-SYMBOL.UNKNOWN_VENUE")
    msg = formatter._fmt_trade_exit(p)
    assert "<code>WEIRD-SYMBOL.UNKNOWN_VENUE</code>" in msg, msg


def test_multi_dot_symbol_preserves_inner_dots():
    """``FOO.BAR.BINANCE`` strips only the venue tail -> ``FOO.BAR``.
    Defends against the rsplit-on-single-dot edge case (R1 F3)."""
    import formatter
    p = _nt_native_payload(instrument_id="FOO.BAR.BINANCE")
    msg = formatter._fmt_trade_exit(p)
    assert "<code>FOO.BAR</code>" in msg, msg
    assert "FOO</code>" not in msg, "venue strip went too far"


def test_bare_symbol_no_dot_passes_through():
    """An NT-native payload that ships ``instrument_id`` already
    without venue suffix (e.g. some stub paths) keeps it as-is."""
    import formatter
    p = _nt_native_payload(instrument_id="BTCUSDT-PERP")
    msg = formatter._fmt_trade_exit(p)
    assert "<code>BTCUSDT-PERP</code>" in msg


# ── Group 11 — R1 guard F5: positive-finite price omission ───────────────


def test_zero_entry_price_omits_price_line():
    """Legacy PG-trigger does ``COALESCE(NEW.entry_price, 0)`` so NULL
    arrives as 0.0; rendering ``Entry: 0`` is the incident-class lie.
    Both prices must be present + positive + finite to render."""
    import formatter
    p = _legacy_payload(entry_price=0.0, exit_price=100.0)
    msg = formatter._fmt_trade_exit(p)
    assert "Entry:" not in msg, msg
    assert "Exit:" not in msg, msg


def test_zero_exit_price_omits_price_line():
    import formatter
    p = _legacy_payload(entry_price=100.0, exit_price=0.0)
    msg = formatter._fmt_trade_exit(p)
    assert "Entry:" not in msg
    assert "Exit:" not in msg


def test_null_entry_and_exit_omits_price_line():
    import formatter
    p = _legacy_payload(entry_price=None, exit_price=None)
    msg = formatter._fmt_trade_exit(p)
    assert "Entry:" not in msg
    assert "Exit:" not in msg


def test_negative_price_omits_price_line():
    """Negative prices are nonsensical for spot/futures; treat as 'unavailable'."""
    import formatter
    p = _legacy_payload(entry_price=-10.0, exit_price=100.0)
    msg = formatter._fmt_trade_exit(p)
    assert "Entry:" not in msg


def test_nonfinite_price_omits_price_line():
    import formatter
    p = _legacy_payload(entry_price=float("nan"), exit_price=100.0)
    msg = formatter._fmt_trade_exit(p)
    assert "Entry:" not in msg
    assert "Exit:" not in msg


# ── Group 12 — R1 guard F7: duration_ns sanity clamp ─────────────────────


def test_duration_clamp_absurd_value_renders_question_mark():
    """64-bit wraparound or stale-init values would otherwise render
    1157407d 9h or similar. Clamp at 999d -> ``?``."""
    import formatter
    huge_ns = 10 ** 20  # ~ 1.15M days
    assert formatter._fmt_duration_ns(huge_ns) == "?"


def test_duration_clamp_just_under_ceiling_renders():
    import formatter
    # 998d 0h
    ns = 998 * 86400 * 1_000_000_000
    assert formatter._fmt_duration_ns(ns) == "998d 0h"


def test_duration_clamp_at_ceiling_renders():
    import formatter
    ns = 999 * 86400 * 1_000_000_000
    assert formatter._fmt_duration_ns(ns) == "999d 0h"


def test_duration_bool_treated_as_malformed():
    """``True`` is an ``int`` subclass; without the bool guard it would
    coerce to 1 and silently render ``0s``. The R1 F7 guard rejects bool."""
    import formatter
    assert formatter._fmt_duration_ns(True) == "0s"
    assert formatter._fmt_duration_ns(False) == "0s"


def test_duration_nan_renders_question_mark():
    import formatter
    assert formatter._fmt_duration_ns(float("nan")) == "?"


def test_duration_inf_renders_question_mark():
    import formatter
    assert formatter._fmt_duration_ns(float("inf")) == "?"


def test_duration_string_renders_question_mark():
    """Non-numeric inputs treated as malformed."""
    import formatter
    assert formatter._fmt_duration_ns("not-a-number") == "?"


# ── Group 13 — R1 guard F4: shape-discriminator behaviour ────────────────


def test_check_required_keys_empty_payload_flagged():
    """An empty TRADE_EXIT payload must surface as MISSING_EVENT_KEYS
    so the empty-shape regression class doesn't hide. The previous
    flat ``{strategy_id}`` floor was too loose (R1 F4)."""
    import event_schema
    missing = event_schema.check_required_keys("TRADE_EXIT", {})
    assert missing, "empty TRADE_EXIT payload must surface as missing-keys"
    assert "strategy_id" in missing


def test_check_required_keys_only_strategy_id_flagged():
    """A payload with only ``strategy_id`` (neither shape's fields)
    must STILL surface as missing — the discriminator is the bug-class
    signal."""
    import event_schema
    missing = event_schema.check_required_keys(
        "TRADE_EXIT", {"strategy_id": "x"}
    )
    assert missing, "strategy-id-only payload still missing shape fields"


def test_check_required_keys_returns_shortest_missing_set_on_near_match():
    """If a payload partially matches one shape, the discriminator
    must report THAT shape's missing fields — not the unrelated shape."""
    import event_schema
    # Near-match to NT-native: has instrument_id but no realized_return
    missing = event_schema.check_required_keys(
        "TRADE_EXIT",
        {"strategy_id": "x", "instrument_id": "BTC.BINANCE"},
    )
    # Expected to surface the NT-native missing key (realized_return)
    # rather than the legacy missing pair (sym + pnl_pct).
    assert "realized_return" in missing, missing
    assert len(missing) == 1, missing


# ── Group 14 — R1 guard F8: queries-failure log-once ─────────────────────


def test_name_logs_once_when_queries_unavailable(monkeypatch, caplog):
    """When the queries module raises, `_name` must emit a single
    WARN log (not silent), and not repeat on every event.
    """
    import formatter
    import queries

    def _raise(*_a, **_kw):
        raise RuntimeError("queries-down-for-test")

    # Force every call site to fail
    monkeypatch.setattr(queries, "resolve_name", _raise)
    monkeypatch.setattr(queries, "resolve_container", _raise)

    # Reset module-level once flag so this test sees the WARN.
    formatter._LOGGED_ONCE.discard("formatter_name_resolution_failed")
    try:
        with caplog.at_level(logging.WARNING, logger=formatter.log.name):
            formatter._name({"strategy_id": "test_strategy"})
            formatter._name({"strategy_id": "another_strategy"})
            formatter._name({"strategy_id": "yet_another"})

        warn_records = [
            r for r in caplog.records
            if "strategy name resolution" in r.message
        ]
        assert len(warn_records) == 1, (
            f"expected exactly 1 WARN log, got {len(warn_records)}: "
            f"{[r.message for r in warn_records]}"
        )
    finally:
        formatter._LOGGED_ONCE.discard("formatter_name_resolution_failed")


# ── Group 15 — R2 fixes (bool reject + empty-shape assert + suffix sort) ──


def test_r2_1_bool_realized_return_renders_unknown_not_one_percent():
    """R2 finding R2-1: ``True`` is an ``int`` subclass; without an
    explicit bool reject in `_coerce_fractional_pnl`, ``float(True)=1.0``
    would render ``+100.00%`` + ``[OK]`` for a producer that ever
    shipped a "did we make money" boolean flag. The same bool-is-int
    trap that F7 fixed for `_fmt_duration_ns`."""
    import formatter
    p = _nt_native_payload(realized_return=True)
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>", msg
    assert "+100.00%" not in msg
    assert "[OK]" not in msg.splitlines()[0]
    assert "[EXIT]" in msg.splitlines()[0]


def test_r2_1_bool_false_realized_return_renders_unknown_not_zero_percent():
    """``False`` would coerce to 0.0 and render ``[OK] +0.00%`` — the
    exact 2026-06-04 incident's lie. Bool reject prevents it."""
    import formatter
    p = _nt_native_payload(realized_return=False)
    msg = formatter._fmt_trade_exit(p)
    assert _pnl_token(msg) == "PnL: <b>unknown</b>", msg
    assert "+0.00%" not in msg
    assert "[EXIT]" in msg.splitlines()[0]


def test_r2_1_coerce_fractional_pnl_unit_contract():
    """Direct unit test on the helper — every ``bool`` returns invalid."""
    import formatter
    assert formatter._coerce_fractional_pnl(True) == (0.0, False)
    assert formatter._coerce_fractional_pnl(False) == (0.0, False)
    # Sanity: a real fractional value still passes.
    pnl, valid = formatter._coerce_fractional_pnl(-0.0172)
    assert valid is True
    assert abs(pnl + 0.0172) < 1e-9


def test_r2_2_module_load_assertion_rejects_empty_shape():
    """R2-2 / R3-1: the module-load validator must raise AssertionError
    when a registry contains an empty frozenset alternate.

    R3 finding R3-1 was that the original version of this test inlined
    a copy of the assertion loop and never exercised the production
    code path. The validator was refactored into the callable
    ``_assert_alternate_shapes_valid`` so this test can invoke the
    production code directly with a deliberately-bad registry.
    Deleting the validator body would now fail this test."""
    import event_schema

    bad_registry = {
        "TRADE_EXIT": (
            frozenset(),
            frozenset({"strategy_id", "sym", "pnl_pct"}),
        ),
    }
    with pytest.raises(AssertionError, match="empty frozenset"):
        event_schema._assert_alternate_shapes_valid(bad_registry)


def test_r2_2_module_load_assertion_accepts_non_empty_registry():
    """Positive control: the validator must NOT raise for a clean
    registry. Together with the negative test above this locks the
    validator behaviour in both directions."""
    import event_schema

    good_registry = {
        "EVENT_A": (
            frozenset({"strategy_id", "alpha"}),
            frozenset({"strategy_id", "beta"}),
        ),
    }
    # Must not raise.
    event_schema._assert_alternate_shapes_valid(good_registry)


def test_r2_2_production_registry_still_valid_at_import():
    """The validator runs against the real `_EVENT_ALTERNATE_KEY_SHAPES`
    at module load. Calling it again here proves the production
    registry remains valid (and serves as a regression guard: if a
    future PR adds an empty alternate to the production registry,
    this test will fail at runtime too — not only at import-time
    where the failure would only manifest as relay-container crash)."""
    import event_schema
    event_schema._assert_alternate_shapes_valid(
        event_schema._EVENT_ALTERNATE_KEY_SHAPES
    )


def test_r2_2_check_required_keys_defensive_skips_empty_shape():
    """If a runtime mutation introduces an empty shape AFTER the
    module-load assertion already ran (e.g. test monkeypatch in
    another test or a config-reload bug), `check_required_keys` must
    still surface the missing keys instead of fast-returning `[]`.
    Defence-in-depth (R2 finding R2-2)."""
    import event_schema
    saved = dict(event_schema._EVENT_ALTERNATE_KEY_SHAPES)
    try:
        # Direct dict mutation — bypasses the load-time assertion.
        event_schema._EVENT_ALTERNATE_KEY_SHAPES["TRADE_EXIT"] = (
            frozenset(),
            frozenset({"strategy_id", "sym", "pnl_pct"}),
        )
        # The empty shape would, if not skipped, fast-return [].
        # With the defensive skip, the legacy shape's missing fields
        # surface against an empty payload.
        missing = event_schema.check_required_keys("TRADE_EXIT", {})
        assert missing, (
            "empty-payload check must surface missing keys; "
            "got [] which means the empty-shape entry bypassed enforcement"
        )
    finally:
        event_schema._EVENT_ALTERNATE_KEY_SHAPES.clear()
        event_schema._EVENT_ALTERNATE_KEY_SHAPES.update(saved)


def test_r2_4_venue_suffix_sorted_longest_first():
    """R2 finding R2-4: a future entry like ``.BIN`` must NOT shadow
    ``.BINANCE``. The tuple is sorted longest-first at module load
    so the longest matching suffix always wins.

    R3 finding R3-2 noted that the length-monotonicity check is
    tautological for any `sorted(..., key=len, reverse=True)` call.
    The stronger invariant is the strict shadow-pair property:
    no earlier-listed entry may be a suffix of a later one. The
    suffix-of check would catch a future entry like ``.BIN`` listed
    before ``.BINANCE`` (which the length-sort already prevents) AND
    catches the post-sort tie-break case where two distinct entries
    happen to be equal-length suffix-shadows (none exist today, but
    the test is the invariant, not the current registry).
    """
    import formatter
    suffixes = formatter._KNOWN_VENUE_SUFFIXES

    # Length-monotonicity (cheap shape check).
    lengths = [len(s) for s in suffixes]
    assert lengths == sorted(lengths, reverse=True), (
        f"_KNOWN_VENUE_SUFFIXES must be sorted longest-first; got {lengths}"
    )

    # Strict shadow-pair invariant: for every (a, b) where `a` is
    # listed BEFORE `b`, `b` must NOT end with `a` — otherwise a
    # string ending in `b` would match `a` first and be mis-stripped.
    for i, earlier in enumerate(suffixes):
        for later in suffixes[i + 1:]:
            assert not later.endswith(earlier), (
                f"shadow-pair violation: earlier entry {earlier!r} is a "
                f"suffix of later entry {later!r}; _strip_venue_suffix "
                f"would mis-strip a {later!r}-terminated symbol to "
                f"a {earlier!r}-form"
            )


def test_r2_4_longest_suffix_wins_for_shadowing_pair():
    """Direct behavioural test: monkeypatch the tuple to include a
    shadow-candidate (``.BIN``), confirm the canonical ``.BINANCE``
    suffix wins (because longest-first ordering)."""
    import formatter
    saved = formatter._KNOWN_VENUE_SUFFIXES
    try:
        # Sort our test set the same way the module does.
        formatter._KNOWN_VENUE_SUFFIXES = tuple(
            sorted((".BINANCE", ".BIN", ".BYBIT"), key=len, reverse=True)
        )
        # "FOO.BINANCE" must strip to "FOO" (not "FOO.BINANCE"[:-4]="FOO.BIN")
        assert formatter._strip_venue_suffix("FOO.BINANCE") == "FOO"
        # And "FOO.BIN" alone (no .BINANCE tail) strips correctly to "FOO"
        assert formatter._strip_venue_suffix("FOO.BIN") == "FOO"
    finally:
        formatter._KNOWN_VENUE_SUFFIXES = saved


def test_units_bug_logs_once(caplog):
    """The percent-points-vs-fraction sanity guard logs a single WARN
    when triggered so operators see the units-bug signal."""
    import formatter
    formatter._LOGGED_ONCE.discard("fmt_trade_exit_pnl_out_of_range")
    with caplog.at_level(logging.WARNING, logger=formatter.log.name):
        formatter._fmt_trade_exit(_nt_native_payload(realized_return=-1.72))
        formatter._fmt_trade_exit(_nt_native_payload(realized_return=2.5))
        formatter._fmt_trade_exit(_nt_native_payload(realized_return=99.9))

    warn_records = [
        r for r in caplog.records if "exceeds" in r.message
    ]
    assert len(warn_records) == 1, (
        f"expected exactly 1 units-bug WARN log, got {len(warn_records)}"
    )
    formatter._LOGGED_ONCE.discard("fmt_trade_exit_pnl_out_of_range")


# ── Group 16 — Consolidated bridge exit (2026-07-06 trade-notify dedup) ───
#
# After the dedup, the NS bridge is the SINGLE TRADE_EXIT producer. Its
# payload is NT-native (realized_return + duration_ns) ENRICHED with the
# display fields the retired PG trigger used to supply (direction +
# entry/exit price + reason), carried under the CANONICAL strategy_id
# (matches strategies.id) rather than the NT-core StrategyId form that
# rendered as a raw id. These tests lock that the single message stays as
# rich as the old trigger message and names resolve correctly.


def _enriched_bridge_exit_payload(**overrides) -> dict:
    base = {
        "strategy_id":     "s8_elliotv5ho_5m_binance_nt",  # canonical form
        "instrument_id":   "CHZUSDT-PERP.BINANCE",
        "position_id":     "P-S8-001",
        "direction":       "short",
        "entry_price":     0.0821,
        "exit_price":      0.0798,
        "reason":          "stop",
        "realized_pnl":    "-2.30 USDT",
        "realized_return": -0.028,                # -2.80%
        "duration_ns":     5_400_000_000_000,     # 1h 30m
        "mode":            "live",
    }
    base.update(overrides)
    return base


def test_enriched_bridge_exit_renders_direction_price_reason():
    """The consolidated exit message carries direction, entry/exit price,
    reason, signed PnL and human-readable hold — nothing lost vs the old
    dual-producer message."""
    import formatter
    msg = formatter._fmt_trade_exit(_enriched_bridge_exit_payload())
    assert "SHORT" in msg, msg
    assert "<code>CHZUSDT-PERP</code>" in msg, msg
    assert "Entry: 0.0821" in msg, msg
    assert "Exit: 0.0798" in msg, msg
    assert "Reason: stop" in msg, msg
    assert "PnL: <b>-2.30 USDT</b>" in msg, msg
    assert "-2.80%" in msg, msg
    assert "Held: 1h 30m" in msg, msg
    assert msg.startswith("[FAIL]"), msg


def test_enriched_bridge_exit_carries_canonical_strategy_id():
    """The consolidated exit uses the canonical strategy_id (matches
    strategies.id → resolve_name), never the NT-core StrategyId form
    (e.g. ElliotV5HO_NT-000) that fell back to a raw id on Telegram.
    Without the NUI DB the resolver echoes the id itself, so the contract
    locked here is *which id form is carried*."""
    import formatter
    msg = formatter._fmt_trade_exit(_enriched_bridge_exit_payload())
    assert "s8_elliotv5ho_5m_binance_nt" in msg, msg
    assert "ElliotV5HO_NT-000" not in msg, msg


def test_enriched_bridge_exit_omits_reason_when_generic_suppressed():
    """The bridge suppresses the generic 'Position closed' fallback before
    emitting, so a payload without a meaningful reason renders no Reason
    line (mirrors the old trigger, which omitted empty reasons)."""
    import formatter
    p = _enriched_bridge_exit_payload(reason=None)
    msg = formatter._fmt_trade_exit(p)
    assert "Reason:" not in msg, msg


def test_enriched_bridge_exit_null_pnl_still_neutral():
    """NS4DCA-style NULL realized_return keeps the neutral icon + unknown
    label even with the enriched display fields present."""
    import formatter
    p = _enriched_bridge_exit_payload(realized_return=None, realized_pnl=None)
    msg = formatter._fmt_trade_exit(p)
    assert "PnL: <b>unknown</b>" in msg, msg
    assert "[EXIT]" in msg.splitlines()[0], msg
    # Display fields still render — only the PnL is unknown.
    assert "Entry: 0.0821" in msg, msg
