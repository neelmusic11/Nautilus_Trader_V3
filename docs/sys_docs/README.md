# NT-V3 — System / operator / maintainer docs

> **Heads up:** these are not the docs you want for normal use. Day-to-day
> users should start at [`../QUICKSTART.md`](../QUICKSTART.md) and stay in
> [`../`](../) — the parent `docs/` folder holds the install, operate,
> deploy, and troubleshoot guides covering the 95% case.

This folder collects the **system-side** references that exist for a smaller
audience:

- **On-call / SRE** — runbooks for specific incidents (CDC translator
  lag, Redis outage, DR restore)
- **Maintainers** — release process, distribution model, build
  workstream tracking, NT-core release checklist
- **Architects / contributors** — full system architecture deep-dive,
  storage tiering design, NUI integration maps, planning docs for
  in-flight epics

If you are using NT-V3 to run strategies and your stack is healthy, you do
not need to read anything here.

## Index

### Architecture & deep design

| Doc | Use when |
|-----|----------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | You need to understand how data flows end-to-end, how the two-writer (bridge + CDC translator) model works, or how trust boundaries are enforced |
| [STORAGE_TIERING.md](STORAGE_TIERING.md) | You're touching the hot/warm/cold backup pipeline or pgBackRest config |
| [NAUTILUS_CORE.md](NAUTILUS_CORE.md) | You're working on the vendored NT core (`nautilus_core/`) or its Python wrapper |

### Day-2 operator references

| Doc | Use when |
|-----|----------|
| [OPERATIONS.md](OPERATIONS.md) | Day-to-day operator playbook: scheduled tasks, monitoring setup, upgrade procedures |
| [DOCKER_COMMANDS.md](DOCKER_COMMANDS.md) | You need a copy-pasteable Docker / Compose command reference (most ops have `make` shortcuts — prefer those) |

### Incident-response runbooks

| Doc | Use when |
|-----|----------|
| [CDC_TRANSLATOR_RUNBOOK.md](CDC_TRANSLATOR_RUNBOOK.md) | Telegram alert for translator lag, handler failures, or canonical-schema rows stop appearing |
| [DR_DRILL_RUNBOOK.md](DR_DRILL_RUNBOOK.md) | Quarterly DR drill: pgBackRest restore + CDC translator replay against a parallel PG |
| [REDIS_LOSS_REHEARSAL.md](REDIS_LOSS_REHEARSAL.md) | Validating Redis durability + recovery on a transient outage |

### Maintainer / release

| Doc | Use when |
|-----|----------|
| [RELEASE_PROCESS.md](RELEASE_PROCESS.md) | Cutting a tagged release (`v3.x.y`) — the canonical maintainer runbook |
| [DISTRIBUTION_MODEL.md](DISTRIBUTION_MODEL.md) | Background on why GHCR images + custom-built wheels rather than vanilla PyPI |
| [BUILD_PROCESS.md](BUILD_PROCESS.md) | Tracking the active workstreams + their sync gates |
| [NT_CORE_RELEASE_CHECKLIST.md](NT_CORE_RELEASE_CHECKLIST.md) | Bumping the vendored NT-core version |
| [SIGNING_UNIFICATION_PLAN.md](SIGNING_UNIFICATION_PLAN.md) | Working on the [3.1.17+] epic to retire `strategies/shared/signing.py` and route all Binance HTTP through NT-core's client |

### NUI internal review docs (snapshot in time)

| Doc | Use when |
|-----|----------|
| [NUI_INTEGRATION_MAP.md](NUI_INTEGRATION_MAP.md) | Looking up which manager endpoint backs which dashboard panel |
| [NUI_FIX_PLAN.md](NUI_FIX_PLAN.md) | Triaging known UI defects |
| [NUI_REVIEW_2026-05-09.md](NUI_REVIEW_2026-05-09.md) | Most recent multi-agent UI review |
| [NUI_CODE_REVIEW_2026-05-09.md](NUI_CODE_REVIEW_2026-05-09.md) | Companion code-review snapshot |

---

If a doc you expect to find here lives elsewhere, check
[`../`](../) (user-facing) or [`../_archive/`](../_archive/) (historical
plans / handover notes from completed workstreams).
