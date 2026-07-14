# Data-domain conformance register (T-P2-12)

> **Status:** register + conformance gate. Deliverable of ticket **T-P2-12** (`docs/PLAN_P2_DB_INTEGRITY.md` §P2-12, `docs/PLAN_FINAL_P1_P2_TICKETS.md` T-P2-12).
> **Live mapping verified:** 2026-07-14 against the running cluster (`nt-v3-postgres`, alembic head `010_drop_order_attempts_cluster`).
> **Machine-checked by:** `tests/test_p2_data_domain_conformance.py` (file-based; runs in CI without a live DB).
> **Operator gates closed here:** Q-P2e, Q-P2f, Q-P2g, Q-P2h (2026-07-14) — see [§4](#4-operator-gate-decisions).

The system's Mission enumerates **five data domains**. This register maps each to the tables that
satisfy it on the live schema, states the type/retention invariants that make the mapping true, and
records the operator decisions that bound its scope. It is the single reference for "where does the
system keep X, and in what form" — and the conformance test is its regression guard: if a later
change reverts a money column to float, un-drops a legacy command shadow, or converts a
deliberately-preserved NT nanosecond stamp, exactly one assertion in the test turns red.

---

## 1. The invariant taxonomy

Two type invariants recur across the domains; keeping them distinct is the whole point of the
register:

- **Position money → `NUMERIC(20,8)`.** Anything that is an amount of money attributable to a
  position or strategy PnL — prices/quantities/fees/PnL/equity — is exact decimal, never binary
  float. Established by **T-P2-03** (live_trades), **T-P2-04** (operational equity), enforced going
  forward by this register's test. Binary float silently rounds fractional cents and compounds over
  a fill history; `NUMERIC` does not.
- **Market data → `double precision` is acceptable, by design.** Raw OHLCV/funding-rate/market-cap
  feeds are inputs to indicators, not position ledgers; float precision is fine and converting the
  multi-million-row market-data tables to `NUMERIC` buys nothing. The boundary is **money vs
  market-data**, not "float is bad everywhere" (Q-P2f).
- **Timestamps — two conventions, both deliberate.** NT-engine model tables keep the engine's
  `BIGINT` nanosecond-epoch stamps (clock fidelity); application/log/command tables were
  standardized to `timestamptz` by **T-P2-05**. Neither is float-epoch anymore. The register's test
  guards that T-P2-05 did **not** touch the NT ns-epoch carve-outs.

---

## 2. The five domains — live mapping (verified 2026-07-14)

Row counts are the 2026-07-14 snapshot; several operational tables are schema-ready but empty on the
demo cluster (no live events yet), which is expected and not a gap.

### (a) Binance raw market data

| Table | Rows | Money/type notes |
|---|---:|---|
| `candles` (1m) | 4,264,835 | OHLCV = `double precision` — **market data, by design (Q-P2f)** |
| `candles_5m` | 16,300,052 | OHLCV = `double precision` — market data |
| `funding_rates` | 513,924 | funding-rate feed (market data, not position funding — that's domain (e)) |
| `market_caps` | 200,380 | ranking/universe input |
| `instruments` | 784 | contract metadata |

- **Freshness:** auto-updated by the `binance-data-updater` loop; strategy boot is freshness-gated
  (`run.py` market-data readiness check).
- **Per-strategy customizable subscription** (Mission wording) is expressed in **per-strategy YAML
  config** (universe/subscription), loaded at boot — **not** a schema table. Kept as-is (Q-P2e).

### (b) Live trades — Binance is the source of truth

| Table | Rows | Notes |
|---|---:|---|
| `live_trades` | 93 | venue-truth projection; **8 money columns dual-written to `_num NUMERIC(20,8)`** (T-P2-03); legacy float columns retained for read-compat, `_num` is canonical |
| `order_events` | 953 | per-order lifecycle; NT `BIGINT` ns-epoch stamps preserved |
| `reconciliation_log` | 0 | bridge↔venue recon audit (empty on demo; schema-ready) |
| `strategy_instrument_claims` | 0 | per-strategy instrument ownership ledger |

- **Truth model:** enforced by bridge reconciliation + NT-core reconciliation; the money-type fix is
  T-P2-03; the reconcile-swallow gap is tracked under Phase 4 (out of scope here).
- **NT-core alignment:** `live_trades` is a projection of NT's `Cache` position snapshots
  (`cache/cache.pyx`) — custom PG projection, no NT-native PG schema exists.

### (c) Per-strategy logs from inception

| Table | Rows | Notes |
|---|---:|---|
| `nui_logs` | 4,580 | per-strategy application logs |
| `order_events` | 953 | (shared with domain (b)) |
| `events` | 402 | unified event stream (Plan 14 S3 consolidation) |
| `nui_audit_log` | 1,217 | **hash-chained**, immutable operator/command audit trail |

- **Retention:** these log tables fall under different by-design treatments — `order_events` under
  archive-gated verify-before-destroy trim, `nui_logs`/`events` under the hard-DELETE prune / ring
  buffer, `nui_audit_log` immutable (never trimmed). See [§3](#3-retention-split-by-design) (Q-P2g
  confirmed). "From inception" is bounded by whichever treatment applies — intentional.

### (d) User-command table, full history

| Table | Rows | Notes |
|---|---:|---|
| `nui_commands` | 0 | **canonical** command table — lifecycle / correlation / idempotency (empty on demo; schema-ready) |
| `nui_audit_log` | 1,217 | immutable hash-chained history of command effects |

- **Fully satisfied.** The two legacy command **shadows** that used to split command history —
  `commands` and `command_log` — were dropped by migrations **009** and **008** (Wave 4). There is
  now exactly one command table plus the immutable audit chain. The register's test guards that both
  drops stay in place.

### (e) Per-strategy PnL — real, fees-excluded-and-adjustable, funding accounted

| Concern | Table.column(s) | Status |
|---|---|---|
| Realized/fee PnL | `live_trades.pnl_usdt_num`, `fee_usdt_num` = `NUMERIC(20,8)` | ✅ exact (T-P2-03) |
| Equity / drawdown | `equity_snapshots.equity`, `open_pnl` = `NUMERIC(20,8)`; `drawdown_pct` = `double` (a ratio) | ✅ (T-P2-04) |
| Portfolio stats | `portfolio_stats.stat_value` = `double precision` | **polymorphic by design** — holds Sharpe/Sortino ratios as well as money; excluded from the money-conversion set |
| Funding | `funding_adjustments.pnl_change`/`cumulative_pnl` = `NUMERIC(20,8)`; `ts_event`/`ts_init` = `BIGINT` ns-epoch | **schema READY, path DORMANT** — see below |
| Manually adjustable | *(none — no schema affordance)* | **DEFERRED (Q-P2h)** — see [§4](#4-operator-gate-decisions) |

- **Funding is schema-ready but dormant at the root.** The writer is wired
  (`nui_bridge_actor.py:1502` handles NT `PositionAdjusted` → `_insert_funding_adjustment` at
  `:6017`), and NT core defines the `PositionAdjusted` event
  (`nautilus_core/nautilus_trader/model/events/position.pyx`). But the **Binance adapter never emits
  `PositionAdjusted`** (`grep generate_position_adjusted nautilus_core/.../adapters/binance/` = zero
  hits), so no row is ever produced from live funding. Emission via an income-poller is **Phase 5**
  (accounting behavior, not schema) — this ticket only pins the schema readiness (`NUMERIC` amounts +
  preserved `BIGINT` ns-epoch) and the P2-02a idempotency constraint (`44_funding_adjustments_unique.sql`).

---

## 3. Retention — split by design (Q-P2g confirmed)

Q-P2g confirms retention is **split by data class** — this is the by-design policy, not an open
question. This register records the *split*; the runtime mechanics (schedules, per-table retention
windows, archive format, the current Storage-Tiering stage, and the authoritative per-table class
assignment) live in `docs/sys_docs/STORAGE_TIERING.md`, `scripts/hot-tier-trim.sh`, and
`scripts/cold-archive.sh` and are **deliberately not restated here** — they evolve, and a data-domain
register that duplicated them would go stale.

The three by-design retention treatments:

| Treatment | Principle | Representative tables | Authoritative source |
|---|---|---|---|
| **Archive-gated trim** (verify-before-destroy) | a partition is `DELETE`d only after `cold_archive_log` records its checksummed cold copy; the `hot-tier-trim.sh` §4f pre-flight `LEFT JOIN cold_archive_log` **aborts** (rc + alert) if any eligible partition is un/under-archived | high-volume time-series: market data (`candles`, `candles_5m`, `funding_rates`) + trade history (`live_trades`, `order_events`, `reconciliation_log`). `portfolio_stats` is archived-but-**never trimmed** (persistent, user-override carve-out) | `scripts/hot-tier-trim.sh`, `scripts/cold-archive.sh`, `postgres/init/31_cold_archive_log.sql`, `docs/sys_docs/STORAGE_TIERING.md` |
| **Hard-DELETE prune** (no archive) | bounded-window: high-volume, low-cold-value rows are deleted outright once aged/terminal, no cold copy | age/terminal prune of `equity_snapshots`, `notification_events`, `events`, terminal-state `nui_commands`; `nui_logs` via a per-strategy SDK ring buffer | `postgres/init/42_operational_log_retention.sql:49-104`, `nui/sdk/client.py:879-903` |
| **Immutable** (never trimmed) | audit integrity: hash-chained, excluded from both trim paths by design | `nui_audit_log` | `postgres/init/42_operational_log_retention.sql` (exclusion note) |

The asymmetry is deliberate: cold-valuable, expensive-to-refetch data is never destroyed without an
archived copy (the `cold_archive_log` verify-before-destroy gate); high-volume low-cold-value
operational logs are bounded by outright deletion; the audit chain is never trimmed. Domain (c)'s
"from inception" is therefore bounded by whichever treatment a given log table falls under (e.g.
`order_events` under archive-gated trim, `nui_logs` under the ring buffer) — intentional, and the
authoritative per-table window is in `STORAGE_TIERING.md`.

---

## 4. Operator gate decisions (2026-07-14)

| Gate | Question | Decision |
|---|---|---|
| **Q-P2e** | Per-strategy customizable data subscription — add a schema table? | **No — keep YAML-driven.** Subscriptions live in per-strategy YAML config; a table would duplicate working config. |
| **Q-P2f** | Extend the no-float (money) rule to raw OHLCV price columns? | **No — document the boundary.** OHLCV is market data feeding indicators; float is acceptable, and converting the multi-million-row candle tables buys nothing. The no-float rule targets **position money** only. |
| **Q-P2g** | Confirm the by-design split retention? | **Confirmed as-is** — market-data archive-then-trim vs operational hard-DELETE (see [§3](#3-retention-split-by-design)). No code change. |
| **Q-P2h** | Build a manual-PnL-adjustments table now? | **Deferred to a dedicated ticket.** Building it is a live DDL apply (a new `NUMERIC(20,8)` table + migration + boot-gate + UI/command wiring) — out of scope for this docs+test ticket. Shape recorded below so the deferred requirement stays tracked. |

### Deferred — recommended manual-PnL affordance (Q-P2h)

Mission (e) requires PnL be **manually adjustable**. There is no affordance today. The recommended
future shape is an **append-only** table that **never mutates the venue-truth projection** (so the
`live_trades` reconciliation stays untouched and every manual adjustment is auditable):

```
pnl_manual_adjustments (
    id          BIGSERIAL PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    trade_id    TEXT NULL,              -- NULL = strategy-level adjustment
    amount      NUMERIC(20,8) NOT NULL, -- position money → NUMERIC per §1
    currency    TEXT NOT NULL,
    reason      TEXT NOT NULL,
    operator    TEXT NOT NULL,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now()
)
```

Aggregate reads would sum `live_trades.*_num` **plus** `pnl_manual_adjustments.amount`. This lands as
`postgres/init/55_pnl_manual_adjustments.sql` + an alembic migration + UI/command wiring in the
dedicated ticket, with its own live-apply window. Until then, `test_manual_pnl_adjustment_deferral_documented`
guards that this decision stays recorded.

---

## 5. What the conformance test pins (`tests/test_p2_data_domain_conformance.py`)

The test is **file-based** — it reads the schema source of truth (`postgres/init/*.sql`,
`alembic/versions/*.py`) and this register, so it runs in CI where no live PG exists. (A live-only
test that skips on CI is a silent failure; the live mapping was verified by hand and is recorded
above + in `docs/FIX_LOG_P2.md`.)

| Test | Guards |
|---|---|
| `test_funding_adjustments_schema_ready` | (e) funding: `NUMERIC(20,8)` money + `BIGINT` ns-epoch stamps |
| `test_live_trades_money_columns_are_numeric` | (b)/(e) live_trades 8 money cols → `_num NUMERIC(20,8)` (T-P2-03) |
| `test_operational_money_columns_are_numeric` | (e) 5 operational equity cols → `NUMERIC`; `stat_value` stays polymorphic float (T-P2-04) |
| `test_timestamp_convention_preserves_nt_ns_epoch` | NT ns-epoch carve-outs survive T-P2-05 |
| `test_command_history_complete_post_legacy_drop` | (d) `nui_commands` canonical + legacy `commands`/`command_log` dropped |
| `test_data_domains_register_present_and_complete` | this register exists, covers (a)–(e), records Q-P2e/f/g/h, is linked in README |
| `test_manual_pnl_adjustment_deferral_documented` | Q-P2h deferral + recommended append-only shape stay recorded |
