# Strategy Authoring Guide

**Version:** v2.1 (Phase B+) · **Audience:** anyone adding or changing a strategy in the NT-V3 fleet · **Last updated:** 2026-06-23

> **v2.1 update (BP-003, 2026-06-20).** §6 and §7 are rewritten for the **composed-service + forwarder** model that the B-007 migrations and BP-003 shipped — the four-mixin chain is no longer the authoring target for migrated/new strategies. See §6.
>
> **v2.1 update (BP-005, 2026-06-23).** §10 adds the local hot-reload dev loop — `ntv3 dev <strategy>` runs a strategy offline against a synthetic feed and replays on every save. See §10.

> **What changed from the old way (v1 → v2).** In Phase A, adding a strategy was a four-step manual ritual — `cp` a folder, hand-edit the YAML, hand-write a Compose overlay, `docker compose up`. Every step could fail silently: a typo'd YAML key was simply ignored, a missing overlay meant the container never started, a wrong strategy-id meant two strategies fought over the same database rows. Phase B replaces three of those four steps with the `ntv3` CLI and makes every remaining step **loud-fail**: a mistake stops you at authoring time with a plain-English message, not three days later in production.
>
> This guide describes the system **as it ships at the end of Phase B+**. The composition-collapse model (BP-003, mixin chain → composed services) is in §6; the local hot-reload dev loop (BP-005, `ntv3 dev`) is in §10.

> **Status (2026-06-08).** This guide documents the **Phase B end-state** of the `ntv3` strategy CLI, assembled from NT-V3 PRs **#58** (`validate`), **#59** (`deploy`), and **#60** (`gen-template`). On a checkout that doesn't yet have all three merged, `validate`/`deploy` are stubs (exit 3) and `gen-template` is not yet a verb. This guide is intended to merge **after** #58/#59/#60 land on `main`.

---

## 1. The mental model: the dataclass is the truth

A strategy's configuration has exactly one source of truth: its **Config class**, a `msgspec.Struct` declared in the strategy's Python module (e.g. `DemoStrategyConfig`). The YAML file does not define what settings exist — it only supplies *values* for fields the Config already declares.

Two consequences follow, and they are the heart of the v2 model:

1. **`forbid_unknown_fields=True`.** Fleet Configs should set this, and a CI gate enforces it (§4, check 4). If a YAML key does not match a declared field, the strategy refuses to boot with a clear error naming the offending key — a typo can no longer be silently ignored. (Enforced both at runtime by NautilusTrader and at merge time by the gate.)

   > **Known gap (2026-06-08).** The demo template's `DemoStrategyConfig` currently ships with `forbid_unknown_fields=False`, so a freshly-scaffolded strategy **fails check 4 until you add `forbid_unknown_fields=True` to its Config class** — make that your first edit. (`DemoStrategyConfig` is also not yet in the CI forbid-coverage gate's target list; closing both is a tracked follow-up.)

2. **The template is generated, never hand-curated.** The canonical config template (`CANONICAL_CONFIG_SUPERSET.yaml`) is the *superset* of every fleet strategy's fields, produced by introspecting the live Config classes. You never hand-edit it; you regenerate it (`ntv3 strategy gen-template`). Each strategy's own YAML is a **subset** of that template — you keep the lines you need and comment out the rest.

If you remember nothing else: **change the dataclass, regenerate the template, point your YAML at the fields that exist.** Everything in this guide is downstream of that.

---

## 2. The fast path — author a new strategy with `ntv3`

This is the supported v2 workflow end to end. Run the commands from the NT-V3 repo root.

### Step 1 — scaffold from the demo template

```bash
python3 -m ntv3 strategy new --template demo --alias my_alpha --slot S99
```

This copies `Nautilus_Strategies/strategies/demo_strategy/` into a new slot, substitutes the placeholder identifiers (the camel-cased alias replaces the `DemoStrategy` token — e.g. `DemoStrategy_NT` → `MyAlpha_NT` — plus the strategy-id and directory names), and leaves a **runnable stub**. Use `--dry-run` first to see exactly what would be copied and substituted without writing anything.

- `--alias` is the snake_case logical name (`my_alpha`). It drives directory names, class names, and strategy IDs.
- `--slot` is the slot label (`S99`). If omitted, it's derived from a leading `s<digits>` prefix in the alias (e.g. `s4_ralli` → `S4`); any alias without that prefix defaults to `S99`.
- `--strategies-repo` overrides where the `Nautilus_Strategies` repo lives (defaults to `$NTV3_STRATEGIES_REPO`, then `/home/neelesh/Nautilus_Strategies`).

After scaffolding, replace the demo signal-logic methods with your alpha and tune the config YAML.

### Step 2 — validate (operates on an existing overlay)

```bash
python3 -m ntv3 strategy validate s99-my-alpha   # the overlay stem, not the snake_case alias
```

This runs the **six authoring checks** (§4) locally — the exact same checks CI runs at merge time, so you get merge feedback at authoring time. It prints one PASS/FAIL line per check; a failing check explains what is wrong and how to fix it. Fix every FAIL before moving on.

> **Heads-up on names.** `new --alias` and `deploy` take the **snake_case logical name** (`my_alpha`). `validate` takes the **overlay stem** — the `strategies.d/<stem>.yml` filename — which `deploy` produces as `<slot>-<alias-with-hyphens>` (e.g. `s99-my-alpha`). They are not the same token. If you want them to match, pin the stem with `deploy --name my-alpha` (§4 below) — overlay/service stems are hyphen-case (no underscores) — then `validate my-alpha`.

> **Ordering note.** `validate` resolves a strategy from its `strategies.d/<stem>.yml` Compose overlay, so it needs that overlay to already exist. `new` (Step 1) writes the strategy *into the strategies repo*, not the overlay — so a **brand-new** scaffold has no overlay yet. Its first validation happens as part of `deploy` (Step 4), which writes the overlay and then re-runs validate as a gate. Standalone `validate <stem>` is what you run to **re-check** a strategy whose overlay already exists (e.g. after editing its Config or YAML). So the runnable order for a fresh strategy is new → edit → deploy (validates) → iterate with validate.

Exit codes: `0` all six passed · `1` at least one check failed (a real problem to fix) · `2` could not run (unknown alias / no overlay, or an artifact would not load).

### Step 3 — keep the template in sync (only if you changed Config fields)

If you added, removed, or renamed a field on any Config class, regenerate the canonical template so it tracks the code:

```bash
python3 -m ntv3 strategy gen-template          # rewrites CANONICAL_CONFIG_SUPERSET.yaml
python3 -m ntv3 strategy gen-template --check   # CI-style: exit 1 if the committed file is stale
```

The template is a generated build artifact — regenerate it wholesale, commit the result, never hand-edit it. CI runs `--check` to guarantee the committed template never drifts from the live Configs. See §5 for how the template is structured.

### Step 4 — deploy to the demo environment

```bash
python3 -m ntv3 strategy deploy my_alpha            # prepare only: writes the overlay, prints the restart command
python3 -m ntv3 strategy deploy my_alpha --restart  # prepare AND bring the container up (rate-aware)
```

`deploy` takes the snake_case alias and writes the `strategies.d/<name>.yml` Compose overlay (stem defaults to `<slot>-<alias-with-hyphens>`, e.g. `s99-my-alpha`; override with `--name`) plus the strategy's log directory, then **re-runs validate as a gate**: if validation fails it rolls back the overlay and stops (unless you pass `--force`). By default it only *prints* the rate-aware restart command — pass `--restart` to actually run it. The strategy registers itself in the database at boot, so deploy performs no database writes. See the Operator Guide §3 for the full deploy contract and flags. `--env live` is refused in Phase B (demo only).

---

## 3. What the demo template gives you

`Nautilus_Strategies/strategies/demo_strategy/` is the canonical, copy-me starting point. It contains:

- **`DemoStrategy_NT.py`** — the strategy class plus its `DemoStrategyConfig` (`msgspec.Struct`). The class mixes in the four shared mixins (§6) in canonical order.
- **`strategy_config.yaml`** — the operator-editable YAML, organised into labelled sections: `REQUIRED` (the few fields you must change per strategy), `GATE_STACK` (copy verbatim — do not add or remove fields), `RUNTIME`, and `NUI`. Runner-level keys (`strategy_path`, `config_path`, `account`, the `nt:` engine block) sit at the top level; your strategy's own field overrides nest under the `strategy:` block (or `config:` for a couple of strategies — see §5.1).
- **`README.md`** — the per-strategy notes file.

The rule printed at the top of the demo YAML is the rule for all strategies: **only `REQUIRED` fields change per strategy; copy `GATE_STACK` verbatim.** The gate stack is uniform across the whole fleet by design, and a CI gate enforces it (§4, check 1).

---

## 4. The six authoring checks (what `validate` and CI enforce)

These are the LD-18 authoring gates. The check logic lives in one place — `nui/sdk/strategy_checks.py` — and both `ntv3 strategy validate` and the six CI gate tests call it, so local and CI verdicts can never disagree. Four checks are scoped to the strategy you name; two validate shared fleet infrastructure and are labelled `(fleet-wide)` so a failure there is understood as not specific to your strategy.

| # | Check | Scope | What it enforces |
|---|---|---|---|
| 1 | **gate uniformity** | this strategy | The strategy's YAML declares exactly the 15 canonical gate toggles (`g1_enabled`, `g2_enabled`, `g9_enabled`, …) — no more, no fewer. The gate stack is fleet-uniform; this catches a dropped or stray toggle. |
| 2 | **strategy_id derivation** | this strategy | The strategy ID the overlay/runner uses agrees with the strategy ID the Config derives. A mismatch is how two strategies end up fighting over the same database rows. |
| 3 | **MRO snapshot** | this strategy | The class's method-resolution order ends in the canonical mixin chain (§6). Catches a mixin added in the wrong order or omitted. |
| 4 | **forbid_unknown_fields** | this strategy | The Config class declares `forbid_unknown_fields=True`. This is what makes a typo'd YAML key loud-fail instead of being silently ignored. |
| 5 | **mixin signature snapshot** | fleet-wide | The public signatures of the four shared mixins match the committed snapshot. Catches an accidental change to a shared contract that would ripple across every strategy. |
| 6 | **DSN-loader uniqueness** | fleet-wide | Every PostgreSQL-touching ops service provisions its database connection string exactly once, from the canonical secret. Catches a service wired to the wrong (or a duplicate) DSN. |

A failing check from `validate` reads like: which check, what is wrong, and the one edit that fixes it. CI fails the same way on the same condition.

---

## 5. The canonical config superset template

`ntv3 strategy gen-template` produces `CANONICAL_CONFIG_SUPERSET.yaml` (committed under `Nautilus_Strategies/strategies/`). It is built by introspecting the live Config classes with NautilusTrader's own native primitive (`msgspec.structs.fields`) — there is no parallel hand-maintained schema to drift out of sync.

The template is organised into **three tiers**, so an author can see at a glance which settings are universal and which are strategy-specific:

1. **Active (uncommented).** Fields declared by **every** strategy that all share the **same** default. These are the safe, copy-verbatim core. They are live YAML.
2. **Shared-but-divergent (commented).** Fields declared by every strategy but with *different* defaults across strategies. These are commented out with a per-strategy annotation (`# varies by strategy (keep each strategy's own): 0.12=S1; 0.2=S4` — values are rendered with Python `repr`, so string-typed fields appear quoted) so you choose a value deliberately rather than inherit a wrong one. A uniqueness-critical field like a per-strategy ID is here, never in the active tier.
3. **Strategy-specific (commented).** Fields only some strategies declare. Commented out with a `# used by: …` annotation listing which strategies need them.

To build your strategy's YAML: start from the active core, then uncomment and set the divergent and specific fields your strategy actually uses. Comment out (or delete) the rest. The CI lint (§5.1) then proves every key you kept maps to a real Config field.

### 5.1 The YAML-matches-dataclass lint (T3.c)

A CI gate (`tests/test_yaml_matches_dataclass.py`) asserts that **every key in a strategy's override block is a declared field of that strategy's own Config class.** It is the static, merge-time mirror of the runtime `forbid_unknown_fields` contract — it catches a typo'd or stale key in CI *before* the strategy boots.

The override block is the YAML's `strategy:` key for most strategies, or `config:` for a couple of them. A strategy must carry exactly one of those blocks, not both. If you rename a Config field, update the YAML key in the same PR — the lint will fail otherwise, with a message naming the unknown key and explaining whether it is a typo or a stale rename.

---

## 6. Composed services + forwarder mixins (the v2.1 model)

The four-mixin chain is **deprecated**. Every migrated fleet strategy (B-006 S6; B-007 S1V1C/S11/S5/S1V12/S4/S3/S8) now holds its cross-cutting behaviour by **composition** — four small services constructed in the strategy, not inherited:

| Service (`strategies/shared/services/`) | replaces mixin | what it does |
|---|---|---|
| `OrderLogService` | `OrderLifecycleMixin` | structured per-order-event logging |
| `PositionMetadataService` | `PositionMetadataMixin` | NT-native metadata keyed by `PositionId` |
| `SLGateService` | `SLGateMixin` | the stop-loss gate stack (G2/REG-V11/…) |
| `DailyPnLKillService` | `DailyPnLKillMixin` | daily −X% drawdown kill arithmetic |

The strategy constructs the services it needs (the `EntryMetadata` class is strategy-specific, so construction is strategy-local) and declares the migration marker `_NTV3_COMPOSED_SERVICES`.

**The forwarder mixins (BP-003).** Fleet-wide shared code (`fill_handlers.py` / `entry_finalize.py`) and NT's order dispatch call methods on the strategy `self` (`register_pending_entry`, `on_order_submitted`, …). So a migrated strategy still exposes those names — but instead of re-typing the ~40-line delegating-shim block in every strategy, it **inherits the shims** from `strategies/shared/services/forwarders.py`:

```python
from strategies.shared.services import (
    OrderEventLogForwarder, PositionMetadataForwarder, RiskGateForwarder,
    OrderLogService, PositionMetadataService, SLGateService, DailyPnLKillService,
)

class MyAlphaStrategy(
    PositionMetadataForwarder,   # 24-member metadata surface → self._pos_meta
    OrderEventLogForwarder,      # 12 thin order-event handlers → self._order_log
    RiskGateForwarder,           # SL-gate + daily-kill surface (omit if unused)
    Strategy,
):
    _NTV3_COMPOSED_SERVICES = ("OrderLogService", "PositionMetadataService",
                               "SLGateService", "DailyPnLKillService")

    def __init__(self, config):
        super().__init__(config)
        self._pos_meta = PositionMetadataService(self, MyEntryMetadata)
        self._sl_gate = SLGateService(strategy=self, cfg=config)        # if used
        self._daily_kill = DailyPnLKillService(threshold=config.daily_kill_threshold)
        self._order_log = OrderLogService(strategy_id="")              # re-init in on_start
```

Rules of the road:
- The forwarders are **bindings, not behaviour** — they forward to the services, which own the logic. They are the opposite of the v1 `*_mixin.py` (which BP-004 **retired** — see §6.3). The MRO check #3 only forbids the four retired mixin names, so the forwarders pass.
- Put the forwarders **before** `Strategy` in the bases. `OrderEventLogForwarder` chains `super().on_order_*`, so the NT base handler still runs.
- `OrderEventLogForwarder` provides the **12 uniformly-thin** handlers (9 informational + 3 denial-class). It deliberately omits `filled`/`rejected`/`canceled`/`expired` — write those yourself if you hand-handle them (extra logic), or add your own thin `log + super()` shim if you just want the log line. Never let the forwarder AND your override both log the same event (double-log).
- If a strategy file overrides enough order hooks that static lifecycle
  preflight cannot see the forwarder's `on_order_cancel_rejected`, add a
  thin local shim:

  ```python
  def on_order_cancel_rejected(self, event) -> None:
      super().on_order_cancel_rejected(event)
  ```

  The forwarder still owns the log line; the shim only makes the required
  NT lifecycle surface explicit in that strategy source file.
- Omit `RiskGateForwarder` if your strategy doesn't construct `SLGateService` + `DailyPnLKillService` (S6/S11 don't).

### 6.2 Strategy-native exit ownership

Signal-driven exits must be scoped to the strategy's own NT positions. On a
shared futures account, never close by `instrument_id` alone because another
strategy may have a cached position for the same symbol.

Use:

```python
positions = self.cache.positions_open(
    strategy_id=self.id,
    instrument_id=inst_id,
)
for pos in positions:
    order = self.order_factory.market(
        instrument_id=inst_id,
        order_side=OrderSide.SELL,
        quantity=pos.quantity,
        time_in_force=TimeInForce.IOC,
        reduce_only=True,
        tags=[SAFETY_ORDER_TAG],
    )
    self.submit_order(order, position_id=pos.id)
```

Do not fall back to all cache positions for an instrument unless an explicit
operator reconciliation procedure has proven ownership. A reduce-only
rejection should leave local state consumed and trigger reconciliation, not
silently mark the position closed.

> **Scaffold note (2026-06-20).** The `demo_strategy` template that `ntv3 strategy new` copies is now on the **composed-service + forwarder model** above — a freshly-scaffolded strategy inherits the three forwarder mixins and constructs the four services out of the box. The parity-fixture mirror (`tests/migration/_demo_parity_strategy.py`) stays live (it backs the demo determinism + harness-failure tests). The v1-vs-v2 LD-22 demo gate and its v1 frozen reference were retired to `NT-V3/retired/` along with the rest of the v1 subsystem (see §6.3).

### 6.3 The v1 mixins are RETIRED — `NT004` blocks new imports (BP-004)

The four v1 mixin modules — `sl_gate_mixin`, `position_metadata_mixin`,
`order_lifecycle_mixin`, `daily_pnl_kill_mixin` — have been **retired**, not
merely deprecated. They (plus the 9 frozen v1 parity oracles, the shelved
S2/S7 strategies, the dead S11 futures duplicate, and the v1-behaviour tests)
were moved to **`Nautilus_Strategies/retired/`** and **`NT-V3/retired/`** as
frozen legacy reference. They are off the live import path and off CI. The
one-time LD-22 parity proof that every migration was byte-faithful is captured
in `Nautilus_Strategies/retired/FINAL_PARITY_PASS_2026-06-20.txt`.

The CI lint **`NT004`** (`tools/ruff_rules/nt004_no_v1_imports.py`, gated by
`tests/test_nt004_no_v1_imports.py`) fails the build on any new
`from strategies.shared.{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin} import …`.
New/migrated code uses the composed services + forwarders:

| Retired v1 mixin | v2 replacement |
|---|---|
| `SLGateMixin` | `strategies.shared.services.sl_gate_service.SLGateService` (via `RiskGateForwarder`) |
| `DailyPnLKillMixin` | `strategies.shared.services.daily_pnl_kill_service.DailyPnLKillService` (via `RiskGateForwarder`) |
| `OrderLifecycleMixin` | `strategies.shared.services.order_log_service.OrderLogService` (via `OrderEventLogForwarder`) |
| `PositionMetadataMixin` | `strategies.shared.services.position_metadata_service.PositionMetadataService` (via `PositionMetadataForwarder`) |

The `BaseEntryMetadata` dataclass (historically in `position_metadata_mixin`)
moved to the non-deprecated `strategies.shared.entry_metadata`. As part of the
retirement, `ntv3 strategy validate` dropped its old check #5 (mixin-signature
snapshot) — there are no shared mixins left to snapshot — so it now runs **5**
checks, not 6.

---

## 7. Migrating an existing strategy (the composed-service ceremony)

Migrating a live strategy off the mixins to composed services + forwarders is a ceremonial process (`NT-V3/CLAUDE.md` §4), summarised so authors know it exists:

1. Branch `b007-<alias>-composed-service` in `Nautilus_Strategies`. Freeze the pre-migration class verbatim as `_<alias>_v1_frozen.py`.
2. Replace the mixin inheritance with the forwarder mixins + service construction (§6). Delete the mixin path **in the same PR** (net deletion — rule 4).
3. **Run the parity harness** (`tests/migration/test_<alias>_parity.py`): the v1-frozen (mixin) and v2 (composed) versions run against historical data, and every gate decision, entry, exit, and PnL number must match (LD-22, ≤1 bp). If parity fails, the migration does not merge.
4. Update the MRO gate in lockstep (rule 10): `EXPECTED_MROS` in NS `strategies/shared/tests/test_mixin_mro.py` and the `MIGRATED_TO_COMPOSITION` set in NT-V3 `tests/test_mixin_mro_canonical.py`.
5. Deploy via the bind-mount + sequential restart, confirm `[cmd-lifecycle] installed` + no-deadlock, soak, then sign off.

The parity harness is the non-negotiable gate. Authoring a brand-new strategy (§2) does not need it; *migrating an existing one* does.

---

## 8. The review discipline (read before you open a PR)

Strategy changes ship under the project's **2×2 review discipline** (`NT-V3/CLAUDE.md §1`): two rounds of code review **and** two rounds of adversarial audit before any push, with a human checkpoint between rounds. A CRITICAL or HIGH audit finding blocks merge; MEDIUM/LOW may be deferred with explicit rationale. Tests passing is not the same as an audit being clean — the audit verifies the tests test the right thing. This exists because a strategy change with passing tests once deadlocked production within 90 seconds (the B.0.2.S6 incident). Do not skip it.

---

## 9. Quick reference

| You want to… | Command |
|---|---|
| Scaffold a new strategy | `ntv3 strategy new --template demo --alias <name> --slot <S##>` |
| See what scaffolding would do, write nothing | `ntv3 strategy new … --dry-run` |
| Run the six checks locally | `ntv3 strategy validate <overlay-stem>` (e.g. `s99-my-alpha`) |
| Regenerate the canonical template | `ntv3 strategy gen-template` |
| Fail if the committed template is stale | `ntv3 strategy gen-template --check` |
| Write the overlay, print the restart command | `ntv3 strategy deploy <alias>` |
| Write the overlay and bring the container up | `ntv3 strategy deploy <alias> --restart` |
| Iterate a signal locally with hot-reload | `ntv3 dev s99-demo` (see §10) |
| Run one local replay and exit | `ntv3 dev s99-demo --once` |

> Invoke the CLI as `python3 -m ntv3 …` (or `ntv3 …` once installed on PATH).

**Related docs:** Operator Guide (`docs/OPERATOR_GUIDE.md`) for running the fleet · Phase B README (`docs/PHASE_B_README.md`) for the plain-English why · the canonical plan (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`) for the full spec · OPS Runbook (`docs/OPS_RUNBOOK_v2.md`) for component failure modes.

---

## 10. Iterate locally with `ntv3 dev` (Phase B+ BP-005)

`ntv3 dev` runs a strategy on your laptop against a **synthetic in-memory market feed** and prints its **bar-by-bar gate decisions + entry/exit signals** to the console — then watches the strategy file and **replays on every save**. It never touches Postgres, the NUI/manager, the live fleet, or the network, and needs no role. It is the fast loop for iterating on signal logic before you ever deploy.

### The worked example: `s99-demo`

The fleet ships a tiny offline example, `s99-demo` (`strategies/s99_demo/S99Demo_NT.py` in `Nautilus_Strategies`). It is a 3-bar/8-bar SMA crossover with three inline demo gates (warmup, cooldown, max-open). Run it:

```bash
ntv3 dev s99-demo          # watch + hot-reload (Ctrl-C to stop)
ntv3 dev s99-demo --once   # single replay, then exit
```

You'll see lines like:

```
[S99] dev-demo started — universe=['BTC'] tf=5m fast=3 slow=8 warmup=8 …
[S99] BTC bar#8 close=107.87 fast=107.94 slow=105.34 ENTRY-SIGNAL gate=PASS
[S99] OPEN  BTC @ 107.87 qty=30.886
[S99] CLOSE BTC @ 104.20 reason=signal
[dev] done — 120 bars over ['BTC']: 5 closed / 1 open position(s).
```

Now edit the signal block in `S99Demo_NT.py` (the methods under the `── SIGNAL (edit me) ──` banner — `_update_indicators` / `_entry_signal` / `_exit_reason`), save, and `ntv3 dev` re-imports the module and replays the **same** synthetic stream so the diff in behaviour is purely your edit (the feed is deterministic — no RNG).

### Useful flags

| Flag | Effect |
|---|---|
| `--once` | run one replay and exit (no watch) |
| `--bars N` | synthetic bars per symbol (default 120) |
| `--symbols BTC,ETH` | override the strategy's universe + feed |
| `--timeframe 5m` | bar timeframe (`1m`/`5m`/`15m`/`1h`) |
| `--log-level off` | silence the engine; show only your `[S99]`/`[dev]` lines |
| `--strategy-path m:Cls --config-path m:Cfg` | run any **offline-safe** strategy (not just the built-in aliases) |
| `--strategies-repo PATH` | point at your `Nautilus_Strategies` checkout (default `/home/neelesh/Nautilus_Strategies`, or `$NTV3_STRATEGIES_REPO`) |

### Two things to know

- **Hot-reload re-imports only the strategy + its config module.** If you edit a *shared* module (`strategies/shared/…`), start a fresh `ntv3 dev` run — the watcher won't pick those up.
- **`s99-demo` is a playground, not a deployable strategy.** It deliberately omits the NUI/PG wiring, B.0 safety boot, and the SL-gate stack, and carries `DO-NOT-DEPLOY` identity fields. To author a *real* strategy, start from the production template (`strategies/demo_strategy/DemoStrategy_NT.py`) per §2 — and `ntv3 dev` only runs **offline-safe** strategies (a production strategy's `on_start` opens live connections, so it won't run under `dev`).
