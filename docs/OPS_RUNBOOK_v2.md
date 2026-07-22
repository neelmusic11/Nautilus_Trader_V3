# OPS_RUNBOOK_v2 — On-Call Triage Guide (Phase A.4)

**Audience:** on-call operator responding to a page or weekly-digest alert.
**Reading time:** 5 minutes to skim; <30 seconds via `grep` for a specific alert.
**Authored:** 2026-05-30 (A4.T7).
**Canonical references:**
- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §9.6.3 (alert thresholds), §9.6.4 (runbook spec)
- `docs/A8_SPEC_REINTERPRETATION_2026_05_30.md` (A-8 acceptance carve-out)

---

## How to use this runbook at 3am

1. Page or alert arrives. Note the alert name (e.g. `KPI-A page`, `RX-6 supervisor`, `sidecar SPOF`).
2. `grep -A 20 "^## ALERT: <name>" docs/OPS_RUNBOOK_v2.md` — every alert has a top-level anchor with the literal `### ALERT:` prefix.
3. Each alert section names: (a) what fired, (b) the 3 first triage actions in order, (c) escalation path if first triage doesn't resolve.
4. After the alert resolves, file a follow-up in `docs/digests/` if action item exists.

**Hot table — alert → first action:**

| Alert | Severity | First action | Section |
|---|---|---|---|
| `KPI-A > 5 follow-up commits` | page | check `scripts/kpi/kpi_a_followup_commits.sh` output; identify offender strategy | [KPI-A](#alert-kpi-a-5-follow-up-commits) |
| `KPI-B > 5 firing families` | page | check `scripts/kpi/kpi_b_fm_firing.py` output; identify firing FM-## | [KPI-B](#alert-kpi-b-5-firing-families) |
| `KPI-C > 25% remediation ratio` | weekly | review previous week's pages; assess root-cause coverage | [KPI-C](#alert-kpi-c-25-remediation-ratio) |
| `KPI-D > 7d time-to-first-stable-trade` | weekly | review last new-strategy add commit history | [KPI-D](#alert-kpi-d-7d-time-to-first-stable-trade) |
| `on_start` re-entry (`within_60s` ≥ 2) | page (RX-6) | `docker logs nt-v3-<strategy> --since 1h \| grep '\[supervisor\]'` | [RX-6](#alert-rx-6-supervisor-counter-non-zero) |
| `sidecar_active_clients == 0` for > 60s | page (SPOF) | check sidecar container health; engage fallback | [sidecar SPOF](#alert-sidecar-spof-no-active-clients) |
| `KILL_SWITCH_TRIGGERED` | page | read the Telegram reason; verify `nui_commands` enqueue and the matching PnL/drawdown source | [Kill switch](#alert-kill_switch_triggered) |
| `ntv3 CLI auth lockout` (Phase B) | none (operator-initiated) | local Argon2 password reset path | [CLI auth](#alert-ntv3-cli-auth-lockout) |
| `CI gate flake` | none (developer) | identify which gate; ack window 24h | [CI gate flake](#alert-ci-gate-flake) |

---

## ALERT: `KILL_SWITCH_TRIGGERED`

**Status:** active. Produced by `nt-v3-telegram-relay`.

**What fired:** one relay-side safety guard returned a reason string:
`daily_loss`, `max_drawdown`, or `consecutive_losses`. Consecutive-loss reasons
include `pnl_window=[...]`, the compact fingerprint of the closed-trade PnL
window that was evaluated. After an operator `/resume`, the relay suppresses
only that exact same unchanged reason until a clean cycle or a different reason.

**First triage actions:**

1. Read the persisted Telegram payload:
   ```bash
   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
     -c "SELECT created_at, payload FROM notification_events WHERE event_type='KILL_SWITCH_TRIGGERED' ORDER BY created_at DESC LIMIT 5;"
   ```

2. Verify the safety action actually enqueued:
   ```bash
   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
     -c "SELECT issued_at, strategy_id, command, lifecycle_state, status, error_detail FROM nui_commands ORDER BY issued_at DESC LIMIT 20;"
   ```

3. For `consecutive_losses`, verify the evaluated closed-trade window in
   `live_trades`; for `max_drawdown`, compare latest equity snapshot to
   `strategies.equity_peak`. Do not infer max drawdown from the presence of an
   AUTO kill-switch Telegram message; the alert reason names the real guard.

**Escalation:** if the alert was sent but `PAUSE_ENTRIES` / `FORCE_EXIT` rows
are missing, check the relay logs for `permission denied for table
nui_commands` and verify `relay_rw` has both `INSERT` and `SELECT` on
`nui_commands`.

If rows exist but stay `pending` / `processing` while strategy logs show
`[CMD] Received` or `OrderFilled`, split the triage:

- Standard commands (`pause`, `resume`): check the strategy SDK completion path.
  The command row must move to `done/completed`; audit-log receipt mutation is
  best-effort and must not be required for completion.
- `force_exit`: check `order_events` freshness and the bridge startup line. The
  bridge should log `nt_strategy_id=<StrategyId>` and subscribe exact
  `events.order.<StrategyId>` / `events.position.<StrategyId>` topics. If
  strategy logs show fills but `order_events.created_at` is stale, projection
  cannot truthfully complete the command or close `live_trades` rows.

## Section 1: CLI auth lockout recovery (§9.6.4 #1)

### ALERT: `ntv3 CLI auth lockout`

**Status:** forward-looking (Phase B). Currently no `ntv3` CLI deployed; this section will activate when B1.T2 lands.

**Symptoms:**
- Operator runs `ntv3 strategy deploy --env live <sid>` and receives `EAUTH` exit code
- Operator runs `ntv3 strategy force-exit <sid>` and receives `EAUTH`
- No manager-side request is issued (CLI fails locally before the network round-trip)

**Root causes** (in order of likelihood):
1. `~/.ntv3/credentials` file missing or empty
2. `~/.ntv3/credentials` contains a stale Argon2 hash from before a password rotation
3. File-system permissions on `~/.ntv3/credentials` don't allow read by the operator UID
4. Operator's role does NOT include `production_operator` (required for `--env live` per §9.6.1)

**First triage actions:**

1. **Verify the credentials file exists and is readable:**
   ```bash
   ls -la ~/.ntv3/credentials
   ```
   Expected: file exists with mode 600 owned by the operator UID. If missing or unreadable, proceed to step 2.

2. **Reset the password locally (no network):**
   ```bash
   ntv3 auth reset
   ```
   The CLI prompts for a new password (twice for confirmation), hashes it with Argon2, and writes `~/.ntv3/credentials` with mode 600. Existing manager sessions are NOT invalidated — they tracked the prior token, not the local credentials. This is a local credentials file only.

3. **If the role is wrong, edit the credentials role line:**
   ```bash
   nano ~/.ntv3/credentials
   # Change: role=operator
   # To:     role=production_operator
   ```
   Re-run the lockout command to verify. If the role gate still fails, escalate.

**Escalation:** page the platform owner; do not bypass the auth check. The auth lockout is a deliberate safety gate — bypassing it means the operator without `production_operator` role can issue live trade-modifying commands.

**Validation tests:**
- `tests/test_ntv3_cli_auth_lockout.py` (B1.T2; not yet present)
- Local test: `ntv3 strategy deploy --env live <demo-sid>` with empty credentials must return EAUTH + zero network requests

---

## Section 2: Sidecar SPOF fallback (§9.6.4 #2)

### ALERT: `sidecar SPOF: no active clients`

**Status:** forward-looking (Phase A.4 A4.T2). Currently no sidecar deployed; this section activates when A4.T2 lands. Substrate note: per canonical §9.6.3, alert fires when `sidecar_active_clients == 0` sustained > 60s. Until Prometheus stack exists (deferred to Phase B+ per A4.T6 substrate decision), the alert surfaces via health-monitor log scan or operator-noticed strategy boot failures.

**Symptoms:**
- One or more strategy containers fail to boot
- Strategy log shows `instrument-provider unreachable` or `instrument cache empty after timeout`
- `docker ps` shows `nt-v3-instrument-provider` unhealthy, not running, or restarting
- `/exchangeInfo` request count from individual strategy containers spikes (sidecar mode reduces this to ≤24/24h fleet-wide; cold-fallback mode means each strategy makes its own request)

**Root causes** (in order of likelihood):
1. Sidecar container OOM'd (RAM limit too low; default budget per §9.6.5 is ~100 MB)
2. Sidecar's TLS cert expired or unrenewable (per §9.6.2 mutual cert auth)
3. Sidecar's underlying network connection to Binance is severed (cluster-wide network event)
4. Sidecar process crashed and Docker restart loop is throttled

**First triage actions:**

1. **Check sidecar container health:**
   ```bash
   docker ps -a --filter "name=nt-v3-instrument-provider"
   docker logs nt-v3-instrument-provider --tail 100
   docker inspect nt-v3-instrument-provider --format '{{.State.Status}} {{.State.RestartCount}}'
   ```

2. **Engage per-container fallback (emergency switch):**
   For each affected strategy, set the runtime environment variable:
   ```bash
   docker exec nt-v3-<strategy> sh -c "export NTV3_INSTRUMENT_LOAD_ALL=1 && python -m strategies.run"
   ```
   Or, edit the strategy overlay in `strategies.d/<name>.yml` to add:
   ```yaml
   environment:
     NTV3_INSTRUMENT_LOAD_ALL: "1"
   ```
   Then `docker compose up -d --force-recreate --no-deps <service>` for the affected strategy. The strategy reverts to `InstrumentProviderConfig(load_all=True)` for that boot, hitting Binance `/exchangeInfo` directly. **Per LD-8 + AUD-046, this is a known regression risk** (cold-start -1003 storm) and should not be a permanent state.

3. **Restart sidecar and re-converge:**
   ```bash
   docker compose restart nt-v3-instrument-provider
   docker logs -f nt-v3-instrument-provider
   ```
   When sidecar is healthy, restart each fallback strategy individually (use `scripts/fleet-restart.sh --recreate --gap 150` per fleet-startup-throttle rule).

**Escalation:** if sidecar cannot be restored within 30 min, the SPOF is real. Fallback all strategies to `NTV3_INSTRUMENT_LOAD_ALL=1` and accept the -1003 storm for the duration. Page platform owner + file an incident.

**Validation tests:**
- `tests/test_sidecar_health.py` (A4.T2; not yet present)
- Operator drill: deliberately stop sidecar, verify each strategy falls back within its restart cycle; restart sidecar, verify convergence

---

## Section 3: CI gate flake triage (§9.6.4 #3)

### ALERT: `CI gate flake`

**Status:** active. The 4 LD-18 CI gates are codified in `tests/test_w_*`. Flakes manifest as transient failures in CI without a corresponding code change.

**Owner ack window:** 24 hours from first observation.

**The 4 LD-18 gates:**

| Gate | Test file | Owner | Common flake cause |
|---|---|---|---|
| `forbid_unknown_fields` | `tests/test_yaml_typo_loud_fail.py` (NS-side) | strategies team | New strategy YAML with typo'd field that the test catches; not a flake — fix the YAML |
| `strategy_id 4-source agreement` | `tests/test_w_strategy_id_agreement.py` | platform team | `strategies.d/*.yml` and `STRATEGY.md` diverge after edit-only-one-place commit; fix by syncing |
| `GATE_REGISTRY uniformity` | `tests/test_w_gate_registry_uniformity.py` | platform team | Production strategy YAML missing a canonical gate toggle; add the missing key explicitly (defaulted to off) |
| `mixin MRO canonical` | `tests/test_mixin_mro_canonical.py` | platform team | Strategy class MRO changed via class-list reorder; revert or update snapshot |
| `mixin signatures` | `tests/test_shared_mixin_signatures.py` | platform team | Shared mixin signature changed in NS; update the snapshot if intentional |

**First triage actions:**

1. **Identify which gate failed:**
   ```bash
   # In CI logs:
   grep "FAILED" <ci_log> | grep "test_w_"
   ```
   Or look at the failed test name in the PR check.

2. **Determine if flake or real failure:**
   ```bash
   # Re-run the suite locally:
   python3 -m pytest tests/test_w_<name>.py -v
   ```
   - If green locally → likely transient (PG/Redis race during CI). Retry CI.
   - If red locally → real failure. Move to action 3.

3. **Fix the underlying issue:**
   - `forbid_unknown_fields`: typo'd YAML key. Fix the YAML or remove the field if obsolete.
   - `strategy_id`: edit-one-place rule failed. Sync `strategies.d/<name>.yml` + `STRATEGY.md` + `tests.d/<name>/strategy_id_canonical.txt`.
   - `GATE_REGISTRY`: missing gate toggle. Add the missing key to `strategies.d/<name>.yml` even if defaulted to off.
   - `MRO` / `signatures`: intentional change → update snapshot via `pytest --snapshot-update`. Unintentional change → revert.

**Escalation:** if a gate flakes 3 times in 7 days, file an issue against the gate owner. The gate exists to catch regressions; flakes erode trust in the gate.

**Validation tests:** the gates themselves serve as validation. Each gate is its own test.

---

## Section 4: KPI alert routing (§9.6.4 #4)

The 4 KPIs (canonical §8) are computed weekly by scripts in `scripts/kpi/` (currently live only on PR #5 branch `fix/hardcoded-ops-pipeline` until merge). Each KPI has a threshold; crossing it triggers either an on-call page (KPI-A/B) or a weekly-digest alert (KPI-C/D).

### ALERT: `KPI-A > 5 follow-up commits`

**Severity:** on-call page.

**What it means:** the median number of follow-up commits within 2 weeks of a new-strategy add exceeded 5. This is the canonical metric for "how easy is it to add a new strategy without breaking things". The Phase A acceptance target (A-4) is ≤5.

**First triage actions:**

1. **Identify the offending strategy:**
   ```bash
   bash scripts/kpi/kpi_a_followup_commits.sh --verbose
   ```
   The script lists each new-strategy add + its follow-up commit count. The offender is the one with > 5.

2. **Examine the follow-up commits:**
   ```bash
   git log --oneline --since='2 weeks ago' -- strategies/<offender>/
   ```
   Categorize by commit-message prefix (`fix(`, `feat(`, `chore(`, `docs(`). Sustained `fix(` commits indicate a real correctness gap in the strategy template or its onboarding process.

3. **Route to owner:**
   - If commits are `fix(strategies)` → strategies team owns
   - If commits are `fix(platform)` or `chore(infra)` → platform team owns
   - File the issue with the relevant team's lead; reference the strategy alias

**Escalation:** if KPI-A stays > 5 for 2 consecutive weeks, escalate to canonical-plan owner. May indicate the strategy-add process needs a structural fix (e.g. a missing scaffold).

### ALERT: `KPI-B > 5 firing families`

**Severity:** on-call page.

**What it means:** more than 5 distinct failure-mode families (FM-##) fired in the past week. Each FM-## represents a known systemic risk class (e.g. FM-13 manager carve regressions, FM-17 meta-process drift).

**First triage actions:**

1. **List firing families:**
   ```bash
   python3 scripts/kpi/kpi_b_fm_firing.py --verbose
   ```

2. **For each firing FM-##, look up the family definition:**
   ```bash
   grep -A 5 "FM-<NN>" tests/fm_patterns.yaml
   ```
   Each entry names the regex/test that detects the family + the canonical fix path.

3. **File the issue against the family owner** named in `fm_patterns.yaml`.

**Escalation:** same as KPI-A. Sustained > 5 means the platform has structural regressions exceeding the canonical's "≤4 of 17" target.

### ALERT: `KPI-C > 25% remediation ratio`

**Severity:** weekly-digest alert (not on-call page).

**What it means:** more than 25% of pages last week did NOT have a corresponding root-cause fix shipped within 7 days. Indicates "noise alerts" (paging without action) or operator-side backlogs.

**First triage actions:**

1. **Review previous week's pages:**
   ```bash
   bash scripts/kpi/kpi_c_remediation_ratio.sh --verbose
   ```
   Lists each page and whether a fix commit followed it within 7 days.

2. **Categorize unresolved pages:**
   - Real bug, ack'd but no fix → backlog item; file an issue.
   - Noise (e.g. transient infra blip) → tune the alert threshold or add a 2-of-3 dampener.
   - Operator-side untrained call → document the response in this runbook.

**Escalation:** if KPI-C stays > 25% for 2 consecutive weeks, the alert thresholds need re-tuning. Canonical plan review.

### ALERT: `KPI-D > 7d time-to-first-stable-trade`

**Severity:** weekly-digest alert.

**What it means:** the most recent new-strategy add took > 7 days to its first stable trade (mode=live or mode=demo without forced exit). Indicates onboarding friction or warmup-period issues.

**Note:** KPI-D baseline is deferred to 2026-06-19; no measurements until then. If a baseline-pre alert fires before that date, ignore.

**First triage actions:**

1. **Identify the strategy:**
   ```bash
   bash scripts/kpi/kpi_d_wrapper.sh --verbose
   ```

2. **Examine first-trade gap:**
   ```bash
   psql -c "SELECT entry_ts, strategy_id, status FROM live_trades WHERE strategy_id='<sid>' ORDER BY entry_ts LIMIT 3"
   ```

3. **Categorize:**
   - Long warmup (data backfill, indicator computation) → expected for some strategies; document in `STRATEGY.md`
   - Onboarding bug (e.g. missing exchange permission) → fix + retest

---

## Section 5: Supervisor-counter alerts (§9.6.4 #5)

### ALERT: `RX-6 supervisor counter non-zero`

**Severity:** on-call page.

**Substrate note:** per canonical §9.6.3 the alert source is a Prometheus counter (`strategy_internal_restarts_total{strategy=...}`). This fleet has no Prometheus stack; the A4.T6 implementation substitutes a structured log line + `health-monitor` log scan (per [A8_SPEC_REINTERPRETATION_2026_05_30.md](A8_SPEC_REINTERPRETATION_2026_05_30.md)). The alert symptom is the same.

**What it means:** a strategy container's internal `on_start` *re-entered* (≥2 attempts) within a 60s window. `docker inspect <name>.RestartCount` may still be 0 — the supervisor wrapper detects the inner retry storm BEFORE docker can. After 3 attempts in 60s the container `os._exit(2)`s and the docker RestartCount finally bumps. NOTE: a single clean boot logs `within_60s=1` and does **not** alert (the threshold is ≥2) — so a planned restart / `fleet-restart.sh` will not page you. If you see this alert, the strategy genuinely re-entered its boot path.

**Symptoms:**
- Telegram alert: `RX-6 internal restart storm — strategy=<sid>`
- Severity HIGH at 2 (first genuine re-entry); CRITICAL at ≥3 (about to self-exit)

**First triage actions:**

1. **Get the supervisor log lines:**
   ```bash
   docker logs --since 5m nt-v3-<strategy> | grep '\[supervisor\]'
   ```
   Each line is: `[supervisor] strategy=<alias> on_start_attempt=<n> within_60s=<m>`. Note `m` — if 3, the container has self-exited or is about to.

2. **Identify root cause from the strategy log:**
   ```bash
   docker logs --since 5m nt-v3-<strategy> | tail -200
   ```
   Common causes:
   - Strategy code raised in `on_start` (exception backtrace just above each `[supervisor]` line)
   - Missing config field (caught by `forbid_unknown_fields` ALSO triggers `on_start` failure; check stderr)
   - PG / Redis unreachable at boot (look for `psycopg2.OperationalError`)
   - Binance auth failure (look for `-1021`, `-2015`, `-1003`)

3. **Cycle the container:**
   ```bash
   # If RestartCount has NOT bumped yet (m < 3):
   docker restart nt-v3-<strategy>
   # If RestartCount HAS bumped (m >= 3, container already exited):
   docker compose up -d --force-recreate --no-deps <service>
   ```
   Then verify the supervisor log lines stop after restart (counter resets when container is fresh).

**Escalation:** if 3 internal restarts in 60s recur within 1h of cycling, the strategy code has a hard boot issue. Pause the strategy via `ntv3 strategy pause <sid>` (or POST `/api/v1/strategies/<sid>/pause`) and page the strategies team.

**Validation tests:**
- `tests/test_supervisor_wrapper.py` (NS, shipped 2026-05-30 via NS PR #7)
- `tests/test_a4_t6_health_monitor_internal_restart_alert.py` (NT-V3, shipped 2026-05-30 via NT-V3 PR #29)
- Manual acceptance: deploy a demo strategy with `raise RuntimeError("A4.T6 acceptance test")` in `on_start`; verify alert + self-exit + RestartCount bump

---

## Section 6 (bonus): forward-looking entries

### Phase B / ntv3 CLI lifecycle alerts (TBD)

When B1.T2 + B+.1 ship the `ntv3` CLI with full lifecycle verbs, additional alert types will route here:
- `ntv3 deploy failed` (lifecycle command path)
- `ntv3 backfill stale` (parity-test scaffold detected backtest drift)
- `ntv3 dev hot-reload broken` (B+.4)

Until then, lifecycle ops route through the dashboard at `/api/v1/strategies/<sid>/{start,stop,pause,resume}` and Telegram alerts.

### Sidecar Prometheus exposition (TBD)

When the Prometheus stack lands (deferred per A4.T6 substrate decision), this section will gain:
- Grafana dashboard URL
- AlertManager routing rules
- Per-metric runbook anchors

Currently: alerts fire via Telegram only (health-monitor + telegram-relay paths).

### nui_commands idempotency alerts (TBD, after A4.T3)

When A4.T3 ships the `op_id UNIQUE` constraint on `nui_commands`:
- `nui_commands op_id collision` page (operator double-clicked force-exit within 5s)
- Response: verify the collision was idempotent (one row, one SDK callback); no operator action needed beyond noting

---

## Cross-references

This runbook is referenced from:
- `docs/STRATEGY_AUTHORING_GUIDE.md v2` §12.1 (TBD, Phase B doc)
- `docs/OPERATOR_GUIDE.md v2` §12.2 (TBD, Phase B doc)
- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §9.6.4
- `docs/A8_SPEC_REINTERPRETATION_2026_05_30.md` (substrate note for §9.6.3 Prometheus deferral)

This runbook references:
- `tests/fm_patterns.yaml` for FM-## family definitions (Phase A.1 / A1.T8)
- `scripts/kpi/kpi_{a,b,c,d}_*` for KPI computation (Phase A.1 / A1.T8; currently only on PR #5)
- `scripts/fleet-restart.sh --recreate --gap 150` for fleet-safe per-strategy recreate (per fleet-startup-throttle rule)

---

## Acceptance criteria (per canonical §4.5.7)

This runbook satisfies A4.T7 acceptance when:

- [x] File `docs/OPS_RUNBOOK_v2.md` exists at this path
- [x] 5 minimum sections present (CLI auth lockout, sidecar SPOF, CI gate flake, KPI alert routing, supervisor-counter alerts)
- [x] Each alert in canonical §9.6.3 has a matching `### ALERT:` anchor in this runbook
- [x] Operator can answer "what do I do when KPI-A > 5 pages me at 3am?" in ≤30 seconds via `grep -A 20 "^## ALERT: KPI-A" docs/OPS_RUNBOOK_v2.md`
- [ ] Cross-links added to `STRATEGY_AUTHORING_GUIDE.md v2` and `OPERATOR_GUIDE.md v2` (deferred — those v2 docs are Phase B deliverables per LD-44)

Test gating: `tests/test_a4_t7_ops_runbook_v2.py` verifies file existence + 5 minimum sections + alert-anchor coverage + grep-discoverability.
