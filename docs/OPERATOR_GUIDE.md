# Operator Guide

**Version:** v2.1 (Phase B+) · **Audience:** whoever runs the live NT-V3 fleet · **Last updated:** 2026-06-19

> **What changed from the old way (v1 → v2).** Phase A removed the things that used to bite operators at 3 AM: the V2 rollback path is gone, the orphan-process tree is gone, and database migrations run through a proper Alembic ledger. Phase B added the `ntv3` CLI for the create / validate / deploy half of strategy lifecycle.
>
> **v2.1 (Phase B+ / BP-002).** The CLI now also covers the **mutating lifecycle** verbs — `ntv3 strategy restart / pause / resume / force-exit` (read-only `list / status / logs` shipped in BP-001). Each is a thin wrapper around an existing manager endpoint; the dashboard remains available for the same actions. See **§5a**.

---

## 1. The shape of the system

The fleet is a set of containerised strategies, each in its own slot, sharing:

- **One PostgreSQL database** — the source of truth for open positions, trades, strategy registration, and safety state. Strategies register themselves here at boot (operators do not insert rows by hand).
- **One Redis instance** — the NautilusTrader message bus / cache.
- **A sidecar** that serves shared instrument data so each container does not re-fetch it.
- **The dashboard** — your primary window for *observing* the running fleet.
- **The `ntv3` CLI** — your tool for *creating, validating, and deploying* strategies.

The dividing line in Phase B: **CLI for create/validate/deploy; dashboard for everything you watch and for the live lifecycle actions.** That line moves further toward the CLI in B+.

---

## 2. Day-to-day: where to look

| You want to… | Use |
| --- | --- |
| See which strategies are running and healthy | Dashboard |
| See open positions, recent trades, PnL | Dashboard |
| Validate a strategy before deploying it | `ntv3 strategy validate <overlay-stem>` |
| Deploy a new or changed strategy (demo) | `ntv3 strategy deploy <alias>` (§3) |
| Restart / pause / resume / force-exit a live strategy | `ntv3 strategy {restart,pause,resume,force-exit} <alias>` (§5a) or Dashboard |
| Restart containers safely after a config change | `bash scripts/fleet-restart.sh …` (§4) |
| Diagnose a component that is misbehaving | OPS Runbook (`docs/OPS_RUNBOOK_v2.md`) |

---

## 3. Deploying a strategy with `ntv3 strategy deploy`

`deploy` is the v2 way to bring a strategy's container configuration into existence. Its design is **prepare-by-default, act-on-request**, so it is safe to run repeatedly.

```bash
python3 -m ntv3 strategy deploy <alias>            # prepare: write the overlay + log dir, validate, print the restart command
python3 -m ntv3 strategy deploy <alias> --restart  # also run the rate-aware fleet restart to bring the container up
```

What it does, in order:

1. **Refuses `--env live`.** Live deployment is gated to a later phase; the production-operator role does not exist yet (see §5a for the interim control on the mutating verbs). In Phase B, deploy is demo only.
2. **Locates the strategy's config** — explicit `--config` wins; otherwise it is derived from the alias/slot. A `--config` path must live inside the strategies repo (a path-containment check blocks `../` escapes).
3. **Writes the Compose overlay** `strategies.d/<name>.yml` and the strategy's log directory. The overlay/service name defaults to `<slot>-<alias-with-hyphens>`; override with `--name`. If the overlay already exists it refuses unless you pass `--force`.
4. **Re-runs `validate` as a gate.** If validation fails, deploy rolls the overlay back and stops — *unless* `--force` is given, in which case it keeps the overlay and warns. This is what stops a CI-rejected strategy from reaching a container.
5. **Brings the container up** only if `--restart` is passed; otherwise it prints the exact command it would run:

   ```bash
   bash scripts/fleet-restart.sh <container_name> --recreate --rate-aware
   ```

`deploy` writes **no database rows** — the strategy registers itself in the `strategies` table at boot. After a deploy, the strategy appears in the dashboard once its container is healthy.

**Flags:** `--slot` · `--config` · `--name` · `--env demo|live` (live refused) · `--restart` · `--force` · `--strategies-repo`.

**Exit codes:** `0` overlay generated (and validated, and restarted if asked) · `1` user error (overlay exists without `--force`; validation failed) · `2` could not run (strategies repo / config not found; `--env live`).

---

## 4. Restarting the fleet safely

**Never** `docker compose restart` the fleet. Binance rate-limits the shared egress IP, and a parallel restart triggers a fleet-wide `-1003` rate-limit storm that can wedge connections. Always restart **sequentially and rate-aware**:

```bash
bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware
```

- `--recreate` recreates containers (picks up overlay/image changes) rather than a plain restart.
- `--gap <secs>` spaces the restarts so the venue is not hammered (the script's default is 150s; the project standing rule uses `30` as a safe spacing).
- `--rate-aware` waits for the Binance IP rate-limit window to clear before proceeding.

To restart a single strategy, pass its container name as the first argument (this is exactly what `ntv3 strategy deploy --restart` does under the hood):

```bash
bash scripts/fleet-restart.sh <container_name> --recreate --rate-aware
```

Run `bash scripts/fleet-restart.sh --help` for the full flag list.

---

## 4.1 Durable capacity ownership

Capacity-aware runners require `NTV3_ACCOUNT_NAMESPACE` in `.env`. This is a
stable, non-secret label for the Binance credential set and environment, not a
secret or a display name. Every runner using the same credentials and mode must
use the same namespace; separate credential sets must use different namespaces.
The accepted form is `^[a-z0-9][a-z0-9_-]{2,63}$`. Missing values and the
literal `default` are invalid and must fail startup before an entry can be
authorized.

The runner derives the durable pool key from validated configuration:

```text
binance:<demo|live>:<namespace>:<usdt_futures|spot>
```

For example, `binance:demo:demo-primary:usdt_futures` and
`binance:demo:demo-primary:spot` are separate ownership pools. Operators do not
hand-author the key. The current accounting services may still expose
`ACCOUNTING_ACCOUNT_NAMESPACE`; until later overlays map that input from the
canonical value, it must equal `NTV3_ACCOUNT_NAMESPACE` and must not define a
second ownership domain.

On an existing install, copy the exact current `ACCOUNTING_ACCOUNT_NAMESPACE`
value to `NTV3_ACCOUNT_NAMESPACE`; do not rename or rotate it during adoption.
`ACCOUNTING_POOL_KEY` is the legacy accounting identifier, not a capacity pool
key. Leave it unchanged until a separately approved accounting migration names
the replacement and its cutover procedure.

The runner CLI mode flag is authoritative. `--demo` selects Binance Demo and
submits paper orders; it is not the no-order `--dry-run` mode. Demo strategy
configs therefore agree with the selected mode by keeping
`strategy.dry_run: false`. This exercises submit, fill, rejection, position,
and reconciliation behavior without mainnet funds.

The namespace is immutable while any claim in the ownership domain is not
`RELEASED`. Do not rename it in `.env`, restart into a new namespace, directly
edit claim rows, or use a new namespace to evade an occupied key. A namespace
change is an ownership-domain transfer and uses the maintenance procedure below
for every affected claim.

Cross-strategy ownership transfer is maintenance-only, and Phase 1 intentionally
ships no executable transfer or reassignment command. The available procedure
is containment only:

1. Pause new entries for the entire account fleet; exits remain available.
2. Prove from current venue and order evidence that the instrument is flat and
   has no increasing or reducing open order.
3. Stop the old owner and the candidate owner processes.
4. Retain the non-`RELEASED` claim and keep affected entries paused. Do not
   mutate the claim table, start the candidate owner under another namespace,
   or treat a restart as reassignment.
5. Wait for Fleet Capacity Phase 6 audited repair tooling and its reviewed
   operator runbook. That runbook must define the actual release/reassignment,
   registry rebuild, verification, and resume gates before an operator performs
   them.

If any flatness, order, claim, or owner evidence is ambiguous, keep the fleet
entry-paused and leave the existing non-`RELEASED` claim in place. A container
restart, config edit, or strategy preference is not ownership evidence.

---

## 5a. Mutating lifecycle from the CLI (Phase B+ / BP-002)

The `ntv3 strategy` CLI now has the mutating lifecycle verbs. Each is a thin
wrapper over an existing manager endpoint — reverting any one verb's PR does not
touch the manager — and they go through the same Phase 15 command bus the
dashboard uses. The dashboard remains available for all of them.

**Connecting to the manager.** Unlike the read-only `list`/`status`/`logs`
verbs (which read local files + `docker inspect`), the mutating verbs talk to
the manager over HTTP and authenticate:

| Setting | Source |
| --- | --- |
| Manager URL | `--manager-url`, else `$NTV3_MANAGER_URL`, else `http://localhost:8000` |
| Auth token | `--token`, else `$NTV3_TOKEN` (a manager access token, sent as a Bearer token) |

Prefer `$NTV3_TOKEN` over `--token` so the token doesn't appear in your shell
history / `ps`.

| Action | Command | Endpoint |
| --- | --- | --- |
| Restart a strategy's container | `ntv3 strategy restart <alias>` | Docker restart via the manager admin API |
| Pause new entries | `ntv3 strategy pause <alias>` | command bus (`pause`) |
| Resume new entries | `ntv3 strategy resume <alias>` | command bus (`resume`) |
| Close **all** open positions | `ntv3 strategy force-exit <alias> --all` | command bus (`CLOSE_ALL`) |
| Close one position by trade id | `ntv3 strategy force-exit <alias> --tradeid <N> [--symbol SYM]` | command bus (`CLOSE_POSITION`) |

Exit codes: `0` success · `1` you can fix it (bad alias, missing/!valid token,
manager rejected it) · `2` system problem (manager unreachable / 5xx).

**force-exit is live money.** It submits real close orders, so it asks you to
confirm before sending anything:

- `--all` requires you to type **`CLOSE-ALL`** (not the alias) — a deliberate,
  scope-encoding confirmation so a close-all can't be confirmed by reflex.
- `--tradeid <N>` requires you to type the **alias**.
- `--yes` skips the prompt for scripted use. With no terminal and no `--yes`,
  the verb refuses rather than send unconfirmed.
- `--tradeid` must be a positive integer trade-row id; to close everything use
  `--all` (you cannot pass `--tradeid all`).

A successful force-exit prints `ENQUEUED` with a command id. That means the
close was **queued onto the command bus, not yet executed** — submission to the
venue is asynchronous and can still be denied or rejected. Confirm the position
actually closed with `ntv3 strategy status` or the dashboard; do not assume
`ENQUEUED` means flat. (There is not yet a manager-side `production_operator`
role for force-exit; the typed confirmation is the interim control.)

### 5a.1 Reduce-only rejection triage

For Binance futures, `-2022 ReduceOnly Order is rejected` is not a container
exit and not proof that the strategy is flat. It means the venue rejected the
close because the current venue position is not reducible by that order side,
quantity, or position context.

Use this sequence:

1. Check the strategy logs for the rejected `client_order_id`, symbol,
   quantity, and `position_id`.
2. Check `live_trades` for the matching open row and `nt_position_id`.
3. Check venue position truth for that exact symbol before changing PG.
4. If venue is explicitly flat, reconcile the row through the approved
   reconciliation path; do not hand-update rows without recording evidence.
5. If venue is still open, re-issue the close only after confirming the
   strategy-owned `nt_position_id` and quantity are correct.

After deploying strategy exit-ownership fixes, restart affected strategy
containers with the rate-aware restart script so stale in-memory NT cache is
rebuilt from the fixed code path.

---

## 5. Safety state and the kill switch

Safety-critical state — pause/halt/kill-switch/risk-state — is **persisted** and **fails closed**. If the database is unreachable, a safety read returns the *safer* value (e.g. "paused") and logs an error, rather than falling through to a convenient default that would let a strategy trade when it should not.

A paused strategy **stays paused across a restart** (Phase E.2, on `main`). Pause/resume is universal for every runnable strategy and uses the same persisted `paused` state. When you resume a paused strategy, do it deliberately — the default on uncertainty is "stay safe", not "resume".

Pause is entry-only. Existing open positions remain strategy-managed: normal exit
logic, reduce-only closes, protective stop maintenance, and reconciliation
continue to run while the strategy status is `paused`. Dashboard/API trade rows
must preserve their live reconciliation status for paused strategies; only
offline/stopped/error/halted/faulted strategy states should cause open rows to be
shown as unmanaged.

All SDK-managed strategies advertise `cap_pause_entries=true` at startup. A runnable strategy that cannot pause/resume should fail validation before deployment, not appear as a partial-control runtime.

Automated Telegram kill-switch alerts can fire from any of three relay-side
guards: daily realized loss versus configured initial equity, max drawdown
versus NUI equity peak, or consecutive losing closed trades. The alert reason
names the guard that fired. For consecutive-loss alerts the reason includes a
compact `pnl_window=[...]` fingerprint of the evaluated closed-trade window; if
an operator reviews the condition and resumes while that exact window is still
unchanged, the relay suppresses the duplicate re-alert/re-fan-out until the
condition clears or a different trigger reason appears.

### 5.1 Systemwide commands require user permission

Manual systemwide trading controls are explicit user commands only. They must show a Yes/No confirmation and they execute only after the operator confirms:

- `/pause_all` — pause new entries on all monitored strategies.
- `/resume_all` — resume new entries on all monitored strategies.
- `/kill_all` — force-exit all open positions and then pause entries on all monitored strategies.

Ordinary commands stay strategy-scoped:

- `/stop_entries <name>` pauses one strategy.
- `/resume <name>` resumes one strategy.
- `ntv3 strategy pause <alias>` pauses one strategy.
- `ntv3 strategy resume <alias>` resumes one strategy.

Automated safety daemons do not call the user-command handlers. They write explicit per-strategy command rows so each strategy has its own command lifecycle evidence.

---

## 6. Rollback

If a deployed strategy misbehaves, the rollback levers that **actually exist today** are:

- **Pause it from the dashboard** — stop it taking new entries immediately while you decide. The pause is persisted and fails closed (§5).
- **Revert the change in git and redeploy** — `git revert` the commit that wrote or changed the overlay (or the strategy code), then `ntv3 strategy deploy <alias> --restart` to bring the prior version back up.
- **Redeploy a prior config** — point `deploy --config` at the previous known-good `strategy_config.yaml` and `--restart`.

> **Planned, not yet implemented.** The canonical plan calls for a per-strategy `--legacy-on` flag that flips a *migrated* strategy back to its old code path during the B.2 migration soak, plus `revert/phase_*` soft-revert branches as a coarse escape hatch. **Neither exists in shipped code yet — do not rely on them.** They arrive with the B.2 migration work; this section gets a v2.1 revision when they do.

---

## 7. When something breaks

The **OPS Runbook** (`docs/OPS_RUNBOOK_v2.md`) is the triage reference — one page per component, each listing the failure modes it can produce and the first three triage actions. It covers, among others: CLI auth-lockout recovery, sidecar single-point-of-failure fallback, CI gate flake triage, KPI alert routing, and supervisor-counter alerts (which counter means a container must be cycled). Reach for it first when a specific component misbehaves; reach for `docs/TROUBLESHOOTING.md` for broader symptom-driven debugging.

---

## 8. Quick reference

| Action | Command |
| --- | --- |
| Validate a strategy | `ntv3 strategy validate <overlay-stem>` (e.g. `s99-my-alpha`) |
| Prepare a deploy (no restart) | `ntv3 strategy deploy <alias>` |
| Deploy and bring the container up | `ntv3 strategy deploy <alias> --restart` |
| Restart the whole fleet safely | `bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware` |
| Restart one strategy | `bash scripts/fleet-restart.sh <container_name> --recreate --rate-aware` |
| Regenerate the config template | `ntv3 strategy gen-template` |

> Invoke the CLI as `python3 -m ntv3 …` (or `ntv3 …` once installed on PATH).

**Related docs:** Strategy Authoring Guide (`docs/STRATEGY_AUTHORING_GUIDE.md`) for adding strategies · Phase B README (`docs/PHASE_B_README.md`) for the plain-English why · OPS Runbook (`docs/OPS_RUNBOOK_v2.md`) for component triage · Troubleshooting (`docs/TROUBLESHOOTING.md`) for symptom-driven debugging.
