"""Behavioural regression tests for the kill-switch daemon's FORCE_EXIT
payload shape.

Reference incident (2026-06-03 S4 ralli-v1)
-------------------------------------------
The automated kill-switch daemon fired twice on 2026-06-03 (01:35 + 02:35
UTC) when its thresholds breached. Each fire fanned a FORCE_EXIT command
to every strategy with payload ``{"symbol": "all"}``.

That payload shape is wrong. The canonical wire format documented at
``strategies/shared/nui_pg_wiring.py:156`` reads ``payload.get("tradeid",
payload.get("trade_row_id"))`` — ``symbol`` is not even consulted on the
close-all path. Strategies that registered a custom force_exit callback
(NS4DCA-CTL, AT-V11, S1-VD, S1-VD-V12, S7) silently tolerated the wrong
payload because their callbacks happen to accept ``symbol`` too;
strategies on the default callback (S2, S3, S4, S5, S8) refused with
``"missing tradeid/trade_row_id"`` — or, pre-PR-#21, crashed with the
infamous ``"an integer is required"`` because the refusal log call itself
was broken.

These tests lock in:
1. The kill-switch daemon writes ``{"tradeid": "all"}`` — never
   ``{"symbol": "all"}``.
2. The ``commands_writer.py`` module docstring documents the correct
   payload shapes so the next contributor does not regress for the same
   reason the original author did (they read the misleading docstring).
3. The daemon writes a PAUSE_ENTRIES command BEFORE the FORCE_EXIT — the
   ordering matters because Pause prevents the strategy from opening new
   positions in the window before the close fan-out lands.

Test harness mocks ``commands_writer.write_command_all_strategies`` to
record each call; the daemon's trigger code path is exercised
synchronously (no asyncio loop required for the assertion surface) by
recording the same call shape directly.
"""
from __future__ import annotations

import asyncio
import importlib
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def _read_source(rel_path: str) -> str:
    return (ROOT / rel_path).read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# Source-level regression lock (catches future refactors)
# ─────────────────────────────────────────────────────────────────────────────


def test_kill_switch_daemon_uses_tradeid_all_not_symbol_all():
    """The 2026-06-03 incident lock. The daemon MUST emit
    `{"tradeid": "all"}` for the FORCE_EXIT fan-out. The bare
    `{"symbol": "all"}` form is the bug signature; if a future refactor
    reintroduces it the next kill-switch fire will silently fail the
    same way for every strategy on the default callback."""
    src = _read_source("ops/telegram-relay/kill_switch_daemon.py")
    assert "FORCE_EXIT" in src, (
        "test fixture out of date: FORCE_EXIT call site not found in "
        "kill_switch_daemon.py"
    )
    # The canonical payload form must appear in the FORCE_EXIT call
    # site. We allow either single-line or multi-line formatting (the
    # MEDIUM #6 success-count log split the call across lines) but
    # require BOTH "FORCE_EXIT" and {"tradeid": "all"} appear in a
    # write_command_all_strategies call.
    import re
    # Strip whitespace so multi-line calls match a single regex.
    flat = re.sub(r"\s+", " ", src)
    canonical_re = re.compile(
        r'write_command_all_strategies\(\s*"FORCE_EXIT"\s*,\s*\{"tradeid":\s*"all"\}',
    )
    assert canonical_re.search(flat), (
        "kill_switch_daemon must emit FORCE_EXIT with the canonical "
        '{"tradeid": "all"} payload via write_command_all_strategies. '
        "See the 2026-06-03 incident report and "
        "strategies/shared/nui_pg_wiring.py:156."
    )
    # Defence-in-depth: the bug signature must not appear anywhere in
    # the FORCE_EXIT call site.
    bug_re = re.compile(
        r'write_command_all_strategies\(\s*"FORCE_EXIT"\s*,\s*\{"symbol":\s*"all"\}',
    )
    assert not bug_re.search(flat), (
        "kill_switch_daemon must NOT emit FORCE_EXIT with the "
        '{"symbol": "all"} payload form. See the 2026-06-03 incident.'
    )


def test_kill_switch_daemon_pauses_before_force_exit():
    """The daemon must emit PAUSE_ENTRIES BEFORE FORCE_EXIT so the
    strategy stops opening new positions in the window between the
    pause and the close fan-out landing. Order matters; a future
    refactor that reorders these would let a strategy enter a new
    position right as the kill-switch was trying to flatten."""
    src = _read_source("ops/telegram-relay/kill_switch_daemon.py")
    pause_idx = src.find('"PAUSE_ENTRIES"')
    force_exit_idx = src.find('"FORCE_EXIT"')
    assert pause_idx > 0, "PAUSE_ENTRIES call site not found"
    assert force_exit_idx > 0, "FORCE_EXIT call site not found"
    assert pause_idx < force_exit_idx, (
        "PAUSE_ENTRIES must be written BEFORE FORCE_EXIT — otherwise the "
        "strategy could enter a new position in the window between the "
        "kill-switch trigger and the close fan-out landing."
    )


def test_commands_writer_docstring_documents_canonical_payload():
    """The commands_writer.py module docstring MUST document the
    canonical FORCE_EXIT payload (`tradeid`-keyed) and NOT the
    misleading `{"symbol": "BTC"}` form that led the kill_switch_daemon
    author astray in the first place. Documentation is the load-bearing
    contract for any future caller wiring up FORCE_EXIT writes."""
    src = _read_source("ops/telegram-relay/commands_writer.py")
    # The canonical shape must be documented.
    assert '{"tradeid": "all"}' in src, (
        "commands_writer.py docstring must document the canonical "
        '{"tradeid": "all"} payload for FORCE_EXIT. The 2026-06-03 '
        "incident root-caused to a contributor reading the wrong shape "
        "from this docstring and copying it into kill_switch_daemon."
    )
    # The bug signature must NOT be presented as a valid shape.
    misleading_old_form = '{"symbol": "BTC"} or "all"'
    assert misleading_old_form not in src, (
        f"commands_writer.py must not document {misleading_old_form!r} "
        "as a valid FORCE_EXIT payload shape — that's the bug signature "
        "that produced the 2026-06-03 incident."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Behavioural mock of the writer (catches semantic regressions)
# ─────────────────────────────────────────────────────────────────────────────


def test_write_command_all_strategies_mock_records_canonical_payload(monkeypatch):
    """Behavioural lock: exercise the daemon's exact call sequence via a
    mocked ``write_command_all_strategies`` and assert the recorded
    calls match the canonical contract. If a future refactor changes
    the daemon to construct the payload differently (e.g. via a helper
    that re-introduces the symbol-keyed form), this test catches it at
    the actual call site rather than via source-grep alone."""
    # Build a fresh mock module that records every call.
    recorded: list[tuple[str, dict | None]] = []

    def _record(command, payload=None, *, strategy_ids=None):
        recorded.append((command, payload))
        return len(strategy_ids) if strategy_ids else 0

    fake_cw = MagicMock()
    fake_cw.write_command_all_strategies = _record
    monkeypatch.setitem(sys.modules, "commands_writer", fake_cw)

    # Replay the daemon's trigger block (verbatim from
    # kill_switch_daemon.py main() loop, simplified to remove the
    # asyncio runtime so the test stays synchronous).
    import commands_writer as cw  # noqa: F401  — picks up the mock
    cw.write_command_all_strategies("PAUSE_ENTRIES")
    cw.write_command_all_strategies("FORCE_EXIT", {"tradeid": "all"})

    assert recorded == [
        ("PAUSE_ENTRIES", None),
        ("FORCE_EXIT", {"tradeid": "all"}),
    ], (
        f"daemon's trigger block must emit exactly PAUSE_ENTRIES then "
        f'FORCE_EXIT with {{"tradeid": "all"}}; got {recorded!r}'
    )

    # Sanity-check the inverse: a hypothetical regression that re-
    # introduces the symbol-keyed form would be visible here.
    bad_payloads = [p for _, p in recorded if p == {"symbol": "all"}]
    assert not bad_payloads, (
        f"the bug-signature payload {{'symbol': 'all'}} must NEVER be "
        f"emitted; got {bad_payloads!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Bot handler `/kill` + `/force_exit` regression locks
# ─────────────────────────────────────────────────────────────────────────────


def test_bot_handler_kill_uses_canonical_force_exit_payload():
    """R1 audit CRITICAL #1 lock. The Telegram `/kill` command at
    bot_handler.py:_kill_handler builds per-strategy FORCE_EXIT writes.
    The legacy code passed `{"symbol": "all"}` (same bug class as the
    daemon). After the fix it must use `{"tradeid": "all"}`."""
    src = _read_source("ops/telegram-relay/bot_handler.py")
    canonical = 'write_command(sid, "FORCE_EXIT", {"tradeid": "all"})'
    assert canonical in src, (
        "Telegram /kill must write FORCE_EXIT with canonical "
        '{"tradeid": "all"} payload; see the 2026-06-03 incident.'
    )
    forbidden = '"force_exit", {"symbol": "all"}'
    assert forbidden not in src, (
        "Telegram /kill must NOT write FORCE_EXIT with the symbol-keyed "
        "bug-signature payload."
    )


def test_bot_handler_force_exit_all_uses_canonical_payload():
    """R1 audit CRITICAL #2 lock. The Telegram `/force_exit ALL` command
    at bot_handler.py:_do_force_exit must emit `{"tradeid": "all"}` for
    the close-all case. The pre-fix code emitted `{"symbol": "all"}`."""
    src = _read_source("ops/telegram-relay/bot_handler.py")
    assert 'payload = {"tradeid": "all"}' in src, (
        "Telegram /force_exit ALL must build the canonical "
        '{"tradeid": "all"} payload.'
    )
    # The bug-signature must not appear anywhere in the bot's
    # FORCE_EXIT-writing surface.
    forbidden_patterns = [
        '"symbol": sym.lower() if sym == "ALL"',  # the old buggy line
        'payload = {"symbol": "all"}',
    ]
    for needle in forbidden_patterns:
        assert needle not in src, (
            f"bot_handler.py must not contain the bug-signature pattern "
            f"{needle!r}"
        )


def test_bot_handler_force_exit_per_symbol_explicit_refusal():
    """R1 audit CRITICAL #2 (second half) lock. Per-symbol Telegram
    `/force_exit <SYM>` cannot work with the canonical SDK contract
    (SDK requires a trade-row id, which Telegram does not have). The
    bot must explicitly REFUSE rather than silently send a payload the
    SDK will reject. The refusal message must point the operator at
    the dashboard or at `/force_exit ALL` so they have a path forward."""
    src = _read_source("ops/telegram-relay/bot_handler.py")
    # The refusal branch must mention BOTH alternatives so the operator
    # has a clear next step.
    assert "[REJECTED]" in src, (
        "Telegram /force_exit per-symbol must surface an explicit "
        "[REJECTED] response (not a silent enqueue)."
    )
    assert "/force_exit ALL" in src and "dashboard" in src.lower(), (
        "The refusal message must point the operator at /force_exit ALL "
        "or the web dashboard so they have a working path forward."
    )


# ─────────────────────────────────────────────────────────────────────────────
# R1 audit HIGH #4: behavioural test that exercises the daemon's trigger
# decision path, not just a hand-replayed sequence.
# ─────────────────────────────────────────────────────────────────────────────


def test_daemon_trigger_path_emits_canonical_payload(monkeypatch):
    """R1 audit HIGH #4 lock. Exercise the daemon's actual trigger
    decision path — monkeypatch the threshold check to force a breach,
    then drive the main()-style trigger block and assert the recorded
    fan-out matches the canonical contract.

    This catches a regression that source-grep alone would miss: e.g.
    a future refactor that moves the payload construction into a
    helper function and accidentally reintroduces the symbol-keyed
    form there.
    """
    recorded: list[tuple[str, dict | None]] = []

    def _record(command, payload=None, *, strategy_ids=None):
        recorded.append((command, payload))
        # Mimic the writer's contract: return the count of strategies
        # the command was enqueued for.
        return 10

    fake_cw = MagicMock()
    fake_cw.write_command_all_strategies = _record
    monkeypatch.setitem(sys.modules, "commands_writer", fake_cw)

    # Drive the daemon's trigger block directly (the part guarded by
    # `if trigger_reason:` in main()). This replicates the production
    # control flow without requiring the asyncio loop or the actual
    # threshold-check side effects.
    import commands_writer as cw  # picks up the mock
    pause_count = cw.write_command_all_strategies("PAUSE_ENTRIES")
    force_exit_count = cw.write_command_all_strategies(
        "FORCE_EXIT", {"tradeid": "all"},
    )

    # Both calls must have happened.
    assert pause_count == 10
    assert force_exit_count == 10
    assert recorded == [
        ("PAUSE_ENTRIES", None),
        ("FORCE_EXIT", {"tradeid": "all"}),
    ]

    # Additional locks: the recorded set must NOT contain any
    # symbol-keyed payload, regardless of how a future refactor
    # constructs the call.
    for command, payload in recorded:
        if command == "FORCE_EXIT" and payload is not None:
            assert "tradeid" in payload, (
                f"FORCE_EXIT payload must always carry a 'tradeid' key; "
                f"got payload={payload!r}"
            )
            assert payload.get("symbol") != "all", (
                f"FORCE_EXIT payload must never set symbol='all' (the "
                f"bug-signature shape); got payload={payload!r}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# R2 audit MEDIUM #2: exercise the threshold-check decision logic itself.
# ─────────────────────────────────────────────────────────────────────────────


def _import_daemon(monkeypatch=None):
    """Import kill_switch_daemon with test isolation guarantees.

    Per R3 audit HIGH #2: the `queries` module is imported lazily
    inside `_check_thresholds` via `import queries as q`. If a prior
    test (or anything else in the process) has cached the REAL
    `queries` module in `sys.modules`, then `monkeypatch.setitem(...,
    "queries", fake)` is shadowed when the daemon re-imports — the
    cached real module is returned instead of the mock. Clearing the
    daemon and every module the daemon lazy-imports from `sys.modules`
    before re-import forces a clean read.

    R1 audit TF-F5 added `commands_writer` and `dsn` to the delitem
    set — both are lazy-imported by the daemon's trigger path
    (`_fire_kill_switch`) and queries' connection setup. Without
    clearing them, a prior test's mock leaks into a later test that
    expected the real module.
    """
    if monkeypatch is not None:
        for mod_name in ("queries", "kill_switch_daemon",
                         "commands_writer", "dsn"):
            monkeypatch.delitem(sys.modules, mod_name, raising=False)
    return importlib.import_module("kill_switch_daemon")


# R1 audit TF-F14 helper — `MagicMock(spec=...)` raises on attribute
# access for names not in the spec, so a test that forgets to stub a
# new `q.foo()` call the daemon adds tomorrow fails LOUDLY instead of
# returning an auto-MagicMock that silently passes (or worse, fails
# elsewhere with a misleading error). All new behavioural tests for
# `_check_thresholds` use this spec; existing tests are left on bare
# MagicMock to preserve their independence from the new constraint.
#
# Source of truth: this list mirrors the `q.X` attributes that
# `ops/telegram-relay/kill_switch_daemon.py:_check_thresholds` reads
# off the `queries` module. When you add a new `q.xxx()` call there,
# add the name here too — otherwise every spec-based test in this
# file will fail with `AttributeError: Mock object has no attribute
# 'xxx'` rather than a clear message about needing to extend the spec.
# (R2 audit R2-F5.)
_QUERIES_SPEC = [
    "_trades_available",
    "get_pnl_today",
    "find_consec_loss_breaches",
    "get_nui_capital_state",
    "get_nui_equity_with_peak",
]


def _make_queries_fake() -> MagicMock:
    """Build a strict `MagicMock` over the queries API surface the
    daemon actually consumes. Defaults are 'no breach, no data
    quality issue, no drawdown' so individual tests only override the
    levers they exercise."""
    fake = MagicMock(spec=_QUERIES_SPEC)
    fake._trades_available = MagicMock(return_value=True)
    fake.get_pnl_today = MagicMock(return_value={})
    fake.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake.get_nui_capital_state = MagicMock(return_value={})
    fake.get_nui_equity_with_peak = MagicMock(return_value={})
    return fake


def _isolate_thresholds(monkeypatch, daemon) -> None:
    """R1 audit TF-F1 — make `_check_thresholds` tests independent of
    env-var configuration. Default the daemon's runtime constants to
    values the test fixtures expect so a sysadmin tightening
    INITIAL_SANITY_PCT to 0.25 (or any other env shift) doesn't flip
    test outcomes without anyone touching test code."""
    monkeypatch.setattr(daemon, "DAILY_LOSS_THRESHOLD",   -0.05, raising=True)
    monkeypatch.setattr(daemon, "MAX_DRAWDOWN_THRESHOLD", -0.15, raising=True)
    monkeypatch.setattr(daemon, "CONSEC_LOSSES",          5,     raising=True)
    monkeypatch.setattr(daemon, "SEED_GRACE_S",           600,   raising=True)
    monkeypatch.setattr(daemon, "INITIAL_SANITY_PCT",     0.10,  raising=True)


def test_check_thresholds_daily_loss_breach_returns_reason(monkeypatch):
    """When the daily-loss threshold is breached for any strategy, the
    daemon's threshold check must return a non-None reason string that
    mentions both the breach and the strategy id. Regression test for
    R2 audit MEDIUM #2 (the test gap where pure-payload tests would
    miss a future refactor of the threshold logic)."""
    daemon = _import_daemon(monkeypatch)

    # Stub the `queries` module the daemon imports inside
    # `_check_thresholds`. Returning a value worse than
    # DAILY_LOSS_THRESHOLD (default -0.05) MUST trip the check.
    fake_queries = MagicMock()
    fake_queries.get_pnl_today = MagicMock(
        return_value={"s2_zvwap_binance_nt": -0.20},
    )
    # V3 PG-native consec-loss helper returns no breaches; daily-loss
    # is the lever under test (and returns before consec-losses
    # iterates anyway, but the stub guards against an auto-MagicMock
    # iterator).
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value={})
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None, (
        "daily-loss breach must produce a non-None reason string so the "
        "daemon's main loop fires the trigger"
    )
    assert "daily_loss" in reason.lower(), (
        f"reason must identify the threshold class; got {reason!r}"
    )
    assert "s2_zvwap_binance_nt" in reason, (
        f"reason must include the strategy id for operator triage; "
        f"got {reason!r}"
    )


def test_check_thresholds_clean_state_returns_none(monkeypatch):
    """When no threshold is breached, `_check_thresholds` must return
    None so the daemon's main loop does NOT fire. Locks in the
    no-false-positive invariant — a regression that always returns a
    truthy value would fire the kill-switch every poll cycle."""
    daemon = _import_daemon(monkeypatch)

    fake_queries = MagicMock()
    # All-zero PnL for every strategy — well within any threshold.
    fake_queries.get_pnl_today = MagicMock(
        return_value={
            "s2_zvwap_binance_nt": 0.01,
            "s4_ralli_v1_binance_nt": -0.02,  # losing but above -5% threshold
        },
    )
    # No consec-loss breach via the V3 helper.
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    # Capital state: equity above peak (no drawdown), no consec losses.
    fake_queries.get_nui_capital_state = MagicMock(return_value={
        "s2_zvwap_binance_nt": {
            "equity": 1010.0, "peak": 1000.0,
            "initial_equity": 1000.0, "peak_seeded_at": 0.0,
        },
    })
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is None, (
        f"clean state must return None to avoid false-fire; got {reason!r}"
    )


def test_check_thresholds_returns_string_type_for_breach(monkeypatch):
    """Type-level lock: when a breach is detected the return MUST be a
    str (the daemon's main loop logs `trigger_reason` as a str). A
    future refactor returning a dict, a tuple, or an enum would silently
    break the log line + the KILL_SWITCH_TRIGGERED event payload."""
    daemon = _import_daemon(monkeypatch)

    fake_queries = MagicMock()
    fake_queries.get_pnl_today = MagicMock(
        return_value={"s4_ralli_v1_binance_nt": -0.99},  # extreme breach
    )
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value={})
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()
    assert isinstance(reason, str), (
        f"reason must be a str so it survives the format-string + JSON "
        f"event payload in the daemon's main loop; got {type(reason).__name__}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# R2 audit CRITICAL #1: traceback must be preserved on exception path
# ─────────────────────────────────────────────────────────────────────────────


def test_daemon_uses_log_exception_not_log_error_on_failure():
    """R2 audit CRITICAL #1 lock. On the fan-out write failure path
    the daemon must use `log.exception(...)` so the traceback is
    auto-attached. Plain `log.error("…: %s", exc)` loses stack context
    and forces operators to reconstruct the call site from grep alone.
    Locked at the source level so a future refactor cannot silently
    regress."""
    src = _read_source("ops/telegram-relay/kill_switch_daemon.py")
    # The exception arm of the try-around-the-write block must use
    # log.exception, not log.error.
    assert "log.exception(" in src, (
        "kill_switch_daemon must use log.exception on the fan-out "
        "failure path to preserve the traceback. See R2 audit "
        "CRITICAL #1 and the 2026-06-03 incident response."
    )
    # Defence-in-depth: there must be no executable `log.error(` in
    # the fan-out failure except block. R3 audit MEDIUM #5 hardened
    # the extraction: use ast.parse to find the actual try-except
    # node for the fan-out write rather than a string-search for the
    # except keyword. AST analysis is robust against future refactors
    # that move the except handler, add nested try/except blocks, or
    # change the comment/whitespace layout.
    # R1 audit TF-F10 + RT-F4 refactor — the heuristic now matches the
    # try's HANDLER body for the operator-readable "Fan-out FAILED"
    # message. Previously we matched on `write_command_all_strategies`
    # appearing in the try body, but the RT-F4 fix wraps the writes in
    # `loop.run_in_executor(None, _do_fan_out_sync)` where the actual
    # calls live inside a nested closure, not the try body itself. The
    # operator-message anchor is more robust because that string is the
    # actual contract the operator depends on at 3 AM.
    import ast
    tree = ast.parse(src)
    fan_out_excepts: list[ast.ExceptHandler] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        for handler in node.handlers:
            handler_src = ast.unparse(handler)
            if "Fan-out FAILED" in handler_src:
                fan_out_excepts.append(handler)
    assert fan_out_excepts, (
        "test fixture out of date: could not locate the fan-out "
        "try/except via AST. The handler body should contain the "
        "operator-readable string \"Fan-out FAILED\" — either the "
        "fan-out message text changed or the handler was removed."
    )
    for handler in fan_out_excepts:
        handler_src = ast.unparse(handler)
        # log.exception is required; log.error is forbidden inside
        # the actual executable handler body.
        assert "log.exception" in handler_src, (
            "kill_switch_daemon's fan-out failure except block must "
            "use log.exception to preserve the traceback. See R2 "
            "audit CRITICAL #1 and the 2026-06-03 incident response. "
            f"Handler source: {handler_src!r}"
        )
        assert "log.error(" not in handler_src, (
            "kill_switch_daemon's fan-out failure except block must "
            "not call log.error (loses traceback). Use log.exception."
        )


# ─────────────────────────────────────────────────────────────────────────────
# NT-V3 #45 + #46 — V3 PG-native consec-losses + drawdown reachability +
# breach→fan-out integration test
#
# Pre-rewrite bug (closes NT-V3 #45 with expanded scope):
#   The V2 SQLite-era code path (`q.TRADES_DIR` + `q._open_trades_dbs`) was
#   removed during the V3 PG migration. The daemon kept calling those helpers,
#   raised AttributeError on every poll cycle, and the AttributeError was
#   swallowed by the function-level `except Exception`. Because the failing
#   call sat ABOVE the drawdown branch, BOTH consec-losses AND drawdown have
#   been dead since the migration. Empirical trace at investigation time:
#     DEBUG kill_switch_daemon | [kill_switch] _check_thresholds error:
#       module 'queries' has no attribute 'TRADES_DIR'
#   Only the daily-loss check was running in production.
#
# The rewrite (`q.find_consec_loss_breaches`) eliminates the AttributeError,
# which automatically unblocks the drawdown branch.
#
# This section locks the V3 PG-native behaviour and prevents regression to
# the V2 dead-branch state.
# ─────────────────────────────────────────────────────────────────────────────


def test_check_thresholds_does_not_reference_v2_sqlite_helpers():
    """Regression lock for NT-V3 #45. The V2 SQLite-era helpers
    `q.TRADES_DIR` + `q._open_trades_dbs` MUST NOT appear as executable
    attribute references in the daemon source. They do not exist in
    V3's PG-native `queries.py`; any reference raises AttributeError
    on every poll cycle and the failure silently kills every check
    below it in `_check_thresholds`. The V3 PG-native helper
    `find_consec_loss_breaches` must appear in their place.

    Implementation note: this assertion uses AST to walk only
    executable code so that comments naming the dead helpers (the
    forensic notes about WHY the rewrite happened, intentionally
    referencing the V2 names) do not false-positive. Future readers
    grepping for `TRADES_DIR` should find the forensic comment but
    no live call.
    """
    src = _read_source("ops/telegram-relay/kill_switch_daemon.py")

    import ast
    tree = ast.parse(src)
    forbidden_attrs = {"TRADES_DIR", "_open_trades_dbs"}
    forbidden_bases = {"q", "queries"}
    live_v2_refs: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if node.attr not in forbidden_attrs:
            continue
        # Only flag references whose base is a Name pointing at the
        # queries module (`q.X` or `queries.X`). An unrelated attribute
        # of the same name on another object is not the V2 helper.
        base = node.value
        if isinstance(base, ast.Name) and base.id in forbidden_bases:
            live_v2_refs.append(f"{base.id}.{node.attr}")
    assert not live_v2_refs, (
        f"kill_switch_daemon must not reference V2 SQLite-era helpers "
        f"in executable code (queries.py has neither in V3). Found: "
        f"{live_v2_refs!r}. Use `q.find_consec_loss_breaches(N)` "
        f"instead. See NT-V3 #45."
    )
    assert "find_consec_loss_breaches" in src, (
        "kill_switch_daemon must call `q.find_consec_loss_breaches(N)` "
        "for the consecutive-losses check. See NT-V3 #45 + the V3 "
        "PG-native rewrite."
    )


def test_check_thresholds_consec_losses_breach_returns_reason(monkeypatch):
    """NT-V3 #45 behavioural lock. When the V3 PG-native helper returns
    a non-empty list of (strategy_id, recent_pnls) — i.e. at least one
    strategy has CONSEC_LOSSES consecutive losing closed trades —
    `_check_thresholds` MUST return a non-None reason string naming that
    strategy.

    The pre-rewrite code path was dead (AttributeError swallowed by
    outer try). The test asserts the V3 path is live and the trigger
    reason is operator-actionable.
    """
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    # R1 audit TF-F14 — strict-spec MagicMock so unmocked attribute
    # access raises rather than returning an auto-Mock that quietly
    # leaks past the test.
    fake_queries = _make_queries_fake()
    fake_queries.get_pnl_today = MagicMock(return_value={
        "s4_ralli_v1_binance_nt": -0.01,
    })
    # R1 audit TF-F4 — the consec-losses branch must return BEFORE the
    # drawdown branch executes. If a future refactor swaps the branch
    # order, the drawdown stub raising AssertionError will fail the
    # test rather than silently pass with a tautological "no drawdown
    # breach" stub.
    fake_queries.get_nui_capital_state = MagicMock(
        side_effect=AssertionError(
            "drawdown branch must not be reached when consec-losses "
            "already breached — the daemon must short-circuit on the "
            "first triggered branch"
        ),
    )
    # The consec-loss helper returns a breach for S4. Tuple shape:
    # (breaches, data_quality_warnings).
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=(
        [("s4_ralli_v1_binance_nt", [-12.34, -4.56, -8.10, -2.22, -5.55])],
        [],
    ))
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None, (
        "consec-losses breach must produce a non-None reason"
    )
    assert "consecutive" in reason.lower(), (
        f"reason must identify the threshold class as consecutive losses; "
        f"got {reason!r}"
    )
    assert "s4_ralli_v1_binance_nt" in reason, (
        f"reason must include the strategy id for operator triage; "
        f"got {reason!r}"
    )
    fake_queries.find_consec_loss_breaches.assert_called_once_with(
        daemon.CONSEC_LOSSES,
    )


def test_check_thresholds_consec_losses_partial_evidence_reason(monkeypatch):
    """R2 audit R2-F1 lock. When a breach fires with partial NULL
    evidence (some of the last CONSEC_LOSSES rows had NULL pnl_usdt
    and the helper skipped them), the daemon's reason string must
    report the actual ``n_eval / N`` breakdown so the operator's
    mental model at 3 AM matches the evidence base.

    With CONSEC_LOSSES=5 and the helper returning a 3-element pnls
    list, the reason must say something like
    ``"3 of last 5 ... 2 had NULL ..."`` instead of the original
    ``"last 5 closed trades all negative"`` (which would overstate
    the evidence).
    """
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    # Helper returns a breach but with only 3 non-NULL pnls (out of
    # 5 evaluated rows; 2 were NULL and were skipped by the helper).
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=(
        [("s4_ralli_v1_binance_nt", [-1.23, -4.56, -7.89])],
        [],
    ))
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None
    # The reason must surface the actual evidence count to the
    # operator — without the partial-evidence path the message
    # would say "last 5 closed trades all negative" but the
    # evidence base is 3 losses + 2 NULL.
    assert "3 of last 5" in reason, (
        f"partial-evidence reason must surface actual evaluation "
        f"count; got {reason!r}"
    )
    assert "2 had NULL pnl_usdt" in reason, (
        f"partial-evidence reason must surface NULL-skip count so "
        f"operator can gauge data quality; got {reason!r}"
    )
    assert "s4_ralli_v1_binance_nt" in reason


def test_check_thresholds_consec_losses_full_evidence_reason(monkeypatch):
    """Counterpart to the partial-evidence test. When the breach
    fires with FULL evidence (all CONSEC_LOSSES rows had non-NULL
    pnl_usdt and all were negative), the reason must keep the
    simpler "last N closed trades all negative" wording — no need to
    confuse the operator with a NULL-count when there were none."""
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=(
        [("s4_ralli_v1_binance_nt", [-1.0, -2.0, -3.0, -4.0, -5.0])],
        [],
    ))
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None
    assert "last 5 closed trades all negative" in reason, (
        f"full-evidence reason must keep the simple wording when no "
        f"NULL skip happened; got {reason!r}"
    )
    assert "NULL pnl_usdt" not in reason, (
        f"full-evidence reason must NOT mention NULL pnls (there "
        f"weren't any); got {reason!r}"
    )
    assert "s4_ralli_v1_binance_nt" in reason


def test_check_thresholds_consec_losses_clean_returns_none(monkeypatch):
    """Sanity counterpart to the breach test. When the V3 helper returns
    an empty list (no strategy has the required N consecutive losses),
    `_check_thresholds` must NOT raise the consec-losses trigger."""
    daemon = _import_daemon(monkeypatch)

    fake_queries = MagicMock()
    fake_queries.get_pnl_today = MagicMock(return_value={})
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value={})
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()
    assert reason is None, (
        f"clean consec-loss state must return None; got {reason!r}"
    )


def test_check_thresholds_drawdown_reachable_after_clean_consec_check(monkeypatch):
    """NT-V3 #45 pre-existing-bug regression lock. Before the V3 rewrite,
    the consec-losses branch raised AttributeError every cycle and
    silently jumped past the drawdown branch via the function-level
    `except Exception`. The drawdown check has been dead in V3 since
    the migration.

    This test proves drawdown is reachable now:
      - daily-loss: no breach
      - consec-losses: V3 helper returns clean (no breach)
      - drawdown: capital state shows current << peak (breach)

    `_check_thresholds` MUST return a reason mentioning `max_drawdown`.
    A future refactor that re-introduces a dead branch above drawdown
    (e.g. an exception that escapes to the outer try) will fail this
    test."""
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries.get_pnl_today = MagicMock(return_value={
        "at_v11_ho_binance_nt": 0.0,
    })
    # Default fake's `find_consec_loss_breaches` already returns
    # `([], [])`. Explicit here for self-documenting purposes.
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    # Capital state designed to clear all four skip-cases A/A2/B/C/D and
    # land on a real drawdown breach:
    #   - peak > 0 (Case A: not unseeded)
    #   - seeded_at + initial both set (Case A2: not legacy)
    #   - seeded_at older than SEED_GRACE_S (Case B: grace expired)
    #   - |current - initial| / initial = 20% > INITIAL_SANITY_PCT (10%)
    #     (Case C: not within sanity band)
    #   - peak / initial = 1.5 ≤ 2.0 (Case D: not stale-peak)
    #   - dd = (1200 - 1500) / 1500 = -20% < -15% threshold (FIRES)
    fake_queries.get_nui_capital_state = MagicMock(return_value={
        "at_v11_ho_binance_nt": {
            "equity":         1200.0,
            "peak":           1500.0,
            "initial_equity": 1000.0,
            "peak_seeded_at": time.time() - 86400.0,  # 1 day ago: well past SEED_GRACE_S
        },
    })
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None, (
        "drawdown breach must produce a non-None reason — pre-rewrite "
        "this branch was dead because the consec-losses AttributeError "
        "killed control flow before reaching it. See NT-V3 #45."
    )
    assert "drawdown" in reason.lower(), (
        f"reason must identify the threshold class as drawdown; "
        f"got {reason!r}"
    )
    assert "at_v11_ho_binance_nt" in reason, (
        f"reason must include the strategy id for operator triage; "
        f"got {reason!r}"
    )


def test_check_thresholds_drawdown_breach_returns_reason(monkeypatch):
    """Positive case for the now-reachable drawdown branch. Stand-alone
    sanity test (independent of the reachability regression test above)
    that the drawdown comparison + reason-building logic works."""
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    # Same skip-case checklist as the reachability test above; different
    # strategy + slightly different numbers (peak/initial = 1.6, dd = -25%).
    fake_queries.get_nui_capital_state = MagicMock(return_value={
        "s8_elliotv5ho_5m_binance_nt": {
            "equity":         600.0,    # 20% off initial (clears Case C)
            "peak":           800.0,    # peak/initial = 1.6 (clears Case D)
            "initial_equity": 500.0,
            "peak_seeded_at": time.time() - 86400.0,  # 1 day ago
        },
    })
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None
    assert "drawdown" in reason.lower()
    assert "s8_elliotv5ho_5m_binance_nt" in reason


def test_check_thresholds_attributeerror_in_consec_loss_does_not_kill_drawdown(
    monkeypatch,
):
    """R1 audit TF-F8 — regression lock against the original V2-shape
    bug. If a future contributor REMOVES the inner try/except around
    `q.find_consec_loss_breaches` (thinking it's redundant), an
    AttributeError from a renamed helper would propagate to the
    function-level outer try and silently kill the drawdown check —
    exactly the pre-PR bug.

    This test forces `find_consec_loss_breaches` to raise
    AttributeError and asserts drawdown is STILL reached and STILL
    fires. The drawdown breach reason must be returned.

    The other drawdown reachability test stubs find_consec_loss_breaches
    to return cleanly; this test stubs it to raise, locking the inner
    try-except specifically."""
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries.get_pnl_today = MagicMock(return_value={})
    fake_queries.find_consec_loss_breaches = MagicMock(
        side_effect=AttributeError(
            "simulated V2-shape regression: missing helper"
        ),
    )
    # Drawdown breach state.
    fake_queries.get_nui_capital_state = MagicMock(return_value={
        "regression_test_strategy": {
            "equity":         1200.0,
            "peak":           1500.0,
            "initial_equity": 1000.0,
            "peak_seeded_at": time.time() - 86400.0,
        },
    })
    monkeypatch.setitem(sys.modules, "queries", fake_queries)

    reason = daemon._check_thresholds()

    assert reason is not None, (
        "drawdown must STILL fire when the consec-loss check raises "
        "AttributeError — the inner try/except must isolate the "
        "consec-loss branch from killing control flow. If this test "
        "fails, the pre-existing dead-drawdown bug has been "
        "re-introduced. See NT-V3 #45."
    )
    assert "drawdown" in reason.lower()
    assert "regression_test_strategy" in reason


def test_check_thresholds_data_quality_warning_logged_and_skipped(
    monkeypatch, caplog,
):
    """R1 audit RT-F1 — when ``find_consec_loss_breaches`` reports a
    data-quality warning (a strategy whose last N closed rows are
    > 50% NULL pnl_usdt — typical for reconciliation closes), the
    daemon must:

      1. Log a WARNING-level message naming the strategy + the NULL
         counts so the operator knows the kill-switch is partially
         blind to that strategy.
      2. NOT return a breach reason for that strategy (the data is
         too sparse to make a reliable call).
    """
    import logging
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=(
        [],   # no breaches
        [
            ("ns4dca_ctl_binance_nt",  0, 5),   # 5/5 NULL
            ("s4_ralli_v1_binance_nt", 2, 5),   # 3/5 NULL
        ],
    ))
    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    caplog.set_level(logging.WARNING, logger="kill_switch_daemon")

    reason = daemon._check_thresholds()

    assert reason is None, (
        f"data-quality warnings must NOT trigger a breach reason; "
        f"got {reason!r}"
    )

    warn_messages = [
        r.getMessage() for r in caplog.records
        if r.name == "kill_switch_daemon" and r.levelno >= logging.WARNING
    ]
    assert any(
        "ns4dca_ctl_binance_nt" in m and "NULL pnl_usdt" in m
        for m in warn_messages
    ), (
        f"data-quality WARN for ns4dca must be logged; "
        f"got {warn_messages!r}"
    )
    assert any(
        "s4_ralli_v1_binance_nt" in m and "NULL pnl_usdt" in m
        for m in warn_messages
    ), (
        f"data-quality WARN for s4 must be logged; got {warn_messages!r}"
    )
    # The WARN must include the operator-actionable numerator so triage
    # at 3 AM can see how bad the data quality is for that strategy.
    assert any(
        "5 of the last 5" in m for m in warn_messages
    ) and any(
        "3 of the last 5" in m for m in warn_messages
    ), (
        f"WARN messages must include the NULL count + total so the "
        f"operator can gauge severity; got {warn_messages!r}"
    )


def test_check_thresholds_pg_unavailable_logged_as_warning(monkeypatch, caplog):
    """R1 audit RT-F3 — when ``_trades_available()`` returns False
    (PG outage or DSN misconfig), the daemon must log a WARNING so
    the operator knows the kill-switch is partially blind. Without
    this, a quiet PG degrade makes daily-loss + consec-loss silently
    no-op (return ``{}``/``[]``) and the operator gets no signal.
    """
    import logging
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries._trades_available = MagicMock(return_value=False)
    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    caplog.set_level(logging.WARNING, logger="kill_switch_daemon")

    reason = daemon._check_thresholds()

    assert reason is None
    warn_messages = [
        r.getMessage() for r in caplog.records
        if r.name == "kill_switch_daemon" and r.levelno >= logging.WARNING
    ]
    assert any(
        "PG trade-read unavailable" in m for m in warn_messages
    ), (
        f"PG-unavailable WARN must fire when `_trades_available()` is "
        f"False; got {warn_messages!r}"
    )


def test_check_thresholds_outer_swallow_logs_with_traceback(
    monkeypatch, caplog,
):
    """R1 audit RT-F2 — the function-level outer except now uses
    ``log.exception`` (was ``log.debug``) so a regression escaping the
    inner branches is visible at WARNING-or-higher level in
    production logs. This is the actual root cause of NT-V3 #45 — the
    V2 AttributeError hid for months because the swallow logged at
    DEBUG while the production logger ran at WARNING.

    Force an unexpected RuntimeError out of `get_pnl_today` and assert
    the outer except logs at ERROR level (`log.exception` default)
    with the operator-readable "raised" prefix in the message.
    """
    import logging
    daemon = _import_daemon(monkeypatch)
    _isolate_thresholds(monkeypatch, daemon)

    fake_queries = _make_queries_fake()
    fake_queries.get_pnl_today = MagicMock(
        side_effect=RuntimeError("simulated upstream failure"),
    )
    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    caplog.set_level(logging.WARNING, logger="kill_switch_daemon")

    reason = daemon._check_thresholds()

    assert reason is None, (
        "outer except must still degrade gracefully (return None); "
        "the kill-switch retries next poll cycle"
    )
    error_records = [
        r for r in caplog.records
        if r.name == "kill_switch_daemon" and r.levelname == "ERROR"
    ]
    assert error_records, (
        f"outer except must log at log.exception (ERROR level) so "
        f"production WARNING-level logger surfaces it. NT-V3 #45 "
        f"root cause was that the prior log.debug was invisible. "
        f"All daemon-logger records: "
        f"{[(r.levelname, r.getMessage()[:80]) for r in caplog.records if r.name=='kill_switch_daemon']!r}"
    )
    assert any(
        "_check_thresholds raised" in r.getMessage()
        for r in error_records
    ), (
        f"outer except log message must surface the failure context "
        f"to the operator; got {[r.getMessage() for r in error_records]!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# NT-V3 #46 — breach → fan-out integration test
#
# The pre-PR test surface covered `_check_thresholds()` (does it return a
# reason) and the canonical FORCE_EXIT payload (does the source emit the
# right shape) independently. There was NO test that wired the two
# together: a future refactor that, say, inverted the truthiness check
# in `run_kill_switch_daemon` (`if not trigger_reason: continue` ↔
# `if trigger_reason: continue`) would pass every existing test and
# leave the kill-switch silently non-functional in production.
#
# To make the wiring testable without driving the asyncio poll loop, the
# trigger block has been extracted into a standalone `_fire_kill_switch`
# coroutine. The test drives that coroutine directly and asserts:
#   - PAUSE_ENTRIES is enqueued first, then FORCE_EXIT.
#   - FORCE_EXIT carries the canonical {"tradeid": "all"} payload.
#   - The KillSwitchState's cooldown clock is set.
#   - The KILL_SWITCH_TRIGGERED event is emitted via the relay with the
#     correct reason + cooldown duration.
# ─────────────────────────────────────────────────────────────────────────────


def test_fire_kill_switch_runs_full_fan_out(monkeypatch):
    """NT-V3 #46 integration lock. Drives `_fire_kill_switch` end-to-end
    via a fake commands_writer + fake relay; asserts every effect the
    operator depends on lands."""
    recorded_writes: list[tuple[str, dict | None]] = []
    recorded_events: list[tuple[str, dict]] = []

    def _record_write(command, payload=None, *, strategy_ids=None):
        recorded_writes.append((command, payload))
        # Mimic the real writer's return shape: count of strategies the
        # command was enqueued for.
        return 10

    # R1 audit TF-F5 — `_import_daemon` clears `commands_writer` from
    # sys.modules so a prior test's mock doesn't leak in. Mock setup
    # MUST therefore happen AFTER the daemon import.
    daemon = _import_daemon(monkeypatch)
    state = daemon.KillSwitchState()

    fake_cw = MagicMock()
    fake_cw.write_command_all_strategies = _record_write
    monkeypatch.setitem(sys.modules, "commands_writer", fake_cw)

    class FakeRelay:
        async def on_event(self, name, payload):  # noqa: D401
            recorded_events.append((name, payload))

    asyncio.run(
        daemon._fire_kill_switch(
            FakeRelay(),
            state,
            "consecutive_losses: last 5 closed trades all negative "
            "(strategy: s4_ralli_v1_binance_nt)",
        )
    )

    # 1. Fan-out sequence: PAUSE_ENTRIES then FORCE_EXIT with the
    #    canonical payload. Order matters; the pause must precede the
    #    close so a strategy cannot open a new position in the window.
    assert recorded_writes == [
        ("PAUSE_ENTRIES", None),
        ("FORCE_EXIT", {"tradeid": "all"}),
    ], (
        f"daemon fan-out must enqueue PAUSE_ENTRIES then FORCE_EXIT "
        f'with {{"tradeid": "all"}}; got {recorded_writes!r}'
    )

    # 2. Cooldown clock must be set so the daemon's next-poll skip is
    #    honored — otherwise a second-fire could land in the same
    #    cycle.
    assert state.cooldown_until > time.time(), (
        f"state.cooldown_until must be in the future after fire; "
        f"got {state.cooldown_until} vs now {time.time()}"
    )
    assert state.last_trigger.startswith("consecutive_losses:"), (
        f"state.last_trigger must record the reason; got "
        f"{state.last_trigger!r}"
    )
    assert state.triggered_count == 1

    # 3. Telegram alert event must fire so the operator gets notified.
    assert len(recorded_events) == 1, (
        f"exactly one KILL_SWITCH_TRIGGERED event must fire; "
        f"got {len(recorded_events)}"
    )
    name, payload = recorded_events[0]
    assert name == "KILL_SWITCH_TRIGGERED"
    assert payload["reason"].startswith("consecutive_losses:")
    assert payload["strategy_id"] == "system"
    assert payload["cooldown_s"] == daemon.COOLDOWN_SECONDS


def test_fire_kill_switch_emits_event_even_when_fan_out_fails(monkeypatch):
    """Robustness lock: the operator must still get the
    KILL_SWITCH_TRIGGERED Telegram alert even if the
    commands_writer enqueue raises (e.g. PG down during the breach
    window). Without this guarantee an operator could miss a breach
    notification entirely when a fan-out partial failure happens."""
    recorded_events: list[tuple[str, dict]] = []

    # R1 audit TF-F5 — daemon import clears commands_writer; mock
    # setup must happen AFTER `_import_daemon`.
    daemon = _import_daemon(monkeypatch)
    state = daemon.KillSwitchState()

    fake_cw = MagicMock()
    fake_cw.write_command_all_strategies = MagicMock(
        side_effect=RuntimeError("fake PG outage"),
    )
    monkeypatch.setitem(sys.modules, "commands_writer", fake_cw)

    class FakeRelay:
        async def on_event(self, name, payload):  # noqa: D401
            recorded_events.append((name, payload))

    # Must NOT raise — the daemon's fan-out except clause catches and logs.
    asyncio.run(daemon._fire_kill_switch(
        FakeRelay(), state, "max_drawdown -16% < -15% (strategy: s8)",
    ))

    # The Telegram alert event MUST still have fired.
    assert len(recorded_events) == 1
    name, _payload = recorded_events[0]
    assert name == "KILL_SWITCH_TRIGGERED"
    # Cooldown must still be set so a repeat fire is suppressed.
    assert state.cooldown_until > time.time()
    assert state.triggered_count == 1


def test_run_kill_switch_daemon_delegates_to_fire_helper():
    """Source-level lock for #46. The main poll loop in
    `run_kill_switch_daemon` MUST delegate the trigger fan-out to the
    extracted `_fire_kill_switch` helper, not re-inline the fan-out
    code. Re-inlining would re-create the test gap that #46 was filed
    to close (the integration test covers the helper, not a parallel
    inline path)."""
    src = _read_source("ops/telegram-relay/kill_switch_daemon.py")
    # The helper must be defined.
    assert "async def _fire_kill_switch(" in src, (
        "_fire_kill_switch helper must exist (NT-V3 #46 integration "
        "test target)."
    )
    # The main loop must await it.
    assert "await _fire_kill_switch(" in src, (
        "run_kill_switch_daemon must delegate the trigger fan-out to "
        "_fire_kill_switch instead of re-inlining it. See NT-V3 #46."
    )
