# B.0 — Safety-First Strategy Boot Sequence (DESIGN, 2026-06-01)

> **2026-06-04 reclassification banner.** This memo is now the Phase D design memo. The endeavour was originally inserted into the canonical plan as **B.0** (between Phase A sign-off and Phase B); on 2026-06-04 the operator reclassified the entire safety-first-boot effort as a separate **Phase D** that follows Phase B+. The 4-phase state machine (§2), NT-core hook map (§3), PG-down handling (§5), and per-strategy 4-edit pattern (§7) below remain authoritative for the implementation. §1 (Problem statement) is also forensically valid as a description of the cold-start unattended-position window the rewrite addresses. **Specifically superseded by this banner: §11 ("Why this ships before B.1") + §12 ("Sign-off + next steps")** — these sections were drafted when the work was sequenced before B.1; the work is now sequenced AFTER Phase B+. Implementation status documented in canonical plan §7 supersedes this memo's "implementation lands as a follow-up" line below: B.0.1 (shared module) shipped via NS PR #16; B.0.2.S6 (AT-V11 retrofit) deadlocked production 2026-06-02 and was reverted via NS PR #20. Sub-task IDs (B.0, B.0.1, B.0.2.S*) are preserved for git-history continuity across the reclassification. **Naming convention for new work:** sub-task labels MAY use `D.0.*` / `D.0.2.*` form (canonical plan §7.2 + PHASE_B_README §"How Per-Strategy Migrations Work" use the D-prefix for task IDs); **branch names retain the `b0-2-<alias>` prefix** per CLAUDE.md §1 git-history-continuity rule so `git log` / `gh pr list` stays continuous with the 2026-06-02 incident artifacts. Phase D canonical memory (`project_phase_d_safety_first_boot.md`) reads either D- or B-prefix at author discretion as long as the dual-naming pattern is consistent within any single PR.
>
> **The 5 named post-mortem fixes (Phase D backlog; canonical plan §7.2)** — inlined here so a reader does not absorb the rest of this memo without seeing what the rewrite must address:
>
> 1. **Sidecar freshness threshold.** Replace hardcoded `DEFAULT_SIDECAR_FRESH_MAX_AGE_S = 300s` (vs sidecar's 3600s refresh) — preferred: derive threshold from sidecar `health()` payload's `refresh_interval_s` so the two constants cannot drift.
> 2. **cfg accessor fix.** `b0_enter_phase1` and the markers read `getattr(strategy, "cfg", None)` but fleet strategies use `self._cfg`. Tuple-fallback `_cfg → cfg → config`.
> 3. **Loud-fail on `strategy_id is None`.** Current behaviour silently no-ops the PG load — should raise.
> 4. **Failing-gate diagnostics inside `b0_promote_to_phase3`.** Current code returns False silently for each of the 4 AND-gate conditions; log which condition failed.
> 5. **Behavioural test (not AST-only)** driving phase transitions with realistic sidecar timing (`lambda: random.uniform(0, REFRESH_INTERVAL_S)`); the current AST tests confirmed structural intent and missed the runtime deadlock.

**Status:** Phase D design memo (reclassified 2026-06-04; **B.0.1 shared module shipped + on-main but defective per the 5 fixes above; B.0.2.S6 reverted; retrofits deferred to Phase D**). `Status:` field intentionally written so a single grep answers correctly.
No production code in this PR; only the design memo + behavioural test scaffold.

**Branch:** `b0-research-safety-first-boot`
**Author:** session 2026-06-01
**Reviewer:** operator
**Related work:**
- **Canonical plan §7 (Phase D)** — the canonical Phase D anchor (renumbered from §6.5 during the 2026-06-04 reclassification PR): `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §7
- Phase D canonical memory: `~/.claude/projects/-home-neelesh/memory/project_phase_d_safety_first_boot.md`
- 2026-06-03 handover (READ FIRST each session): `~/.claude/projects/-home-neelesh/memory/project_phase_b_handover_2026_06_03.md`
- Canonical plan §5 (Phase B.1 onward; useful for reading the surrounding redesign program)
- Phase A baseline handover: `project_phase_b_c_handover_2026_06_01.md` §B.0 (SUPERSEDED for next-pickup; useful for Phase A history)
- Phase A A-6 sidecar (shipped 2026-05-31): `docs/A6_SIDECAR_*.md`, NS PR #11 / #12 / #13, NT-V3 `90446d8`
- Log-truth migration (shipped 2026-05-01): memory `project_nt_v3_log_truth_shipped.md`
- Phase 2.5 race-guard (shipped 2026-05-23): memory `project_phase_2_5_race_guard_gap_2026_05_23.md`

---

## 1. Problem statement (one paragraph)

Today every strategy container's cold-start sequence privileges full functionality over immediate safety. From `T+0` to roughly `T+30s` to `T+60s` the strategy is "alive" (NT-core has booted, ExecEngine is polling, instruments are loading) **but is not honouring its existing open positions yet**: it does not know which symbols it owns, does not have its hard-floor stops active, does not yet accept operator `force_exit` commands, and is not subscribed to mark-price ticks for any open-position instrument. During this window, a position can move catastrophically and the strategy will not react. The fleet exacerbates this: ten strategies × 546 symbols × simultaneous `/fapi/v1/openOrders` polls saturate Binance's IP rate limit (`-1003`), pushing the safe-but-unattended window out to roughly 60–120 seconds per restart. **B.0 inverts this**: boot the strategy in a state where open-position safety is live within 5 seconds, defer everything else (new entries, full universe subscriptions, indicator buildup, reconciliation polling at scale) until phase-promotion criteria are met. The B.0 ship is the design + test scaffold; the implementation (B.0.1) lands once this design is reviewed.

---

## 2. State machine

The strategy progresses through four monotonic phases. Transitions are **one-way and idempotent**: a once-promoted phase cannot regress even if the promoting signal later becomes stale (e.g. sidecar cache going stale after phase 3 is reached does NOT downgrade to phase 2 — operator alert fires, but the strategy stays in phase 3 since downgrading would create churn worse than the staleness).

| Phase | Name              | Time window  | Strategy capability                                                                                                                                              |
| ----- | ----------------- | ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **0** | PG-down degraded  | pre-boot     | Refuse to start. Operator alert fired. No subscriptions, no callbacks, no orders. Exit non-zero so Docker recreates and supervisor counter increments (A-11).    |
| **1** | Immediate safety  | T+0 … T+5s   | PG read open positions for own `strategy_id`. Subscribe **ONLY** to open-position instruments (typically 0–5). Register `force_exit` callback. Hard-floor SLs armed. **Entries disabled. Reconciliation polling disabled for non-claimed symbols. NUIBridge L3 cache projection NOT started yet.** |
| **2** | Position care     | T+5s … T+60s | Honor existing SL/TP using mark-price updates for open-position instruments. Accept operator `force_exit`. Background: NT-core data engine loads remaining 749 instruments **via the A-6 sidecar** (no Binance pressure). NUIBridge L3 cache projection started; log-truth admit rules apply. **Entries still disabled.** |
| **3** | Full functionality| T+60s+       | Entry signal evaluation resumes. Full universe subscriptions (`subscribe_bars` + mark-price). Ordinary indicator computation. Reconciliation polling expands to full universe. |

### 2.1 Phase variable

A single integer `_b0_phase: int ∈ {0, 1, 2, 3}` lives on the strategy instance, defaulting to `0` and set monotonically. Every entry-signal site, every subscription site, every reconciliation-polling site reads this gate via a single helper:

```python
def b0_phase_allows(strategy, action: str) -> bool:
    """Single source of truth for what the current boot phase allows."""
```

The actions are: `enter_new_position`, `subscribe_full_universe`, `reconcile_full_universe`, `compute_indicators_full_universe`. Phase 1 allows none of these. Phase 2 allows `compute_indicators_full_universe` (cheap, deterministic, pure-Python). Phase 3 allows all.

This single-gate pattern matches the existing `_halted` flag and `cfg.dry_run` pattern already familiar to strategy authors and reviewers — adding a third boolean-style runtime gate is cheap to learn and cheap to grep for.

### 2.2 Phase transitions

```
                       ┌───── PG-down ─────────────► [0] refuse to start (exit 2, supervisor recreates)
                       │
boot start ────────────┤
                       │
                       └───── PG-up ──────────────► [1] immediate safety
                                                         │
                                                         │ All of:
                                                         │   (a) own open positions loaded from PG (or known to be empty)
                                                         │   (b) force_exit callback registered + alive
                                                         │   (c) per-symbol mark-price subscription confirmed for each open position
                                                         │   (d) elapsed ≥ 5s OR per-symbol subscription confirmation arrived for all
                                                         ▼
                                                       [2] position care
                                                         │
                                                         │ All of (AND-gate):
                                                         │   (a) sidecar.get_cache_age_s() < 300
                                                         │   (b) ExecEngine reconciliation has completed once cleanly
                                                         │       (event: ReconciliationCompletedReport observed on bus)
                                                         │   (c) indicator history rebuild from PG candles done
                                                         │       (preload_indicators_from_sqlite returned)
                                                         │   (d) elapsed ≥ 60s (lower bound; prevents thrash)
                                                         ▼
                                                       [3] full functionality
```

Each transition is idempotent: re-entering the same phase is a no-op. Forward-only: phase number can only increase. A phase-stuck watchdog (operator-tuned, default `STUCK_PHASE1_MAX_S = 300`, `STUCK_PHASE2_MAX_S = 600`) emits an OpsAlert if the strategy stays in phase 1 or 2 past the threshold, but the strategy keeps running — the watchdog is observability, not enforcement.

### 2.3 Why these specific thresholds

- **5 s phase-1 lower bound:** PG `live_trades` query latency is < 100 ms in normal conditions; the dominant cost is NT-core bringing up the data engine + executing one `Subscribe` per open instrument. Five seconds gives headroom for a degraded PG (~500 ms / connection establishment) and the existing 250-ms sidecar-cache warmup. If everything is hot it's typically 1–2 s; the lower bound prevents a strategy from flapping to phase 2 before its mark-price subscriptions have actually completed.
- **60 s phase-2 lower bound:** Today's measured fleet recreate produces -1003 cascades for ~30–60 s; the lower bound ensures the strategy never tries the full universe subscription inside that window. Background instrument loading via the A-6 sidecar is ~30 ms locally, but ExecEngine's first reconciliation cycle is dominated by `generate_position_status_reports` which takes 1–10 s per instrument on the venue side. 60 s covers the slowest realistic case.
- **300 s sidecar-cache freshness:** Sidecar refresh interval defaults to 1 h; 300 s gives a clear "this is degraded but not catastrophically stale" margin. Anything fresher than 300 s means the sidecar is essentially live.

---

## 3. NT-core lifecycle hook map

Where does each phase sit relative to NT-core's existing lifecycle?

| NT-core hook                                     | When                                                | B.0 phase                  | What happens                                                                                                                                                            |
| ------------------------------------------------ | --------------------------------------------------- | -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TradingNode.build()` pre-call                   | runner `run.py` startup                             | **Phase 0 gate**           | `strategies/run.py` calls `b0_phase0_pg_health_check()`. If PG is unreachable, log + exit(2). Docker restart policy + A-11 supervisor handle the recreate.            |
| `TradingNode.build()` itself                     | NT-core bringup; loads instruments via A-6 sidecar  | (pre-Phase 1)              | NT-core data engine populates `InstrumentProvider` cache (~30 ms via sidecar). No strategy code runs yet.                                                              |
| `StrategyConfig.external_order_claims`           | Read by `Trader._add_strategy` (`trader.py:435`)    | (pre-Phase 1)              | Runner builds the claim list from `position_recovery.load_open_positions_from_pg(...)` BEFORE `TradingNode.build()`. NT-core picks up the claims at strategy attach time. |
| `Strategy.on_start()` first line                 | Strategy attached to runner                         | **Phase 1 entry**          | `b0_enter_phase1(self)` runs: PG read open positions, register force_exit callback, subscribe ONLY open-position instruments, arm hard-floor stops from PG metadata.   |
| `Strategy.on_start()` body (existing)            | (rest of canonical on_start sequence)               | (still in Phase 1)         | Indicator buildup deferred (cold_start_preload is a no-op in phase 1). Full-universe subscribe sites read `b0_phase_allows(self, "subscribe_full_universe")`.        |
| Background timer `b0_phase_promote_timer`        | T+5s, 250 ms cadence                                | **Phase 1 → 2 promoter**   | Evaluates the (a)+(b)+(c)+(d) AND-gate from §2.2. On success, transitions to phase 2 + starts NUIBridge L3 cache projection + sets `b0_phase=2`. Then re-arms for phase 2 → 3. |
| `Strategy.on_event(...)` filtering `ReconciliationCompletedReport` | NT-core ExecEngine event                            | **Phase 2 → 3 trigger**    | When observed once cleanly, sets a flag the promotion timer ANDs against the sidecar-fresh + indicator-rebuild flags.                                                  |
| `on_bar` first-line guard                        | every bar                                           | **Entry gate**             | `if not b0_phase_allows(self, "enter_new_position"): return` near the top of `_process_bar()`. Indicators still update (cheap); exit logic still runs (covers existing positions); only the entry-signal evaluation is short-circuited. |
| `on_mark_price` / `on_quote_tick`                | per-tick                                            | **Phase 1 SL enforcement** | Mark-price callback for open-position instruments wires straight into the existing `_sl_observe_close` / hard-floor stop path. This works in phase 1 because we only subscribe to open-position instruments at that point. |

### 3.1 Where does the existing `_recover_open_positions_from_cache` fit?

`shared/log_truth.py` + `shared/nui_bridge_actor._project_cache_to_pg` already implement the post-restart venue-rediscovery flow: NT cache is filled from venue reconciliation, then the bridge L3 projection writes admitted-positions back to PG, and the strategy's `_recover_open_positions_from_cache` (S6 `AdaptiveTrendV11_NT.py:2055`, AT-V11 V1C pattern) reads cache via log-truth-filtered admit rules.

**B.0 inverts the read direction at Phase 1**: PG is the source of truth at boot. The strategy reads PG `live_trades` directly via `position_recovery.load_open_positions_from_pg()` and arms safety logic from PG metadata. The cache-as-source path (`_recover_open_positions_from_cache`) is **deferred to phase 2**, when NUIBridge L3 projection starts and the cache becomes populated. This preserves the existing log-truth invariant (PG is the canonical record of what THIS strategy owns) and removes the boot-time race where cache is populated before the strategy has registered its claims, leading to EXTERNAL-tagged positions (the 2026-05-01 incident root cause).

### 3.2 Where does the A-6 sidecar fit?

| Phase | Sidecar use                                                                                                                                                              |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 0     | None — strategy never reaches sidecar.                                                                                                                                   |
| 1     | None — only open-position instruments are subscribed; their `Instrument` objects either exist already in the NT-core cache from the pre-build sidecar load, or the strategy subscribes by symbol and trusts NT-core to lazy-load. |
| 2     | Background: NT-core's data engine pulls the remaining ~744 futures instruments via the `SidecarBackedFuturesInstrumentProvider`. This is the same code path that already runs today; the change is that the strategy's `_b0_phase=2` gate ensures full-universe subscriptions don't fire until phase 3. |
| 3     | Sidecar cache feeds the `subscribe_bars(..)` calls for the discovered universe. The freshness check `sidecar.get_cache_age_s() < 300` is one of the phase-3 AND-gates.   |

The sidecar's existing fallback path (direct Binance call if sidecar unreachable, see NS PR #11 `4197a30`) remains the bottom of the resilience stack. Phase 2's background load uses the sidecar; phase 3 only promotes when the sidecar reports fresh.

---

## 4. PG schema changes

**None required.** The existing `live_trades` columns supply everything Phase 1 needs:

| Phase 1 need                          | live_trades column               | Notes                                                                                                             |
| ------------------------------------- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Own open-position list                | `strategy_id`, `status`, `qty`   | Already filtered by `position_recovery.load_open_positions_from_pg`                                              |
| Symbol + direction                    | `symbol`, `pos_dir`, `side`      | Already exposed via `RecoveredOpenTrade`                                                                          |
| Entry price (for unrealized PnL)      | `entry_price`                    | Already exposed                                                                                                   |
| Hard-floor SL level                   | `metadata` table key `sl_price`  | Already written by `PositionMetadataMixin._init_metadata_mixin` (see `position_metadata_mixin.py`)                |
| Trailing SL level                     | `metadata` table key `tsl_price` | Same                                                                                                              |
| NT position id (for ownership)        | `nt_position_id`                 | Already exposed; rule-(a) ownership marker for log_truth                                                          |

If PG `metadata` lookup for a specific position is missing `sl_price`, the strategy MUST still phase-1-load with a synthesized SL (entry_price × (1 - cfg.hard_floor_pct) for longs, mirror for shorts) and log a WARNING — the boot must not fail because metadata is incomplete; that would re-introduce the unattended window we're trying to close.

**Forward-looking note:** If a future Phase B.0.1 implementation finds that `metadata` lookup is too chatty (each position is a separate row read), a denormalized `live_trades.last_known_sl_price` column may be added as an optimization. This is NOT required for B.0.1's correctness; it is purely a latency/IO optimization and lands as B.0.2 if measurements warrant it. The B.0 ship does not commit to schema additions.

---

## 5. PG-down graceful degradation (Phase 0)

The Phase 0 check runs in `strategies/run.py` BEFORE `TradingNode.build()`:

```python
def b0_phase0_pg_health_check(dsn: str) -> None:
    """Fail loud + exit(2) if PG is unreachable. Per feedback_long_term_fixes.md
    + the "loud-fail" rule (LD-18, LD-30), it is preferable to refuse to start
    than to silently boot into a degraded state with no awareness of own positions."""
    try:
        conn = psycopg2.connect(dsn, connect_timeout=5)
        conn.cursor().execute("SELECT 1")
        conn.close()
    except Exception as exc:
        logger.error(
            "[B.0] PG unreachable at boot — strategy refuses to start. "
            "Open positions cannot be safety-loaded. exc=%r", exc,
        )
        # Telegram OpsAlert via runner's pre-build alert hook
        send_ops_alert(
            severity="CRITICAL",
            message=f"strategy {os.environ['STRATEGY_ID']} refused to boot: PG unreachable",
        )
        sys.exit(2)
```

`sys.exit(2)` triggers Docker `restart: unless-stopped` which calls Compose's recreate path, which in turn re-runs the A-11 supervisor wrapper (`strategies/run.py` supervisor outer layer, NS PR #7). The supervisor counts the restart, and after the configured threshold the supervisor escalates to a fleet-wide alert.

**Why refuse to start instead of degrade-to-phase-1-without-PG?** Without PG we have no way of knowing which positions the strategy owns. Phase 1's whole purpose is "honor existing open positions"; without the ownership list, phase 1 cannot make any guarantees. Phase 0's loud-fail is the only honest stance.

**What if PG is briefly flaky during a Docker recreate?** The connect_timeout=5 + retry-3 inside `b0_phase0_pg_health_check` (one retry every 2 s, total budget ~15 s) covers transient PG outages. Past that, the operator gets paged.

---

## 6. Interaction matrix (cross-cutting concerns)

| Concern                                    | Phase 0 | Phase 1 | Phase 2 | Phase 3 |
| ------------------------------------------ | ------- | ------- | ------- | ------- |
| Heartbeat to NUI dashboard                 | no      | **yes** (basic poll with phase indicator) | yes | yes |
| OpsAlert subscription                      | yes (boot alert if exit(2)) | yes | yes | yes |
| Hard-floor stop enforcement                | n/a     | **yes** | yes | yes |
| Trailing stop update                       | n/a     | yes (uses last-known mark) | yes | yes |
| Operator `force_exit`                      | n/a     | **yes** | yes | yes |
| Entry signal evaluation                    | n/a     | **no**  | no  | yes |
| `cfg.dry_run` toggle                       | n/a     | respected | respected | respected |
| NUIBridge L3 cache projection              | n/a     | **deferred** | started | running |
| ExecEngine reconciliation polling          | n/a     | open-position instruments only | open-position only | full universe |
| Daily PnL kill                             | n/a     | armed (kills existing positions if breached) | armed | armed |
| `_halted` flag (from Redis)                | n/a     | restored from Redis as today | yes | yes |

---

## 7. Implementation surface (lands in B.0.1, not in this PR)

This section is forward-looking — it describes what B.0.1 (implementation) will need to touch.

### 7.1 New shared module

**`Nautilus_Strategies/strategies/shared/b0_boot_phase.py`** (new, ~200 LoC)

Public API:

```python
# Phase constants
PHASE_DEGRADED = 0
PHASE_IMMEDIATE_SAFETY = 1
PHASE_POSITION_CARE = 2
PHASE_FULL_FUNCTIONALITY = 3

ALLOWED_ACTIONS_BY_PHASE: dict[int, frozenset[str]] = {
    PHASE_DEGRADED: frozenset(),
    PHASE_IMMEDIATE_SAFETY: frozenset({"honor_existing_sl_tp", "accept_force_exit"}),
    PHASE_POSITION_CARE: frozenset({
        "honor_existing_sl_tp", "accept_force_exit",
        "compute_indicators_full_universe", "load_instruments_background",
    }),
    PHASE_FULL_FUNCTIONALITY: frozenset({
        "honor_existing_sl_tp", "accept_force_exit",
        "compute_indicators_full_universe", "load_instruments_background",
        "enter_new_position", "subscribe_full_universe", "reconcile_full_universe",
    }),
}

def b0_phase0_pg_health_check(dsn: str, *, retries: int = 3, retry_delay_s: float = 2.0) -> None: ...
def b0_enter_phase1(strategy) -> list[RecoveredOpenTrade]: ...
def b0_phase_allows(strategy, action: str) -> bool: ...
def b0_promote_to_phase2(strategy) -> bool: ...  # returns True iff promoted
def b0_promote_to_phase3(strategy) -> bool: ...  # returns True iff promoted
def b0_install_phase_promote_timer(strategy, *, cadence_s: float = 0.25) -> None: ...
```

### 7.2 Touchpoints in existing strategy files

Each migrated strategy gets four small edits:

1. **`on_start()` first line:** call `b0_enter_phase1(self)`.
2. **`on_start()` body:** replace direct `subscribe_bars` for the universe with `if b0_phase_allows(self, "subscribe_full_universe"): subscribe_bars(...)` (no-op in phase 1; the phase-promote timer will re-run universe subscribe at phase-3 entry).
3. **`_process_bar()` entry signal site:** add `if not b0_phase_allows(self, "enter_new_position"): return` before the entry decision.
4. **`on_start()` last line:** call `b0_install_phase_promote_timer(self)`.

Indicator computation is unchanged — phase 2 already allows it; phase 1's brief unattended-indicator window (5 s) is below any indicator's reasonable warmup-bar count and so produces no decisions.

### 7.3 Touchpoints in `strategies/run.py`

1. Before `TradingNode.build()`: call `b0_phase0_pg_health_check(dsn)`.
2. Before `TradingNode.build()`: build `external_order_claims` from `position_recovery.load_open_positions_from_pg(...)`.
3. Pass the claims into the `StrategyConfig.external_order_claims` for each strategy under construction.

### 7.4 No touchpoints in NT-V3 manager / NUI bridge / sidecar

By design, B.0 is strategy-local: the new module + the four-edit pattern. The manager and bridge are untouched; the sidecar is untouched. This keeps the blast radius minimal and preserves Phase A's stability properties.

---

## 8. Acceptance criteria

### 8.1 Static (CI gates — implemented by `tests/test_b0_safety_first_boot.py` in this PR)

- The design doc exists at `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md` and contains the required sections.
- After B.0.1 lands, `Nautilus_Strategies/strategies/shared/b0_boot_phase.py` exists and exposes the public API in §7.1.
- After B.0.1 lands, the strategy phase-promotion timer is wired in each migrated strategy's `on_start`.
- After B.0.1 lands, the entry-signal call site is guarded by `b0_phase_allows(self, "enter_new_position")` in each migrated strategy.
- After B.0.1 lands, `strategies/run.py` calls `b0_phase0_pg_health_check` before `TradingNode.build()`.
- After B.0.1 lands, `external_order_claims` is built from PG inside `run.py`, not from `cfg.universe`.

(The test scaffold landed in THIS PR uses skip-with-reason markers — see `feedback_skip_in_acceptance_gates_is_silent_failure.md` — for the after-B.0.1-lands gates, so the CI suite stays green and the gates fire automatically once the implementation is in.)

### 8.2 Runtime (operator-executed during B.0.1 soak)

- **Synthetic kill test (CRITICAL):** kill a strategy mid-trade (`kill -9` on the strategy process while a position is open via `docker exec ... bash -c 'kill -9 $(pgrep -f run.py)'`), wait for recreate, then verify:
  - **Open positions visible in strategy state within 5 s** (`docker logs ... | grep "b0:phase1.*loaded_positions"`)
  - **SL enforcement code path active within 5 s** (`docker logs ... | grep "b0:phase1.*sl_armed"`)
  - **No new entries fire until T+60s** (assert by checking entry-signal counter is 0 in logs — `docker logs ... | grep "entry_signal_evaluated" | wc -l` returns 0 during the [T+0, T+60s] window)
  - **Full universe subscriptions complete by T+90s** (`docker logs ... | grep "b0:phase3.*subscribed_count" → ≥ 540`)

- **Cold-start error rate:** zero `/fapi/v1/openOrders` poll requests during T+0 to T+60s from any strategy. Only the sidecar's 1×`/exchangeInfo`/h is allowed.

- **Maximum unattended-position window:** ≤ 5 s (vs the current 30–60 s). Measured from the `kill -9` moment to the first `b0:phase1.*sl_armed` log line on restart.

- **Fleet recreate behaviour:** after `bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware`, total fleet-wide -1003 count in the recreate hour is < 10 (vs ~1500 currently).

### 8.3 Failure modes the design explicitly handles

| Failure                                              | Phase | Behaviour                                                                                                |
| ---------------------------------------------------- | ----- | -------------------------------------------------------------------------------------------------------- |
| PG down at boot                                      | 0     | exit(2); supervisor counts; Docker recreates                                                              |
| PG up, but no open positions for this strategy       | 1 → 2 | Phase 1 trivially passes (empty position list); promotes to phase 2 as soon as elapsed ≥ 5 s             |
| Open position exists in PG but not on venue          | 1     | Strategy subscribes to the instrument; first mark-price update reveals position is gone; PositionReconciler emits corrective action; phase still progresses |
| Sidecar down during phase 2                          | 2     | A-6 fallback to direct Binance fires (loud WARN); sidecar.get_cache_age_s() returns staleness; phase-3 promotion **blocked**; OpsAlert at 600 s stuck-phase watchdog |
| Sidecar comes back stale during phase 3              | 3     | No regression; OpsAlert fires; operator decides whether to manual-restart to re-enter the boot sequence cleanly |
| Indicator preload fails mid-phase-2                  | 2     | Phase-3 promotion **blocked**; phase-2 stuck watchdog at 600 s emits OpsAlert; operator can `pg-marketdata`-rebuild and re-run preload |
| Operator triggers `force_exit` during phase 1        | 1     | Force-exit callback is wired before any phase-promote logic — accepted immediately; existing `register_force_exit_callback` flow applies |
| Strategy crashes during phase 1                      | n/a   | A-11 supervisor counts the restart; Docker recreates; new boot enters phase 0 again                       |

---

## 9. Risks + open questions

### 9.1 Risks

- **Risk: the 5 s phase-1 budget may not be enough on a slow host.** Mitigation: the lower bound is a `cfg.b0_phase1_min_dwell_s` knob (default 5.0); operator can raise to e.g. 15 s if measurements show phase 1 routinely exceeding 5 s with no completion signal. The 5 s number is design-target, not hard contract.
- **Risk: introducing a new boot-phase concept adds cognitive load for new strategy authors.** Mitigation: the `demo_strategy/DemoStrategy_NT.py` template is updated in B.0.1 to show the canonical four-edit pattern; the `STRATEGY_AUTHORING_GUIDE.md` gets a `§B.0 Boot phases` section. Phase 1 → 3 is a one-time concept to learn; once learned, every strategy uses the same shape.
- **Risk: phase 2 indicator buildup may not finish by T+60s on a strategy with many indicators (e.g. S11 NS4DCA).** Mitigation: phase-3 promotion is gated on actual indicator-rebuild completion, not on the 60 s floor. The 60 s is a lower bound; if it takes 90 s, phase 3 starts at 90 s — the strategy just stays in phase 2 a bit longer (which is safe; phase 2 already honors SLs and accepts force_exit).
- **Risk: the phase-promote timer adds another scheduler entry (today: heartbeat + reconciliation + each strategy's own timers).** Mitigation: 250 ms cadence × ~60 s total polling window × 10 strategies = 600 timer fires per restart event. Negligible vs the ~5,000+ Binance API requests during the same window.

### 9.2 Open questions (for user review)

1. **Phase 1 dwell — hard or soft floor?** Today the design says "elapsed ≥ 5 s OR per-symbol subscription confirmation". Some strategies have zero open positions on restart; do we still want to dwell 5 s in phase 1 (giving NT-core data engine time to fully spin up) or jump to phase 2 immediately? Recommendation: keep the 5 s floor — it gives NT-core time to register all the post-build hooks without strategy code running concurrently.

2. **Phase 0 retry policy — 3 retries × 2 s, then exit(2)?** Or should we use the same exponential backoff as A-6's fee-tier retry (`NS PR #13`)? Recommendation: 3 × 2 s linear is enough — if PG is down longer than 6 s during a recreate, the strategy SHOULD exit(2) and let the supervisor handle it. We don't want long retry windows here.

3. **Should phase 3 → 2 regression ever be allowed?** Today: no, it's strictly forward. Alternative: if sidecar staleness exceeds 1 h after phase 3, downgrade to phase 2 (disables new entries) until sidecar recovers. Recommendation: keep forward-only for B.0.1 — operator can restart the strategy explicitly if they want a clean boot. Bidirectional phase transitions complicate the state-machine proof and add test surface area without clear value.

4. **Does B.0.1 ship as a single PR per strategy, or one big PR with the shared module + all 10 strategies?** Recommendation: one PR for the `shared/b0_boot_phase.py` module + `run.py` wiring + `demo_strategy` template. Then per-strategy migration PRs follow the B.2 / B.3 LD-21 order (S6 → ... → S11). This keeps the rollback unit per-strategy (LD-31).

5. **Should we add a Telegram-relay `/boot_phase <strategy>` query so operators can see live phase state from chat?** Cheap to add (read `_b0_phase` over the existing heartbeat poll). Recommendation: yes, but defer to a post-B.0.1 polish PR — not load-bearing for the safety guarantee.

---

## 10. Out-of-scope for B.0 + B.0.1

These items are NOT B.0's responsibility, even though they are sometimes confused with it:

- **WebSocket-exclusive reconciliation polling** (canonical plan §5 IMP-3). Distinct improvement; depends on B.0's state machine to know when full-universe polling is permitted. Lands as a separate task, blocked by B.0.1.
- **Strategy migration to composed services** (canonical plan §5 B.2 / B.3 LD-11). Independent of B.0; both can ship in parallel.
- **Pydantic Settings singleton** (canonical plan §5 B.1.T1). Independent.
- **`ntv3` CLI** (canonical plan §5 B.1.T2). Independent.

---

## 11. Why this ships before B.1 — SUPERSEDED 2026-06-04

> **SUPERSEDED 2026-06-04 — DO NOT FOLLOW.** This section was drafted on 2026-06-01 when the work was sequenced BEFORE B.1. On 2026-06-04 the operator reclassified the work as Phase D (post-B+). Phase D does NOT proceed in parallel with B.1; Phase D begins only AFTER Phase B+ is signed off. The runtime-safety rationale (closing the unattended-position window) remains valid as the WHY of Phase D's existence — it just no longer drives pre-B sequencing. Prose below is preserved as historical forensic record only.

~~The canonical plan's B.1 (Pydantic Settings singleton + CLI MVP + dataclass-as-truth + parity harness) is preparatory tooling — useful for the strategy-migration cohort in B.2 / B.3, but not a runtime safety guarantee for today's fleet. B.0 is a runtime safety guarantee for the fleet running RIGHT NOW. If a real-money cutover happens before B.0 ships, every container restart exposes the operator to the unattended-position window (30–60 s today, in the worst case longer if Binance returns -1003 storm). B.0 closes this window to ≤ 5 s without any new tooling. B.0.1's implementation can proceed in parallel with B.1.T1 once this design is approved — the surfaces are independent.~~

---

## 12. Sign-off + next steps — SUPERSEDED 2026-06-04

> **SUPERSEDED 2026-06-04 — DO NOT FOLLOW.** This section was the "next user actions" sequence at design-ship time (2026-06-01). All three actions were taken in 2026-06-01 / 2026-06-02: design approved; B.0.1 shared module shipped via NS PR #16; the 5 open questions in §9.2 were answered. Phase D rewrite (canonical plan §7.2's 5 named fixes) governs all future actions. Prose below is preserved as historical forensic record only.

~~This document is the DESIGN ship for B.0. The next user actions:~~

1. ~~Review §2 (state machine), §3 (lifecycle hook map), §5 (PG-down handling), §9 (risks + open questions).~~
2. ~~Answer the 5 open questions in §9.2.~~
3. ~~Approve or request revision.~~

~~On approval, B.0.1 (implementation) opens a fresh branch `b0-1-impl-safety-first-boot` and lands the four touchpoints in §7. Until then, this branch carries only the design memo + test scaffold.~~
