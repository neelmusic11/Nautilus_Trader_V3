# User Position Injection — `[3.1.18]` Plan

**Status**: DESIGN — awaiting go/no-go before Phase 1 implementation.
**Authored**: 2026-05-10 after operator request for manual position-sizing intervention inside live strategies.
**Goal**: Let the operator inject a manual position (add-to-existing OR new-entry) into a running strategy via NUI or CLI, such that the strategy adopts it as its own and exit/reentry logic operates unchanged.

---

> **Version-number note.** User originally requested this doc be filed under `[3.1.17]`. `[3.1.17]` shipped 2026-05-08 (audit hardening + canonical fast-install — see `CHANGELOG.md`). This doc is therefore filed under the next available version `[3.1.18]`. The Binance Signing Unification epic (`docs/sys_docs/SIGNING_UNIFICATION_PLAN.md`) is also undated post-`[3.1.17]` — if both ship together, renumber accordingly.

---

## 1. Problem statement

The 4 live strategies (`ns4dca-ctl`, `s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho`) currently size positions purely from internal signal logic. There is no operator override path. Use cases this blocks:

- **Add-to-existing.** Strategy is long 0.5 BTC at $60k; operator views a thesis-confirming setup and wants to boost size by 0.3 BTC without waiting for the strategy's next entry trigger.
- **New entry.** Symbol is in the strategy's universe but the strategy has no signal yet; operator wants to seed a position for the strategy to manage from inception.

Both must result in a position that the strategy treats as its own — same exit logic, same reentry sizing on exit, no special-case state.

### Existing primitives we reuse (the lucky finding)

`NUIBridgeActor._execute_recon_adopt()` at `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4501-4617` already implements the hardest part: injecting a `Position` object into NT Cache so the strategy receives an `on_position_opened` event and adopts the position normally. That mechanism was built for reconciliation adoption (claiming an unmanaged exchange position back into a strategy) and is the same primitive we need here, with two additions:

1. The injection actually places a market order on Binance first (recon_adopt assumes the position already exists exchange-side).
2. Pre-trade gates run against the strategy's existing risk machinery before the order is submitted.

---

## 2. Clarified requirements (locked 2026-05-10)

| # | Decision |
|---|---|
| 1 | **Entry surfaces:** NUI button on the **strategy details page only** (strategy implicit from page) + CLI `nt-v3 inject --strategy <id> ...`. Both publish the same `inject_position` command via the existing `_queue_command` path. |
| 2 | **Scope:** add-to-existing AND new-entry. **Universe-restricted** — symbol must be in `cfg.universe` of target strategy. |
| 3 | **Risk gates:** hard-respect kill-switch / circuit-breaker, leverage cap, universe filter, signing/auth. **Bypass max-position-size cap only.** |
| 4 | **Exit/reentry semantics:** fully merged into strategy state via NT-core's native `Position` mechanics. Avg price recalculated by NT core; strategy can't tell user vs own; reentry uses strategy's normal sizing (one-shot boost, not permanent multiplier). |
| 5 | **Sizing:** user toggles between coin units (`0.5 BTC`) and USD notional (`$50,000`). Server converts notional→qty using last mark at command-handler time. |
| 6 | **Side rules:** add-to-existing must match current side; new-entry user picks side freely. |
| 7 | **Order type:** market only in v1. |
| 8 | **Auth/confirm:** NUI `ConfirmDialog` (`v3_app.jsx:58`) with severity="high" + `confirmWord` (e.g. `INJECT BTCUSDT`); one-click confirm after typing. CLI supports `--yes`. |
| 9 | **Provenance:** integrated into the existing canonical `live_trades` table (no new table) — add nullable `source TEXT DEFAULT 'strategy'` column, set to `'user_injection'` for injected fills. |
| 10 | **Backtest:** live-only in v1. |

---

## 3. Target architecture

```
┌─────────────────────┐    ┌──────────────────────┐
│  NUI strategy page  │    │   CLI nt-v3 inject   │
│  StrategyActions    │    │                      │
│  (v3_app.jsx:1538)  │    │                      │
└──────────┬──────────┘    └──────────┬───────────┘
           │                          │
           │  POST /api/v1/strategies/{sid}/inject-position
           │  { kind, symbol, side, sizing: {mode, value} }
           ▼                          ▼
       ┌───────────────────────────────────────┐
       │  manager.py (FastAPI)                 │
       │  - _require_authed (auth.py:145)      │
       │  - _require_csrf_token                │
       │  - validate payload schema            │
       │  - _queue_command(sid, "inject_       │
       │    position", payload)                │
       │    (commands.py:97)                   │
       └───────────────────┬───────────────────┘
                           │
                           ▼
              ┌──────────────────────────┐
              │  PG: nui_commands table  │
              │  status='pending'        │
              │  + audit_log entry       │
              └──────────────┬───────────┘
                             │
                             │  command reaper polls
                             ▼
       ┌─────────────────────────────────────────┐
       │  NUIBridgeActor (per strategy)          │
       │  _on_nui_command  (nui_bridge_actor.py  │
       │                    :4068)               │
       │                                         │
       │  NEW: case "inject_position":           │
       │    1. Resolve qty (coin vs notional)    │
       │    2. Run gate suite via SLGateMixin    │
       │       - skip max-pos-size check         │
       │    3. Submit market order via NT-core   │
       │       Strategy.submit_order(...)        │
       │       with tags={"source":"user_       │
       │       injection","injection_id":...}    │
       │    4. Mark command status='processing'  │
       │       in nui_commands                   │
       └─────────────────┬───────────────────────┘
                         │
                         │  Binance acks fill
                         ▼
       ┌─────────────────────────────────────────┐
       │  Strategy actor (NT-core native)        │
       │  on_order_filled → on_position_opened   │
       │  /modified                              │
       │                                         │
       │  Strategy state updates as if it had    │
       │  decided the trade itself. No code      │
       │  change in strategy logic.              │
       └─────────────────┬───────────────────────┘
                         │
                         │  via _project_cache_to_pg
                         │  (nui_bridge_actor.py:2807)
                         ▼
       ┌─────────────────────────────────────────┐
       │  PG: live_trades table                  │
       │  + NEW source='user_injection' column   │
       │  (postgres/init/36_*.sql)               │
       │                                         │
       │  For audit / P&L attribution.           │
       │  Behavior identical to source='strategy'│
       └─────────────────────────────────────────┘
```

### Why this shape

- **No strategy code changes.** Strategy adopts the position via standard `on_position_opened` because the order was placed via `Strategy.submit_order()` — which the strategy will see as its own submission (because the bridge actor calls into the strategy's submit path; not by injecting a fake `Position` like recon_adopt does).
- **Bridge actor is the right home.** It already owns the command vocabulary (`_on_nui_command` switch at `nui_bridge_actor.py:4068`), already runs alongside the strategy, already has access to NT-core Cache and `submit_order` via the strategy reference.
- **PG-mediated command flow** matches existing `pause`/`resume`/`reload_config` etc. — no new infra. The reaper handles retry / dedup / audit.
- **Provenance via a single column** keeps WS-2.1 log-truth invariants intact: the row is MANAGED from inception (the strategy's `submit_order` issued it), so no EXTERNAL→MANAGED transition, no prune-flag risk.

---

## 4. Implementation — 5 phases, ~3.5d

### Phase 1 — Strategy-side command handler + gate suite *(1d)*

**Files to touch:**

- `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4068` — extend `_on_nui_command` with `case "inject_position":` branch
- `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` (new method) — `_execute_inject_position(command_id: int, payload: dict) -> None`
- `Nautilus_Strategies/strategies/shared/sl_gate_mixin.py:309` — extend `_sl_entry_blocked()` with optional `bypass: set[str] = None` param so injection path can skip `"max_position_size"` while keeping all other gates

**Logic for `_execute_inject_position`:**

```
1. Validate payload schema (kind, symbol, side, sizing).
2. Resolve target strategy + symbol:
   - assert symbol in self.strategy.cfg.universe → else fail with "out_of_universe"
3. Determine current position state via NT Cache:
   - cache.position_for_instrument(instrument_id)
4. Validate side rules:
   - kind="add": current pos must exist AND side must match → else fail "side_mismatch"
   - kind="new": current pos must be None or flat → else fail "already_open" (suggest add)
5. Resolve qty:
   - sizing.mode="coin": qty = sizing.value
   - sizing.mode="usd":  qty = sizing.value / self._last_mark(symbol)
   - quantize to instrument's lot_size
6. Run gate suite:
   - blocked, reason = self.strategy._sl_entry_blocked(canon, bypass={"max_position_size"})
   - if blocked → fail with reason
   - check circuit_breaker state != HALTED  → else fail "circuit_halted"
   - check leverage_after = (current_notional + injection_notional) / equity ≤ cfg.max_leverage → else fail
7. Submit order via strategy:
   - order = self.strategy.order_factory.market(
         instrument_id=iid, order_side=side, quantity=qty,
         tags=["source=user_injection", f"injection_id={uuid}"])
   - self.strategy.submit_order(order)
8. Update nui_commands row:
   - status='processing', result_payload={"order_id": order.client_order_id, "qty": qty, "est_fill_px": mark}
9. The reaper will mark status='done' when on_order_filled fires (existing flow).
```

**Tests:**
- `tests/strategies/shared/test_inject_position.py` — unit tests with mocked NT cache + order factory
  - `test_add_to_existing_happy_path`
  - `test_new_entry_happy_path`
  - `test_out_of_universe_rejected`
  - `test_side_mismatch_rejected_for_add`
  - `test_already_open_rejected_for_new`
  - `test_circuit_halted_blocks_injection`
  - `test_leverage_cap_blocks_injection`
  - `test_max_position_size_bypassed`
  - `test_usd_notional_to_qty_conversion`
  - `test_qty_quantized_to_lot_size`
  - `test_g2_funding_gate_still_enforced`
  - `test_kill_switch_blocks`

### Phase 2 — Backend REST endpoint *(0.5d)*

**Files to touch:**

- `NT-V3/nui/manager/manager.py` — new endpoint after line 2233:
  ```
  @app.post("/api/v1/strategies/{sid}/inject-position")
  async def inject_position(
      sid: str,
      payload: InjectPositionRequest,
      _: dict = Depends(_require_authed),
      __: None = Depends(require_csrf_token),
  ): ...
  ```
- `NT-V3/nui/manager/models.py` (or wherever Pydantic models live) — new `InjectPositionRequest` schema
- Endpoint body: validate payload, call `_queue_command(sid, "inject_position", payload.dict(), source="web_ui_v3", actor=user_id)` from `commands.py:97`

**Tests:**
- `tests/nui/manager/test_inject_position_endpoint.py`
  - auth required (401 without token)
  - csrf required (403 without token)
  - schema validation rejects malformed payload
  - happy path queues command + returns command_id
  - audit log row written

### Phase 3 — CLI tool *(0.5d)*

**Files to touch:**

- `NT-V3/nui/manager/cli/inject.py` (new file, `touch` first per global rules)
- `NT-V3/nui/manager/cli/__init__.py` — register `inject` subcommand

**Usage:**

```
nt-v3 inject --strategy s1-vd --symbol BTCUSDT --side BUY --kind add --qty 0.3
nt-v3 inject --strategy s1-vd --symbol ETHUSDT --side SELL --kind new --notional 25000 --yes
```

Wraps the REST endpoint. Without `--yes`, prompts: `Inject 0.3 BTCUSDT BUY into s1-vd? [y/N]`.

**Tests:**
- `tests/nui/manager/cli/test_inject_cli.py` — argument parsing, server roundtrip with mocked HTTP

### Phase 4 — NUI form + modal *(1d)*

**Files to touch:**

- `NT-V3/nui/manager/static/v3/components/v3_app.jsx:1538` (`StrategyActions` grid) — new "Inject Position" button (severity="med" placement, distinct from "Emergency close")
- `v3_app.jsx` (new component, same file) — `InjectPositionForm` modal:
  - Symbol dropdown (filtered by `s.universe` ∩ live)
  - Kind toggle: Add to existing / New entry (radio) — auto-detect from current position
  - Sizing: qty input + unit toggle (Coin / USD)
  - Side: only shown if kind="new" (locked to current pos side if kind="add")
  - On submit → `ConfirmDialog` (existing, line 58) with:
    - severity="high"
    - confirmWord=`"INJECT " + symbol`
    - effects=["Place market order via Binance", "Strategy will adopt as own position", "Provenance logged to live_trades.source"]
    - description shows derived qty, notional, est. mark price
- `v3_app.jsx` `onAction` handler — POST to `/api/v1/strategies/{sid}/inject-position`, show toast on response

**Style:** match Obsidian/Pebble theme via existing CSS classes (`.ctl-row`, `.ctl-grid`, `.btn-primary`, `.btn-warning`).

**Verification:** Playwright auto-screenshot per `~/.claude/CLAUDE.md` UI Verification Chain. Flow class `position_injection`, screenshots before+after every click, after every other action. Verify in dev container against `s1-vd` running with `BTCUSDT` in universe.

### Phase 5 — PG schema + rollout *(0.5d)*

**Files to touch:**

- `NT-V3/postgres/init/36_position_source_column.sql` (new, follows numbering convention of existing `35_audit_log_immutability.sql`):
  ```sql
  ALTER TABLE live_trades
    ADD COLUMN source TEXT NOT NULL DEFAULT 'strategy'
    CHECK (source IN ('strategy', 'user_injection'));

  CREATE INDEX idx_live_trades_source
    ON live_trades(source) WHERE source != 'strategy';

  COMMENT ON COLUMN live_trades.source IS
    'Provenance flag. Default strategy = system-decided. user_injection = operator-initiated via NUI/CLI per [3.1.18].';
  ```
- `NT-V3/postgres/rollback/36_position_source_column.rollback.sql`:
  ```sql
  DROP INDEX IF EXISTS idx_live_trades_source;
  ALTER TABLE live_trades DROP COLUMN IF EXISTS source;
  ```
- `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:2807` (`_project_cache_to_pg`) — read injection provenance from order tags, include in `live_trades` insert

**Rollout sequence:**

1. Apply schema migration to dev PG, smoke test `_project_cache_to_pg` writes still pass with the new column
2. Deploy `s1-vd` container with new bridge code (lowest blast radius — single-symbol strategy)
3. Operator-only NUI flag toggle gates the button to `s1-vd` only initially
4. Inject 1× synthetic small position ($100 notional) on `s1-vd`, verify:
   - Strategy `on_position_opened` fired
   - `live_trades.source = 'user_injection'` row written
   - Position appears in NUI overview alongside strategy-decided positions
   - Strategy's normal exit logic closes it on next exit signal
5. 24h soak with no real injections, watch for regressions in normal trading
6. Enable for `at-v11-ho`, soak 24h
7. Enable for `s1-vd-v12-bidir` and `ns4dca-ctl`

---

## 5. Risks + edge cases

| # | Risk | Mitigation |
|---|---|---|
| R1 | **Race**: strategy decides its own entry on the same symbol while injection is in-flight. Result is two orders, one strategy + one injection. | Acceptable — strategy submission would have happened anyway. NT-core position aggregation merges them. Document this in the operator UI ("strategy may also enter on its own — this is additive"). |
| R2 | **Order rejection by Binance** (insufficient margin, IP block, key rotation). | Order rejection event fires `on_order_rejected` (logged by `OrderLifecycleMixin` at `order_lifecycle_mixin.py:60`). Bridge marks `nui_commands.status='failed'` with `result_payload={"binance_error": ...}`. NUI shows error toast. |
| R3 | **Slippage** on volatile symbols — operator types `0.5 BTC` at mark $60k, fills at $60.3k. | Confirm dialog shows `est. fill px = mark`. Operator accepts slippage by confirming. Post-fill `live_trades.entry_price` shows actual fill — auditable. |
| R4 | **Lot-size rounding** when converting USD notional → qty. | Quantize to instrument lot_size in step 5 of `_execute_inject_position`. Show rounded qty in confirm dialog so operator knows what's actually submitted. |
| R5 | **Universe drift** — operator adds symbol via injection that strategy then loses signal coverage on after a config reload. | Out of scope — universe changes already require operator action; strategy will continue managing the position via its non-symbol-specific exit logic (trailing stop, time exit). Document. |
| R6 | **Double-submit** — operator clicks confirm twice. | NUI: dialog disables button on submit (existing pattern). Backend: `_queue_command` returns existing command_id if duplicate request_id submitted within 5s window — add idempotency key (request UUID generated client-side). |
| R7 | **WS-2.1 log-truth invariant** — bridge filter currently admits orders matching rule a/b. Injection orders are placed via the strategy's own `submit_order` so they emit normal NT events; filter should admit naturally. | **Verify in Phase 1 testing** — instrument the bridge filter to log when an `injection_id`-tagged order arrives, confirm rule-a admit. If filter rejects, escalate — but this is the same pre-flight any normal strategy-decided order goes through, so should be fine. |
| R8 | **Reconciliation interaction** — injection-placed position landing during a `position_check_interval_secs` tick could trigger Path B ambiguity. | Position-check scoping fix shipped 2026-05-04 (`feedback: project_nt_v3_position_check_scoping.md`) — runner wires `reconciliation_instrument_ids` from universe∪PG-claims, so injected position is in scope from the moment its row hits `live_trades`. Should be fine. Smoke-test in Phase 5. |
| R9 | **Signing path** — `[3.1.18]` may ship before signing-unification (`SIGNING_UNIFICATION_PLAN.md`). Injection orders go via NT-core `submit_order` → NT-core's own `BinanceHttpClient` (path 1), not `strategies/shared/signing.py` (path 2). | No interaction — injection uses path 1 from day one. Signing unification is a separate concern. |

---

## 6. Test plan

### Unit (Phase 1)
- `tests/strategies/shared/test_inject_position.py` — 12 tests covering happy paths + every reject path (see Phase 1 above).

### Integration (Phase 1+2 combined)
- `tests/integration/test_inject_position_e2e.py`:
  - Spin up dev `s1-vd` container with mock Binance
  - POST to `/api/v1/strategies/s1-vd/inject-position`
  - Assert: command queued → bridge picks up → mock Binance order placed → `on_position_opened` fires → `live_trades.source='user_injection'` row visible

### UI (Phase 4)
- Playwright auto-screenshot flow `position_injection/happy_path/`:
  - 001_open_strategy_page.png
  - 002_before_click_inject.png / 003_after_click_inject.png (form opens)
  - 004_filled_form.png
  - 005_before_click_submit.png / 006_after_click_submit.png (confirm dialog opens)
  - 007_typed_confirm_word.png
  - 008_before_click_confirm.png / 009_after_click_confirm.png (request fires)
  - 010_toast_success.png
  - 011_position_visible_in_overview.png
- Reject-path flows: `position_injection/out_of_universe/`, `position_injection/side_mismatch/`, `position_injection/circuit_halted/`

### Manual smoke (Phase 5)
- Inject `$100` BTCUSDT BUY add into `s1-vd` (already long on dev) → verify position size increases, strategy state shows merged position, exit on next signal closes everything.
- Inject `$100` ETHUSDT BUY new into `at-v11-ho` (assuming ETHUSDT in universe) → verify new position opens, strategy receives `on_position_opened`, normal exit logic engages.

---

## 7. File:line reference index

| Component | Path | Line | What |
|---|---|---|---|
| `_on_nui_command` switch | `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` | 4068 | Add `case "inject_position":` |
| `_execute_recon_adopt` (reference) | `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` | 4501 | Pattern to mirror for `_execute_inject_position` |
| `_project_cache_to_pg` | `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` | 2807 | Extend to write `source` column |
| `SLGateMixin._sl_entry_blocked` | `Nautilus_Strategies/strategies/shared/sl_gate_mixin.py` | 309 | Add `bypass` param |
| `OrderLifecycleMixin` | `Nautilus_Strategies/strategies/shared/order_lifecycle_mixin.py` | 60 | Already logs rejections; no change needed |
| `signing.py` | `Nautilus_Strategies/strategies/shared/signing.py` | 64 | Not touched — injection uses NT-core signing path |
| `nui_commands` table | `NT-V3/postgres/init/` (existing) | — | Reuse existing schema |
| `live_trades` table | `NT-V3/postgres/init/11_trading_ops_schema.sql` | 12 | Add `source` column via new migration `36_*.sql` |
| `_queue_command` | `NT-V3/nui/manager/commands.py` | 97 | Reuse — pass `command="inject_position"` |
| `_require_authed` | `NT-V3/nui/manager/auth.py` | 145 | Reuse for endpoint |
| Strategy action endpoint pattern | `NT-V3/nui/manager/manager.py` | 2213 (`pause`) | Mirror for `inject-position` after line 2233 |
| `StrategyActions` grid | `NT-V3/nui/manager/static/v3/components/v3_app.jsx` | 1538 | Add "Inject Position" button |
| `ConfirmDialog` component | `NT-V3/nui/manager/static/v3/components/v3_app.jsx` | 58 | Reuse with severity="high" + confirmWord |

---

## 8. Open items requiring decision before Phase 1

1. **Idempotency key.** Client-generated UUID per submit, or server-generated and returned to client for retry? Default: client-generated, included in payload as `request_id`.
2. **Confirm-word format.** `INJECT BTCUSDT` vs `INJECT 0.5 BTCUSDT` (more specific, harder to fat-finger)? Default: include qty.
3. **Audit log retention.** `nui_commands` rows persist; do injection rows need a longer retention than other commands? Default: same retention.
4. **NUI button gating.** Per-strategy toggle (config flag) to disable injection on specific strategies? Default: enabled for all 4 from Phase 5; add config gate later only if a strategy needs to be explicitly opt-out.
5. **CLI auth.** CLI uses same JWT as NUI (token in `~/.nt-v3/credentials`) or separate API key? Default: reuse JWT, document env var `NT_V3_TOKEN` as fallback.

---

## 9. Out of scope (v1)

- **Limit / stop / OCO order types.** Market only.
- **Backtest replay** of scripted injections in `BacktestNode`. Live runtime only.
- **Partial close** of injected portion separately from strategy-decided portion. Once merged, the position is one — strategy decides when to close all of it.
- **Multi-leg / basket injection.** One strategy, one symbol, one side per command.
- **Cross-strategy injection from portfolio page.** Strategy details page only.
- **Reverse / flip** injection on existing position. Side mismatch → rejected; operator must close first.

---

## 10. Success criteria

- All 5 phases shipped, CHANGELOG `[3.1.18]` entry written.
- One synthetic injection on `s1-vd` confirmed end-to-end (NUI → Binance → strategy adoption → exit).
- 24h soak on each of 4 strategies with no regressions in normal trading.
- Playwright auto-screenshot flow `position_injection/happy_path/` green.
- Operator can describe the flow without referring to docs (UX is self-explanatory).
