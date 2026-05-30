# 03 — Change-Amplification Trace (Agent A1f)

Read-only adversarial architecture audit.
Scope: NT-V3 platform repo + Nautilus_Strategies repo.
Goal: produce the definitive **N_register / N_deploy / N_total** count
for adding one new live strategy.

---

## 0. Headline numbers

| Metric | Count | What it means |
|---|---:|---|
| `N_register` | **5** | Files an author must create/modify to **register** one new strategy (load class, declare params, expose to runner). |
| `N_deploy` | **3** | Files an operator must create/modify to **deploy** the registered strategy as a running container. |
| `N_total`   | **8** unique files | Union of register + deploy; the headline change-amplification number. |
| Platform repo (NT-V3) touched | **0** | Zero NT-V3 platform code must change to add a strategy. Pure BYOS plugin model. |

> Caveat: "8" is the floor for a strategy that reuses existing shared mixins
> and the universal runner. A strategy that needs a new mixin, a new
> per-strategy secret, or a new helper module will touch more. See §6 for the
> uncertain / implicit touch-points (PG seed rows, env mode flip, log dir
> creation) that may or may not require an explicit file edit on a given host.

---

## 1. Evidence — recent strategy-addition commits used as ground truth

### Primary evidence (4 strategies added in one go, 2026-05-17)

| Hash | Repo | Message | Files | Notes |
|---|---|---|---:|---|
| `298b8cf` | Nautilus_Strategies | feat(slbt-port): C1 production port for SL-04/SL-05/SL-06/SL-16 (slots S2/S3/S7/S8) | **21** | The core strategy-addition commit. 4 strategies × 5 files each + 1 test file. |
| `64916d9` | Nautilus_Strategies | feat(slbt-port): health file touches + Phase 3b fill routing for S2/S3/S7/S8 | 4 | Post-add hardening; not part of registration. |
| `1f8eb0c` | Nautilus_Strategies | config(slbt-port): populate universe + initial_equity=450 + dry_run=false | 4 | Pure config edit; same files as `298b8cf`. |
| (no commit) | NT-V3 | — | 0 | **No NT-V3 platform commit accompanies this 4-strategy add.** Confirmed by `git log --since=2026-05-15 --until=2026-05-19`. |

### Per-strategy file fanout in `298b8cf`

From `git show --stat 298b8cf` (Nautilus_Strategies repo), each strategy directory contains exactly:

```
strategies/<Slot>/<Slot>_<Name>_Binance/
├── <Name>_NT.py            (Strategy + StrategyConfig classes — 500–2900 LOC)
├── strategy_config.yaml    (NautilusTrader TradingNode config)
├── STRATEGY.md             (ops reference)
├── core/__init__.py        (empty)
└── tests/__init__.py       (empty)
```

Plus one shared file appended: `strategies/shared/tests/test_mixin_mro.py`
(parametrize the new strategy classes into the MRO test — `41` lines added).

### Operator-side deploy artifact (not in the 298b8cf commit)

Each strategy needs a Docker Compose overlay file under `strategies.d/<alias>.yml`.
These are **gitignored** (`.gitignore:14 → strategies.d/*.yml`), so they appear
on disk but never in git history. The 4 corresponding overlays exist on this host:

```
/home/neelesh/NT-V3/strategies.d/s2-zvwap-strategy.yml      (May 17 17:23)
/home/neelesh/NT-V3/strategies.d/s3-machete-v8b.yml         (May 17 17:24)
/home/neelesh/NT-V3/strategies.d/s7-visiondonchand.yml      (May 17 18:24)
/home/neelesh/NT-V3/strategies.d/s8-elliotv5ho-5m.yml       (May 17 17:24)
```

Created from `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` (committed template).

### Cross-check — older strategy additions follow the same shape

| Hash | Repo | Date | Pattern |
|---|---|---|---|
| `cdb58b0` | NT-V3 | 2026-05-15 | `slbt-overlay: Phase C2.T10 — s4-ralli-v1 compose overlay (example)` — adds `strategies.d/s4-ralli-v1.yml.example` only. |
| `f8b923c` | NT-V3 | 2026-05-15 | `slbt-overlay: Phase C1.T10 — s5-elliot-v5ho-30m compose overlay (example)` — adds `*.yml.example` only. |
| `7daf3d1` | NT-V3 | 2026-05-17 | `slbt-overlay: SL-08 PG-9 — pg_marketdata_dsn secret + 5m healthcheck TTL` — single overlay example file edit. |

Pattern is stable: code lives in `Nautilus_Strategies`; overlay-as-example
optionally lands in NT-V3 for operator reference; no platform code changes.

---

## 2. Registration mechanism — what code does the loading

**Registration is declarative, not via a Python registry dict.** No
`STRATEGY_REGISTRY = {...}` exists anywhere in NT-V3 or Nautilus_Strategies
(verified by `grep -rln "STRATEGY_REGISTRY\|REGISTERED_STRATEGIES\|^STRATEGIES *="`
across both repos — only Rust core internals match).

The mechanism is:

1. **`strategies/run.py`** — universal runner, one file for the whole fleet.
   It reads `strategy_path` + `config_path` from the YAML and dynamic-imports
   the class. Cite: `Nautilus_Strategies/strategies/run.py:14`:
   ```python
   strategy_path: "ModuleName:StrategyClass"     # NautilusTrader importable path
   config_path:   "ModuleName:StrategyConfigClass"
   ```
   See also `Nautilus_Strategies/strategies/run.py:820` where the runner
   pulls `cfg.get("strategy_path", "")` for NUI metadata.

2. **Strategy `*_NT.py`** — Strategy + StrategyConfig classes. No registration
   call. NT-core picks them up via the `strategy_path` import string.

3. **`strategy_config.yaml`** — declarative. Cite the contract documented at
   `NT-V3/docs/STRATEGY_DEPLOYMENT.md:131`:
   ```yaml
   strategy_path: "<YourStrategy>.YourStrategy_NT:YourStrategyNT"
   config_path:   "<YourStrategy>.YourStrategy_NT:YourStrategyNTConfig"
   account:       futures
   nui:
     strategy_id:  "your_strategy_id"
   ```

4. **PG `strategies` row** — registered **automatically** by the SDK on first
   `on_start()`, not by an explicit migration. Cite
   `NT-V3/nui/sdk/client.py:432–448`:
   ```python
   conn.execute("""
       INSERT INTO strategies (id, display_name, version, status, mode, …)
       VALUES (?,?,?,?,?,?,…)
       ON CONFLICT(id) DO UPDATE SET …
                                  status = 'online',
                                  last_heartbeat = excluded.last_heartbeat
   """, (self.strategy_id, …))
   ```
   No operator-side `INSERT INTO strategies` is ever needed.

5. **Health-monitor + telegram + watchdog** — auto-discover by Docker label,
   not by a hardcoded fleet list. Cite
   `NT-V3/ops/health-monitor/health_monitor.py:54`:
   ```python
   STRATEGY_LABEL = os.getenv("HEALTH_MONITOR_STRATEGY_LABEL", "nautilus.monitor=true")
   ```
   And `NT-V3/scripts/watchdog.sh:23`, `NT-V3/scripts/emergency-restart.sh:21`,
   `NT-V3/scripts/restore.sh:58`, `NT-V3/scripts/cutover-from-v2.sh:55` — all
   query `docker ps --filter "label=nautilus.monitor=true"`. Adding a strategy
   needs no edit to any of these scripts.

6. **Compose overlay auto-discovery.** Cite `NT-V3/scripts/start.sh:60`:
   ```bash
   for f in strategies.d/*.yml; do
     COMPOSE_ARGS+=(-f "$f")
   ```
   And `NT-V3/scripts/stop.sh:13` mirrors it. Adding a new strategy needs
   no edit to `start.sh` / `stop.sh`.

**Conclusion:** registration is fully declarative — one strategy YAML + one
overlay YAML, both glob-discovered. No central registry to touch.

---

## 3. Deployment mechanism — what brings the container up

| Mechanism | Lives in | Per-strategy edit required? |
|---|---|---|
| Docker Compose overlay | `strategies.d/<alias>.yml` (gitignored) | **YES — 1 new file** |
| Compose service discovery | `scripts/start.sh:60` (glob) | No — auto |
| Container image | `nt-v3-nautilus-runner:latest` from `runner/Dockerfile` | No — shared image |
| Docker labels (`nautilus.monitor=true`, `nautilus.strategy_id=<id>`) | overlay YAML lines 52–53 (sample S2) | Lives inside the overlay file already counted |
| Env vars (`NAUTILUS_UI_STRATEGY_ID`, `STRATEGY_MODE`, `*_DSN_FILE`) | overlay YAML environment: block | Same overlay file |
| Docker secrets binding | overlay YAML secrets: block | Same overlay file |
| Bind mounts (`STRATEGIES_DIR`, `./nui/sdk`, `./logs/<alias>`) | overlay YAML volumes: block | Same overlay file |
| `STRATEGIES_DIR` env var | `.env` | **One-time per host**, not per-strategy |
| Log dir on host | `./logs/<alias>` | **Implicit** — must exist before container start. `scripts/setup-host-dirs.sh:69` hardcodes only the original 4 (s1-vd, s1-vd-v12-bidir, at-v11-ho, ns4dca). New strategy = manual `mkdir` or a setup-host-dirs.sh edit. See §6. |
| PG `strategies` row | SDK UPSERT on `on_start()` | No — auto |
| NUI listing/menu | Reads PG `strategies` table | No — auto |
| Health-monitor inclusion | Label-discovered | No — auto |
| Telegram-relay inclusion | Label-discovered (`ops/telegram-relay/docker_listener.py:107,165`) | No — auto |
| Watchdog inclusion | Label-discovered (`scripts/watchdog.sh:23`) | No — auto |

**Net deploy edit:** 1 new gitignored YAML file in `strategies.d/`, plus
optional host-side mkdir for `logs/<alias>`.

---

## 4. The ordered touch-point list (THE TABLE)

For the canonical "add one new futures strategy" workflow, in the order an
author + operator perform it:

| # | Phase | Repo | Path | What changes | Citation |
|---:|---|---|---|---|---|
| **1** | register | Nautilus_Strategies | `strategies/<Slot>/<Slot>_<Name>_Binance/<Name>_NT.py` | New file — Strategy + StrategyConfig classes. | Pattern from `298b8cf`: e.g. `strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py` (739 LOC). |
| **2** | register | Nautilus_Strategies | `strategies/<Slot>/<Slot>_<Name>_Binance/strategy_config.yaml` | New file — declares `strategy_path`, `config_path`, `nui.strategy_id`, params. | `STRATEGY_DEPLOYMENT.md:131`; created in `298b8cf` (96 LOC for S2). |
| **3** | register | Nautilus_Strategies | `strategies/<Slot>/<Slot>_<Name>_Binance/STRATEGY.md` | New file — ops reference. Operationally required by repo convention; not technically required by the runner. | Created in `298b8cf` (4 × ~85 LOC). |
| **4** | register | Nautilus_Strategies | `strategies/<Slot>/<Slot>_<Name>_Binance/{core,tests}/__init__.py` | New empty files for namespace. | Created in `298b8cf`. Counted as **1 line item** even though 2 files because they are empty namespace markers. |
| **5** | register | Nautilus_Strategies | `strategies/shared/tests/test_mixin_mro.py` | Edit — parametrize new strategy classes into MRO test. | `298b8cf` added 41 LOC: `+ 4 new parametrize entries for S2/S3/S7/S8; 10/10 green`. |
| **6** | deploy | NT-V3 (operator host) | `strategies.d/<alias>.yml` | New file — Compose overlay (gitignored). Created from `_TEMPLATE_DO_NOT_RUN.yml.example`. | `.gitignore:14 strategies.d/*.yml`; template at `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example:28` (`REPLACE_ME_strategy_name`). Live exemplar `strategies.d/s2-zvwap-strategy.yml:33` (`NAUTILUS_UI_STRATEGY_ID: s2_zvwap_binance_nt`). |
| **7** | deploy | NT-V3 (operator host) | `logs/<alias>/` directory | New directory on host. Strategy container mounts `./logs/<alias>:/app/logs:rw`. | `scripts/setup-host-dirs.sh:68–71` hardcodes the original 4 only; new strategy log dir must be `mkdir`-ed or the hardcoded list expanded. See §6 (implicit). |
| **8** | deploy | NT-V3 (operator host) | `.env` | Confirm `STRATEGIES_DIR=…` points at the repo containing the new strategy. **One-time per host**, not per-strategy if already set. | `.env.example:69–70`. |

### Totals

- **Files touched by an author (registration)**: items 1, 2, 3, 4, 5 → **5 files**
  (counting items 4's two empty `__init__.py`s as a single conceptual touch).
- **Files touched by an operator (deployment)**: items 6, 7, 8 → **3 files**
  (one new overlay, one new log directory, one possible .env confirmation).
- **N_total (unique union)**: **8 files**.

If we count items 4's two `__init__.py`s separately, N_register = 6 and
N_total = 9. The conservative headline is **8**.

---

## 5. Per-strategy file fanout — sanity check from `git show --stat 298b8cf`

```
strategies/S2/S2_ZvwapStrategy_Binance/STRATEGY.md
strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py
strategies/S2/S2_ZvwapStrategy_Binance/core/__init__.py
strategies/S2/S2_ZvwapStrategy_Binance/strategy_config.yaml
strategies/S2/S2_ZvwapStrategy_Binance/tests/__init__.py
… [same 5 paths × 4 strategies = 20]
strategies/shared/tests/test_mixin_mro.py            (shared edit)
─────────
21 files total, 6159 insertions, 0 deletions, in 1 commit
```

This is per-commit evidence that **one strategy ≈ 5 new files** in the
strategies repo, plus a one-line shared-test edit. The shared test edit is
amortized when multiple strategies are added together (one edit, N
parametrize entries), but for a true single-strategy-add it is still 1 file.

---

## 6. Uncertain / not detectable from git alone

These touch-points are real but invisible to `git log` because they happen
either out-of-band (host-side mkdir, secret install, env tweak) or are
auto-driven by code paths (PG seed, label discovery). They affect operator
ergonomics, not the headline file count:

| Implicit touch-point | Visibility | Owner | Comment |
|---|---|---|---|
| `setup-host-dirs.sh` strategy-list expansion | Optional script edit | Operator | `scripts/setup-host-dirs.sh:69` hardcodes only `s1-vd s1-vd-v12-bidir at-v11-ho ns4dca`. New strategies either need that list expanded **or** the operator runs `mkdir -p ./logs/<alias>` once. Not detected in any commit since 2026-04-25. |
| PG `strategies` row insert | None — auto | SDK | `nui/sdk/client.py:432` UPSERTs on `on_start()`. Never a manual `psql` step. |
| NUI display name / fleet menu | None — auto | NUI reads PG | No NUI source file lists strategy IDs. Search confirmed: `grep -rln "s2_zvwap\|s3_machete\|s7_vision\|s8_elliot" NT-V3/` returns only the overlay files themselves. |
| `BINANCE_MODE=live` flip | `.env` edit | Operator | One-time per fleet, not per-strategy. Already counted in item 8. |
| Per-strategy secrets (`pg_marketdata_dsn`, optional `binance_live_*`) | `secrets/` files | Operator | Secrets are fleet-wide files (`binance_demo_api_key`, `binance_live_api_key`). New strategies reuse them unless they need a bespoke key — which is rare and would add 2 more files (`secrets/binance_X_api_key.secret`, `secrets/binance_X_api_secret.secret`). Not counted in headline. |
| `setup-host-dirs.sh` itself | Optional commit | NT-V3 ops | Editing the hardcoded log-dir list is the only NT-V3 platform file ever touched per-strategy, and only if the operator chooses to commit the convenience entry. The 2026-05-17 add of S2/S3/S7/S8 did **not** edit it (line 69 still reads `s1-vd s1-vd-v12-bidir at-v11-ho ns4dca`). |

**Worst-case ceiling** (if every implicit touch-point is treated as an
explicit file edit): N_total = 8 + 1 (`setup-host-dirs.sh`) + 2 (custom
secrets) = **11 files**. Still small — but the floor of **8** is the honest
headline.

---

## 7. Worst-offender paths (the 5 highest-leverage touch-points)

1. `Nautilus_Strategies/strategies/<Slot>/<Slot>_<Name>_Binance/<Name>_NT.py`
   — the actual strategy code. Typically 500–2900 LOC. The only really
   substantive file.
2. `Nautilus_Strategies/strategies/<Slot>/<Slot>_<Name>_Binance/strategy_config.yaml`
   — declarative registration. **This is the registration site.** No code edit
   anywhere in either repo references the new strategy by name.
   Cite: `STRATEGY_DEPLOYMENT.md:131`, `Nautilus_Strategies/strategies/run.py:820`.
3. `NT-V3/strategies.d/<alias>.yml` (gitignored) — the deployment site.
   Cite: `NT-V3/.gitignore:14`, template at `NT-V3/strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example:28`.
4. `Nautilus_Strategies/strategies/shared/tests/test_mixin_mro.py` — the
   only **shared** file routinely edited. Adds the strategy class to a
   parametrize list. Cite: `298b8cf`.
5. `NT-V3/scripts/setup-host-dirs.sh:68–71` — the only NT-V3 platform file
   with a *hardcoded* strategy list (log-dir creation). Not edited in the
   2026-05-17 add, but the only file that would be if convenience were
   prioritized.

---

## 8. Is registration declarative or imperative-and-scattered?

**Declarative.** Confirmed by three independent searches:

1. No `STRATEGY_REGISTRY` / `REGISTERED_STRATEGIES` / module-level
   `STRATEGIES = {...}` dict exists. `grep -rln` matches only NT-core Rust
   cache internals.
2. No NT-V3 platform Python file references the 4 new strategy IDs
   (`s2_zvwap`, `s3_machete`, `s7_vision`, `s8_elliot`). Search of NT-V3
   excluding `__pycache__`, `wheelhouse`, and the overlay files themselves
   returns **zero hits**.
3. All fleet-wide tooling (health-monitor, watchdog, telegram-relay,
   restore.sh, emergency-restart.sh, cutover-from-v2.sh) discovers strategies
   by Docker label, not by hardcoded ID.

The platform is a true plug-in host: the registration **surface** is two
YAML files (one in each repo), glob-discovered. There is no central registry
to update.

---

## 9. One-line recap for the audit's headline

> Adding a new strategy to NT-V3 touches **8 files** end-to-end (5 in
> Nautilus_Strategies for registration, 3 in NT-V3 operator-host artifacts
> for deployment). **Zero NT-V3 platform code commits are required.** The
> system is a declarative plug-in host with glob-based discovery on both
> sides.
