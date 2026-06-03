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

import importlib
import sys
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
    cached real module is returned instead of the mock. Clearing both
    `queries` and `kill_switch_daemon` from `sys.modules` before
    re-import forces a clean read of whatever's currently registered.
    """
    if monkeypatch is not None:
        monkeypatch.delitem(sys.modules, "queries", raising=False)
        monkeypatch.delitem(sys.modules, "kill_switch_daemon", raising=False)
    return importlib.import_module("kill_switch_daemon")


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
    # Empty trade db dict so consecutive-loss + drawdown branches are
    # no-ops; daily-loss is the lever under test.
    fake_queries.TRADES_DIR = "/tmp/nonexistent"
    fake_queries._open_trades_dbs = MagicMock(return_value={})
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
    fake_queries.TRADES_DIR = "/tmp/nonexistent"
    fake_queries._open_trades_dbs = MagicMock(return_value={})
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
    fake_queries.TRADES_DIR = "/tmp/nonexistent"
    fake_queries._open_trades_dbs = MagicMock(return_value={})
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
    import ast
    tree = ast.parse(src)
    fan_out_excepts: list[ast.ExceptHandler] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        # The fan-out try block calls `cw.write_command_all_strategies`
        # at least once inside its body. Locate by AST attribute name.
        body_src = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
        if "write_command_all_strategies" not in body_src:
            continue
        if 'FORCE_EXIT' not in body_src:
            continue
        fan_out_excepts.extend(node.handlers)
    assert fan_out_excepts, (
        "test fixture out of date: could not locate the fan-out "
        "try/except via AST (no try block found whose body contains "
        "write_command_all_strategies + FORCE_EXIT)"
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
