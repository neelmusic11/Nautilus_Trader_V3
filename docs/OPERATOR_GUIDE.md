# Operator Guide

**Version:** v2 (Phase B) · **Audience:** whoever runs the live NT-V3 fleet · **Last updated:** 2026-06-08

> **What changed from the old way (v1 → v2).** Phase A removed the things that used to bite operators at 3 AM: the V2 rollback path is gone, the orphan-process tree is gone, and database migrations run through a proper Alembic ledger. Phase B adds the `ntv3` CLI for the create / validate / deploy half of strategy lifecycle, while the dashboard remains primary for ongoing observation and for the lifecycle actions (restart, pause, resume, force-exit) that move to the CLI later, in Phase B+.
>
> This guide describes the system **as it ships at the end of Phase B**. The full lifecycle CLI (`ntv3 strategy restart/pause/resume/logs/force-exit/status`) is Phase B+ and is **not** covered here — it gets a v2.1 revision when it lands.

> **Status (2026-06-08).** This guide documents the **Phase B end-state** of the `ntv3` strategy CLI, assembled from NT-V3 PRs **#58** (`validate`), **#59** (`deploy`), and **#60** (`gen-template`). On a checkout that doesn't yet have all three merged, `validate`/`deploy` are stubs (exit 3) and `gen-template` is not yet a verb. This guide is intended to merge **after** #58/#59/#60 land on `main`.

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
|---|---|
| See which strategies are running and healthy | Dashboard |
| See open positions, recent trades, PnL | Dashboard |
| Validate a strategy before deploying it | `ntv3 strategy validate <overlay-stem>` |
| Deploy a new or changed strategy (demo) | `ntv3 strategy deploy <alias>` (§3) |
| Restart / pause / resume / force-exit a live strategy | Dashboard (CLI verbs arrive in B+) |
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

1. **Refuses `--env live`.** Live deployment requires the production-operator role, which ships in Phase B+. In Phase B, deploy is demo only.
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

## 5. Safety state and the kill switch

Safety-critical state — pause/halt/kill-switch/risk-state — is **persisted** and **fails closed**. If the database is unreachable, a safety read returns the *safer* value (e.g. "paused") and logs an error, rather than falling through to a convenient default that would let a strategy trade when it should not.

A paused strategy **stays paused across a restart** (Phase E.2, on `main`). Both ways of pausing share the same persisted `paused` state: the operator pause/resume command, and the automated kill-switch daemon (its `PAUSE_ENTRIES` command is aliased to the same `pause` path), so a strategy the kill-switch paused comes back paused after a restart. When you resume a paused strategy, do it deliberately — the default on uncertainty is "stay safe", not "resume".

> Note: a few strategies (S1/S6/S7/S11) also carry a separate *capability* pause flag (`cap_pause_entries`) with its own in-strategy restore logic — distinct from the `paused` state above. After any restart, it's good practice to confirm a strategy's pause state from the dashboard rather than assume.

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
|---|---|
| Validate a strategy | `ntv3 strategy validate <overlay-stem>` (e.g. `s99-my-alpha`) |
| Prepare a deploy (no restart) | `ntv3 strategy deploy <alias>` |
| Deploy and bring the container up | `ntv3 strategy deploy <alias> --restart` |
| Restart the whole fleet safely | `bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware` |
| Restart one strategy | `bash scripts/fleet-restart.sh <container_name> --recreate --rate-aware` |
| Regenerate the config template | `ntv3 strategy gen-template` |

> Invoke the CLI as `python3 -m ntv3 …` (or `ntv3 …` once installed on PATH).

**Related docs:** Strategy Authoring Guide (`docs/STRATEGY_AUTHORING_GUIDE.md`) for adding strategies · Phase B README (`docs/PHASE_B_README.md`) for the plain-English why · OPS Runbook (`docs/OPS_RUNBOOK_v2.md`) for component triage · Troubleshooting (`docs/TROUBLESHOOTING.md`) for symptom-driven debugging.
