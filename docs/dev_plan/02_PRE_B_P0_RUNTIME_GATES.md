# Pre-B P0 Runtime-Truth Gates — RC-001, RC-004, RC-005, RC-006

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** active (M1/M2). These are the runtime-truth gates: monitoring, S4 reconciliation, structured health, and data-updater host provisioning. Migrations cannot trust soaks until these are green.
- **Milestone:** RC-001/RC-006 → M1; RC-004/RC-005 → M2.
- **Depends on:** M0 capture (RC-004 repro is built from the captured S4 state).
- **Blocks:** all B.2/B.3 migrations; truthful soak validation.
- **Locked decisions in force:** LD-RD-1 (RC-004/RC-005 runtime soak lands at Re-Arm), rule 9 (capture-first), rule 1 (Done = runtime artifact).
- **Definition of Done:** RC-001 Docker health == `/health` 200 for one interval (offline rebuild proves command); RC-006 data-updater boots with writable log dir + committed test; RC-004 reproduction test built from M0 capture (no entry/exit edits) + soak deferred to Re-Arm; RC-005 structured health schema serialized + one-strategy wiring + agreement proof at Re-Arm.
- **Kill criterion:** RC-004 — if the malformed-JSON / cached-flat-vs-venue-open path cannot be reproduced from captured data, STOP and escalate before touching S4 logic.
- **Per-item loop:** 8-step (pre-audit→NT-core x-check→adversarial pre→impl→tests→post-audit→adversarial post→doc/status) + 2×2 review + human checkpoint.

## Items (status in 00_INDEX dashboard)
| ID | Item | NT-core cross-check required |
|---|---|---|
| RC-001 | instrument-provider healthcheck (install curl / keep mTLS) | No — deployment health, not Nautilus |
| RC-004/ST-001 | S4 Ralli reconciliation + missing health file | YES — Strategy.cache, ExecutionEngine, OrderFilled, PositionOpened/Closed before any custom recon |
| RC-005/CR-002 | structured strategy health states | YES — on_start/on_stop/on_bar, cache/event state |
| RC-006 | data-updater host-dir provisioning | No — deployment custom code |

---

## Carried verbatim from canonical master — PART 3 §7 detail for RC-001, RC-004, RC-005, RC-006

### RC-001 - Instrument-Provider Healthcheck

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-001 |
| Audit Finding Source | `NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`, Section 11 |
| Current Code Location | `docker-compose.yml:587-618`; `ops/instrument_provider/Dockerfile` |
| Current Runtime Path | Docker healthcheck calls sidecar `/health`; health-monitor reads container health. |
| Current Behavior | Compose healthcheck uses `curl`; runtime audit found container lacks `curl` while `/health` returns 200. |
| Expected Behavior | Healthcheck uses an installed binary or image includes `curl`; Docker health matches endpoint truth. |
| Complexity Problem | False health creates parallel truth: endpoint healthy, container unhealthy. |
| Correctness Problem | Monitoring misclassifies a working dependency. |
| Robustness Problem | Rollouts and E.3 rate-limit diagnosis can chase a false sidecar failure. |
| Evidence | Revalidated `docker-compose.yml:614-618`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. Docker health for NT-V3 sidecar is outside Nautilus core. |
| Which Nautilus class/function/component is relevant? | None directly. Strategies consume instrument data after startup. |
| Is current NT-V3 code duplicating Nautilus behavior? | No; this is deployment health. |
| Can the wrapper be removed? | No wrapper; fix the direct healthcheck. |
| Can the code path be made more direct? | Yes, use a health command available in the container or install `curl`. |
| Is custom functionality truly required? | Yes, deployment healthcheck. |
| Final decision | Keep custom Docker health, make it truthful and minimal. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Installing `curl` increases image surface | Dockerfile change | Medium | Low | Prefer existing binary if available; otherwise document why `curl` is required for mTLS cert probe. |
| Simplifying to plaintext health breaks mTLS intent | Compose comments `:615-618` | Medium | High | Keep TLS cert validation. |
| Health passes but sidecar instrument endpoint fails | `/health` only validates process | Medium | Medium | Add optional runtime smoke for `/instruments` separately; do not overload healthcheck. |

#### 4. Implementation Instruction - RC-001

**Goal:** Make instrument-provider Docker health truthful without changing strategy behavior.

**Files to Inspect**
- `docker-compose.yml:587-618`
- `ops/instrument_provider/Dockerfile`
- `ops/instrument_provider` application health route

**Files to Modify**
- Either `ops/instrument_provider/Dockerfile` or `docker-compose.yml:614-618`

**Required Code Changes**
- Confirm what HTTP/TLS tools are present in the built image.
- If a suitable tool exists, replace `curl` with that tool while preserving CA/client cert validation.
- If not, install `curl` in the Dockerfile.
- Do not change `/health` response shape.

**Code to Remove**
- Remove only the broken `curl` dependency if replacing it.

**Code to Keep**
- Keep mTLS healthcheck cert usage.
- Keep `restart: unless-stopped`, network, and sidecar environment.

**Nautilus Core Alignment**
- Not Nautilus-owned. This augments deployment reliability around a sidecar used by Nautilus strategies.

**Complexity Impact**
- Reduces complexity by eliminating contradictory health sources.

**Correctness Impact**
- Docker health reflects actual endpoint availability.

**Robustness Impact**
- Prevents false outage classification during strategy rollout.

**Dependencies and Co-dependencies**
- Docker image build, sidecar cert mounts, health-monitor, E-003.

**Blast Radius**
- instrument-provider container, health-monitor, deployment docs. No strategy logic change.

**Rollback Plan**
- Revert Dockerfile/compose change and rebuild sidecar.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static | `docker compose config instrument-provider` | Validate compose syntax | Success | Compose edit invalid |
| Runtime smoke | `docker compose build instrument-provider && docker compose up -d instrument-provider` | Rebuild sidecar | Container starts | Image/health command broken |
| Health | `docker ps --filter name=nt-v3-instrument-provider` | Verify Docker health | `healthy` after interval | Health still false |
| Endpoint | `docker logs --tail 80 nt-v3-instrument-provider` | Verify `/health` access | 200 health logs | Endpoint unavailable |



<!-- ───────── carried section ───────── -->

### RC-004 / ST-001 - S4 Ralli Reconciliation and Health

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-004 / ST-001 |
| Audit Finding Source | Runtime audit S4 logs and roadmap audit |
| Current Code Location | `RalliV1_NT.py:75-80`, `:178-179`, `:444-473`, `:482-487`, `:883`; bridge actor reconciliation paths |
| Current Runtime Path | Nautilus TradingNode -> S4 strategy callbacks -> bridge/reconcile -> health file/Docker. |
| Current Behavior | Runtime audit saw malformed JSON, failed execution reconciliation, cached flat vs venue qty 578, inferred fill/open, missing health file. |
| Expected Behavior | S4 cached state, venue state, DB state, and health agree or fail loudly. |
| Complexity Problem | Strategy health, NT cache, bridge recon, and Docker health are separate truth sources. |
| Correctness Problem | Position state divergence can affect entries/exits and PnL. |
| Robustness Problem | Strategy can be active but reported unhealthy or unreconciled. |
| Evidence | Revalidated code locations; runtime evidence from audit memory. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus provides cache positions, execution events, order/position state, and strategy lifecycle hooks; it does not own NT-V3 DB/UI reconciliation. |
| Relevant Nautilus component | `Strategy.cache`, order/position events, `ExecutionEngine`, `OrderFilled`, `PositionOpened/Closed`, `on_start`, `on_event`. |
| Is current NT-V3 code duplicating Nautilus behavior? | Potentially. Custom reconciliation and inferred fill/open may duplicate or override native execution state. |
| Can wrapper be removed? | Not before root cause; first trace where custom recon diverges from Nautilus cache. |
| Can code path be made more direct? | Yes, prefer reading Nautilus cache/event state directly and only write DB/UI projection after state is known. |
| Is custom functionality required? | Yes for DB/UI projection and operator reconciliation commands. |
| Final decision | Audit and test before any code change; do not add a new recon wrapper. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Fix masks venue/internal divergence | Existing inferred fill/open | Medium | Critical | Require explicit mismatch state in health/logs. |
| Changing reconciliation changes live trading behavior | S4 has live venue position evidence | Medium | Critical | Stop or isolate S4 before applying behavior change; manual operator checkpoint. |
| New health model hides the original error | Health file missing | Medium | High | Health must include reconciliation status and error detail. |

#### Implementation Instruction - RC-004

Do not begin by editing entry/exit logic. First create a reproduction around the malformed JSON or cached-flat/venue-open mismatch. Inspect the persisted execution-state source, bridge recon-adopt code, S4 `on_order_filled`, and Nautilus cache state. Add a health field for reconciliation error if missing. Only after reproduction, make the smallest fix that prevents invalid adoption/inference or surfaces a blocking health state.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| New regression | S4 reconciliation malformed-payload test | Reproduce JSON decode path | Fails before fix, passes after | Root cause not captured |
| New regression | S4 cached-flat/venue-open mismatch test | Prevent unsafe silent adoption | Explicit health/error state | Divergence still hidden |
| Runtime soak | Sequential S4 restart/soak after operator approval | Validate live path | No recon errors; health present | S4 still unsafe |



<!-- ───────── carried section ───────── -->

### RC-005 / CR-002 - Structured Health Model

#### Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-005 / CR-002 |
| Audit Finding Source | Runtime audit and roadmap audit |
| Current Code Location | Per-strategy `_HEALTH_FILE`, e.g. S2 `:81`, S3 `:59`, S4 `:75-80`, S8 `:72`; Docker health checks; health-monitor |
| Current Runtime Path | Strategy writes temp file on bar/heartbeat; Docker checks file; manager/health-monitor also infer state. |
| Current Behavior | Multiple health paths disagree. |
| Expected Behavior | Health reports separate process, NT node, bridge, data freshness, and execution/reconciliation status. |
| Complexity Problem | Parallel health truths create black-box diagnosis. |
| Correctness Problem | Soak validation cannot prove strategy safety. |
| Robustness Problem | Strategies can silently fail or falsely fail health. |
| Evidence | Revalidated health file code; runtime audit unhealthy containers. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus exposes lifecycle/events/cache but not Docker/manager health aggregation. |
| Relevant Nautilus component | `on_start`, `on_stop`, `on_bar`, cache/event callbacks. |
| Is current NT-V3 code duplicating Nautilus behavior? | Health file partially duplicates lifecycle/bar activity but loses detail. |
| Can wrapper be removed? | Health-file-only path should be replaced or downgraded to one signal. |
| Can code path be made more direct? | Yes, health states should map directly to lifecycle, last data, bridge, and execution status. |
| Is custom functionality required? | Yes for Docker/UI health, but minimal and explicit. |
| Final decision | Add structured health as an explicit data contract, not another opaque manager. |

#### Implementation Instruction - RC-005

Design the health state schema first. Required fields: process alive, NT node started, last bar timestamp by subscribed timeframe, bridge connected, command poll status, DB writer status, reconciliation status, last critical error. Modify one strategy health path first, then generalize only if duplicated. Update Docker health to read a clear state. Do not remove old health files until the new path is validated.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit | Health-state serialization test | Schema stable | Pass | UI/Docker cannot rely on fields |
| Strategy smoke | One strategy writes all fields | Prove source wiring | Fields present | Hidden path remains |
| Runtime | Docker + manager + logs compare | Truth agreement | Same status | Health still split |



<!-- ───────── carried section ───────── -->

### RC-006 - Data-Updater Host Directory Provisioning

Pre-fix audit: current evidence is working-tree-only at `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, and `docs/sys_docs/ARCHITECTURE.md:648`. This is deployment custom code, not Nautilus core. Inspect current dirty changes before editing; do not overwrite user changes. The fix should create/own `./logs/binance-data-updater` with the manager UID/GID and preserve existing setup semantics. Test with `tests/test_setup_host_dirs.py` and a data-updater container/log smoke. Rollback by reverting setup script/test/doc.

