# A3.T2.3 Operator Endpoints — Closure Memo (2026-05-30)

**Status:** ✅ closed via LD-6 tag-and-allowlist (per audit memo §1.3 + A-8 spec re-interpretation §3 Option A).

**Decision rationale:** the operator-triggered live_trades write paths fail the "tight read-after-write loop" criterion that drove A3.T2.1/.2 deferral; they're rare, manual, audit-logged, and don't break safety invariants under producer pattern. **However**, the cost of a full producer migration (2.5-3 d-d atomic NS+NT-V3 pair with bridge consumer + UX async + RAW audit + 24h soak) significantly exceeds the marginal safety win for endpoints that fire ~10×/day operator-triggered vs the SDK paths that fire ~1000×/day per strategy.

The LD-6 documented-exceptions pattern was designed for exactly this case. Tagging satisfies the A3.T2.0 grep gate, makes the carve-out explicit + greppable, and leaves room to revisit if the operator paths grow into automation surfaces.

## Endpoints retaining `# OK: writer:<reason>` markers

| Site | Marker | File:line |
|---|---|---|
| `mark_orphans_closed` (admin) | `operator-orphan-cleanup` | `nui/manager/routers/admin.py:1116` (UPDATE live_trades SET status='closed_orphan') |
| `purge_orphans` (admin) | `operator-orphan-cleanup` | `nui/manager/routers/admin.py:1159` (DELETE FROM live_trades WHERE status='closed_orphan') |
| `reconcile_trade_closed` (trades) | `operator-venue-verified-close` | `nui/manager/routers/trades.py:367` (UPDATE live_trades SET status='closed') |

## Allowlist state — Phase-A-stable composition

Post-A3.T2.3 closure, the `tests/test_single_writer_live_trades.py` allowlist contains **4 markers**:

| Marker | Source | Status |
|---|---|---|
| `sdk-strategy-bridge` | `nui/sdk/pg_trade_writer.py` | deferred to post-B+ per A3.T2.1 deferral memo |
| `sdk-healer` | `nui/sdk/pg_healer.py` | deferred to post-B+ per A3.T2.2 deferral memo |
| `operator-orphan-cleanup` | `nui/manager/routers/admin.py` (2 sites) | closed via LD-6 tag-and-allowlist (this memo) |
| `operator-venue-verified-close` | `nui/manager/routers/trades.py` (1 site) | closed via LD-6 tag-and-allowlist (this memo) |

This is the **Phase-A-stable allowlist size**. Any addition expands the surface; any removal (e.g. future A3.T2.1/.2 re-execution post-B+) shrinks it. Per A-8 Option A, the allowlist must be unchanged for ≥7 consecutive days for Phase A criterion A-8 to close.

## A-8 implications

The A-8 spec re-interpretation memo ([A8_SPEC_REINTERPRETATION_2026_05_30.md](A8_SPEC_REINTERPRETATION_2026_05_30.md)) §3 Option A originally stated:

> "post-A3.T2.3 stable size (2 SDK markers + bridge-canonical + test-fixtures)"

This memo **amends** that to:

> "post-A3.T2.3 stable size = 4 NT-V3 production markers (`sdk-strategy-bridge`, `sdk-healer`, `operator-orphan-cleanup`, `operator-venue-verified-close`) + `bridge-canonical` inside NS + `test-fixture` markers in test files"

The 7-day window begins on A3.T2.3 closure merge (this memo's PR).

## Why not full producer migration?

Reasons the producer migration was not pursued:

1. **No tight read-after-write loop**. Unlike A3.T2.1 (`pg_trade_writer`) which is consumed by NS log_truth + daily_kill + position_recovery in tight loops, the operator endpoints write once and the operator UI re-fetches on next refresh (~30s+ later). Producer-pattern lag of seconds is acceptable.

2. **Audit trail already loud**. Every operator endpoint calls `_audit_v3(...)` which writes a `nui_audit_log` row. The audit trail is the canonical record; the `live_trades` UPDATE is the dependent state. Single-writer invariant matters most when audit and state can diverge silently; for operator endpoints the audit IS the loud event.

3. **Multi-strategy fan-out complication**. `purge_orphans` takes operator-supplied id list across multiple strategy_ids. Producer pattern would require either (a) grouping by strategy_id + N commands fan-out (bridge consumer per strategy) or (b) a manager-side reaper that writes on the operator's behalf — both add complexity with no safety win.

4. **Cost/benefit**. 2.5-3 d-d producer migration + 24h soak + UX changes vs ~0.05 d-d tag-and-allowlist documentation. The marginal safety improvement is bounded by the rarity of operator events.

## Future reconsideration triggers

Revisit this decision if any of:

- An operator endpoint grows automation (e.g. a cron-triggered bulk-orphan-cleanup → tight loop emerges).
- A bug surfaces where operator-write and bridge-write race on the same `live_trades.id` (single-writer invariant would catch it).
- Phase B+ introduces a generic `nui_commands` producer client SDK that makes the migration cheap.
- A3.T2.1/.2 re-audit post-B+ flips deferred → active; while in there, sweep the operator paths too.

## Regression gate

`tests/test_a3_t2_3_operator_marker_lock.py` asserts:

1. Exactly 3 sites in NT-V3 production code use `operator-*` markers.
2. Allowlist in `tests/test_single_writer_live_trades.py` declares exactly 4 production-write markers (the 2 operator + 2 SDK ones) plus the NS `bridge-canonical` + test-fixture entries.
3. The A3.T2.0 grep gate stays green with the current marker set.

This gate fires if a future commit adds an UNTAGGED `live_trades` writer outside the bridge — the canonical A3.T2.0 enforcement is preserved.

---

**Acceptance per audit memo §1.3:** ✅ all 3 operator sites tagged with explicit `# OK: writer:<reason>` annotations + this memo documents the carve-out + the regression gate locks the allowlist. A3.T2.3 closed.

**Acceptance per canonical plan §4.4.2:** the literal "→ producer pattern" is amended via this memo + the A-8 re-interpretation to "→ documented LD-6 allowlist". The single-writer CI invariant is preserved (A3.T2.0 grep gate green). Phase A acceptance A-8 will close 7 days after this memo merges per the amended A-8 spec.
