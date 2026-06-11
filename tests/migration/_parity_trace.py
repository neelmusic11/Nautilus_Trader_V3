"""Pure-python parity core (B-004) — the LD-22 trace contract, the strict
equality assertion, and the parity-artifact emitter, with NO nautilus_trader
import so they are testable OFFLINE.

`_parity_harness.py` owns the nautilus-dependent `ParityRunner` (which drives a
strategy through NT-core's BacktestEngine to PRODUCE a `ParityTrace`); it imports
the trace + equality + emitter from here. Extracting these out from under the
BacktestEngine import is what lets the LD-22 comparison logic and the B-004
artifact format be proven without a nautilus install — the live run that feeds
real traces in still defers to Re-Arm.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

log = logging.getLogger(__name__)

# LD-22 PnL drift tolerance — 1 basis point of the default starting balance
# (NOT the post-run equity, so a liquidated-to-zero run doesn't loosen the
# threshold relative to a healthy one).
_PNL_DRIFT_TOLERANCE_BP = 1.0

DanglingPolicy = Literal["raise", "warn", "include"]


@dataclass(frozen=True)
class ParityTrace:
    """Result captured from one strategy run through the harness.

    Fields:

      * ``gate_decisions`` — non-empty tuple of dicts, one per processed
        bar per symbol. Each dict's key order is preserved (Python 3.7+);
        refactors that rename a key WILL be caught by strict equality.
      * ``entry_events`` — tuple of dicts, one per entry order submitted.
        Each dict MUST include ``ts_ns: int``, ``symbol: str``, ``side: str``.
      * ``exit_events``  — tuple of dicts, one per exit order submitted.
      * ``realised_pnl``  — sum of realised PnL across every instrument.
      * ``unrealised_pnl`` — sum of unrealised PnL across every instrument
        (non-zero only when the strategy carries an open position past
        end-of-run AND ``dangling_policy != "raise"``).
      * ``final_equity`` — total account balance in USDT at end-of-run.
      * ``starting_balance_usdt`` — the runner's configured starting
        balance. Carried on the trace so the equality assertion + any
        downstream diff tool can reproduce the tolerance denominator
        without consulting the runner instance.

    ``final_pnl`` (realised + unrealised) is exposed as a computed property
    for convenience but is NOT part of the dataclass equality contract —
    use the split fields for diagnostic accuracy.
    """

    gate_decisions: tuple
    entry_events: tuple
    exit_events: tuple
    realised_pnl: float
    unrealised_pnl: float
    final_equity: float
    starting_balance_usdt: float

    @property
    def final_pnl(self) -> float:
        return self.realised_pnl + self.unrealised_pnl


def _check_trace_consistency(
    gate_decisions: tuple,
    entry_events: tuple,
    exit_events: tuple,
    final_pnl: float,
    strategy_name: str,
    dangling_policy: DanglingPolicy,
) -> None:
    """Cheap sanity checks before equality comparison.

    Two failure modes caught:

      (a) PnL ≠ 0 but BOTH entry and exit traces are empty — the
          dominant "forgot to wire trace from on_event" mistake.
      (b) PnL ≠ 0 but exactly ONE of entry / exit is empty — half-wired
          strategy that records entries but not exits (or vice versa).
          Exception: when ``dangling_policy != "raise"`` and an open
          position carries non-zero PnL through, we tolerate ``exit_events
          == ()`` because the position genuinely never closed in-window.

    When ``dangling_policy != "raise"`` and the half-wired branch is
    tolerated, downstream equality drift between v1 and v2 still
    surfaces in ``assert_ld22_equality`` (which is order-of-drift aware
    and reports the first drifting field).
    """
    if abs(final_pnl) <= 1e-9:
        return

    both_empty = not entry_events and not exit_events
    if both_empty:
        raise AssertionError(
            f"Strategy {strategy_name} produced non-zero PnL "
            f"({final_pnl:.8f}) but both entry_events and exit_events are empty. "
            "This is a contract violation — strategies that trade MUST populate "
            "strategy.entry_trace and strategy.exit_trace from on_event / "
            "on_order_filled. See the trace-contract section of "
            "_parity_harness.py's module docstring.",
        )

    half_wired = bool(entry_events) ^ bool(exit_events)
    if half_wired and dangling_policy == "raise":
        which = "exit_events" if entry_events else "entry_events"
        raise AssertionError(
            f"Strategy {strategy_name} produced non-zero PnL "
            f"({final_pnl:.8f}) but {which} is empty while the other side "
            f"has {max(len(entry_events), len(exit_events))} records. A "
            "trading strategy that finishes flat must record both sides; "
            "wire the missing trace from the appropriate on_event handler. "
            "If positions legitimately remain open at end-of-run, pass "
            "dangling_policy='warn' / 'include' to ParityRunner.",
        )


def _first_difference(a: tuple, b: tuple) -> Optional[int]:
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return i
    if len(a) != len(b):
        return n
    return None


def _format_drift_message(label: str, a: tuple, b: tuple) -> str:
    diff_idx = _first_difference(a, b)
    if diff_idx is None:
        return f"LD-22 {label} drift: traces compare unequal but no index found."
    a_n, b_n = len(a), len(b)
    a_item = repr(a[diff_idx]) if diff_idx < a_n else "<missing>"
    b_item = repr(b[diff_idx]) if diff_idx < b_n else "<missing>"
    return (
        f"LD-22 {label} drift: trace_a has {a_n} entries, trace_b has {b_n}; "
        f"first drift at index {diff_idx}: a={a_item} vs b={b_item}"
    )


def assert_ld22_equality(trace_a: ParityTrace, trace_b: ParityTrace) -> None:
    """LD-22 strict equality between two ``ParityTrace`` instances.

    Raises ``AssertionError`` on the first drift found, in this order:
    gate decisions → entry events → exit events → realised PnL → unrealised
    PnL → equity. Splitting realised/unrealised so the diagnostic says
    which contribution drifted.

    Tolerance: 1 bp of ``max(|equity_a|, |equity_b|,
    starting_balance_usdt)``. The starting-balance floor prevents a
    near-zero equity case from collapsing the absolute threshold to a
    few cents; the equity max prevents a healthy run from getting a
    too-tight threshold relative to its actual notional. The two traces
    carry their own ``starting_balance_usdt`` so this function doesn't
    need a runner instance — they MUST agree on the starting balance
    (caught here loudly if not).
    """
    if not isinstance(trace_a, ParityTrace) or not isinstance(trace_b, ParityTrace):
        raise AssertionError(
            "assert_ld22_equality requires ParityTrace instances; got "
            f"{type(trace_a).__name__} + {type(trace_b).__name__}",
        )

    if trace_a.gate_decisions != trace_b.gate_decisions:
        raise AssertionError(_format_drift_message(
            "gate-decision",
            trace_a.gate_decisions,
            trace_b.gate_decisions,
        ))

    if trace_a.entry_events != trace_b.entry_events:
        raise AssertionError(_format_drift_message(
            "entry-event",
            trace_a.entry_events,
            trace_b.entry_events,
        ))

    if trace_a.exit_events != trace_b.exit_events:
        raise AssertionError(_format_drift_message(
            "exit-event",
            trace_a.exit_events,
            trace_b.exit_events,
        ))

    if trace_a.starting_balance_usdt != trace_b.starting_balance_usdt:
        raise AssertionError(
            "ParityTrace starting_balance_usdt disagrees between runs: "
            f"a={trace_a.starting_balance_usdt} vs "
            f"b={trace_b.starting_balance_usdt}. Both runners must use "
            "the same starting balance for parity to be meaningful.",
        )

    denom = max(
        abs(trace_a.final_equity),
        abs(trace_b.final_equity),
        trace_a.starting_balance_usdt,
        1e-9,  # floor: a fully-zero (equity + starting balance) pair must not
               # divide-by-zero here; any non-zero drift then exceeds tolerance.
    )

    for label, a_val, b_val in (
        ("realised PnL", trace_a.realised_pnl, trace_b.realised_pnl),
        ("unrealised PnL", trace_a.unrealised_pnl, trace_b.unrealised_pnl),
    ):
        drift = abs(a_val - b_val)
        bp = (drift / denom) * 10_000.0
        if bp > _PNL_DRIFT_TOLERANCE_BP:
            raise AssertionError(
                f"LD-22 {label} drift exceeds 1 bp: "
                f"a={a_val:.8f} vs b={b_val:.8f} "
                f"(drift={drift:.8f}, {bp:.4f} bp of denom={denom:.2f})",
            )

    eq_drift = abs(trace_a.final_equity - trace_b.final_equity)
    eq_bp = (eq_drift / denom) * 10_000.0
    if eq_bp > _PNL_DRIFT_TOLERANCE_BP:
        raise AssertionError(
            "LD-22 equity drift exceeds 1 bp: "
            f"a={trace_a.final_equity:.8f} vs b={trace_b.final_equity:.8f} "
            f"(drift={eq_drift:.8f}, {eq_bp:.4f} bp of denom={denom:.2f})",
        )


# ── B-004 parity artifact emitter ───────────────────────────────────────────

def _trace_summary(trace: ParityTrace) -> dict:
    # A stable digest of the per-bar gate decisions so the artifact records the
    # full-detail comparison without inlining thousands of rows.
    digest = hashlib.sha256(
        repr(trace.gate_decisions).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "gate_decisions_count": len(trace.gate_decisions),
        "gate_decisions_sha256_16": digest,
        "entry_events_count": len(trace.entry_events),
        "exit_events_count": len(trace.exit_events),
        "realised_pnl": trace.realised_pnl,
        "unrealised_pnl": trace.unrealised_pnl,
        "final_equity": trace.final_equity,
        "starting_balance_usdt": trace.starting_balance_usdt,
    }


def build_parity_artifact(
    trace_v1: ParityTrace,
    trace_v2: ParityTrace,
    *,
    alias: str,
    data_range: str,
    command: str,
) -> dict:
    """Assemble the B-004 parity-evidence artifact: data range, alias, the LD-22
    pass/fail (from ``assert_ld22_equality``), per-version gate-decision /
    entry / exit / PnL summaries, and the deltas. Pure — no IO, no nautilus."""
    try:
        assert_ld22_equality(trace_v1, trace_v2)
        ld22_pass, failure_reason = True, ""
    except AssertionError as exc:
        ld22_pass, failure_reason = False, str(exc)

    denom = max(
        abs(trace_v1.final_equity),
        abs(trace_v2.final_equity),
        trace_v1.starting_balance_usdt,
        1e-9,
    )
    eq_drift = abs(trace_v1.final_equity - trace_v2.final_equity)
    return {
        "schema": "ntv3.parity_artifact.v1",
        "alias": alias,
        "data_range": data_range,
        "command": command,
        "tolerance_bp": _PNL_DRIFT_TOLERANCE_BP,
        "ld22_pass": ld22_pass,
        "ld22_failure_reason": failure_reason,
        "v1": _trace_summary(trace_v1),
        "v2": _trace_summary(trace_v2),
        "deltas": {
            "gate_decisions_match": trace_v1.gate_decisions == trace_v2.gate_decisions,
            "entry_events_match": trace_v1.entry_events == trace_v2.entry_events,
            "exit_events_match": trace_v1.exit_events == trace_v2.exit_events,
            "realised_pnl_drift": abs(trace_v1.realised_pnl - trace_v2.realised_pnl),
            "unrealised_pnl_drift": abs(trace_v1.unrealised_pnl - trace_v2.unrealised_pnl),
            "equity_drift": eq_drift,
            "equity_drift_bp": (eq_drift / denom * 10_000.0) if denom else 0.0,
        },
    }


def _artifact_markdown(artifact: dict) -> str:
    d = artifact["deltas"]
    status = "PASS ✅" if artifact["ld22_pass"] else "FAIL ❌"
    lines = [
        f"# Parity artifact — {artifact['alias']} ({status})",
        "",
        f"- **Schema:** `{artifact['schema']}`",
        f"- **Data range:** {artifact['data_range']}",
        f"- **Command:** `{artifact['command']}`",
        f"- **LD-22 tolerance:** {artifact['tolerance_bp']} bp",
        f"- **Result:** {status}",
    ]
    if not artifact["ld22_pass"]:
        lines.append(f"- **Failure:** {artifact['ld22_failure_reason']}")
    lines += [
        "",
        "| metric | v1 | v2 | match / drift |",
        "|---|---|---|---|",
        f"| gate decisions | {artifact['v1']['gate_decisions_count']} | "
        f"{artifact['v2']['gate_decisions_count']} | {d['gate_decisions_match']} |",
        f"| entry events | {artifact['v1']['entry_events_count']} | "
        f"{artifact['v2']['entry_events_count']} | {d['entry_events_match']} |",
        f"| exit events | {artifact['v1']['exit_events_count']} | "
        f"{artifact['v2']['exit_events_count']} | {d['exit_events_match']} |",
        f"| realised PnL | {artifact['v1']['realised_pnl']:.8f} | "
        f"{artifact['v2']['realised_pnl']:.8f} | {d['realised_pnl_drift']:.8f} |",
        f"| equity | {artifact['v1']['final_equity']:.8f} | "
        f"{artifact['v2']['final_equity']:.8f} | {d['equity_drift_bp']:.4f} bp |",
    ]
    return "\n".join(lines) + "\n"


def write_parity_artifact(artifact: dict, out_path: Path) -> Path:
    """Write the artifact as JSON at ``out_path`` plus a human-readable Markdown
    sibling (``out_path`` with a ``.md`` suffix). Returns the JSON path."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8"
    )
    out_path.with_suffix(".md").write_text(
        _artifact_markdown(artifact), encoding="utf-8"
    )
    return out_path
