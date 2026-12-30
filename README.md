# NT-V3

> Self-hosted operations platform for [NautilusTrader](https://nautilustrader.io)
> crypto strategies — real-time P&L, risk monitoring, command gateway, and
> ops/observability stack as a single docker-compose deployment.

---

## Start here for NT V4

**Development source.** Git clones and GitHub's **Code → Download ZIP** contain
the selected branch. Open this README in the extracted folder. The V4 installer
is still in testing. The root Compose files and `installer/` belong to V3.

For a new server or computer, use the signed V4 installer from
[GitHub Releases](https://github.com/neelmusic11/Nautilus_Trader_V3/releases)
once a qualified V4 release is published. Check the version and supported
systems before downloading. GitHub's automatic source archives omit the
prebuilt runtime packages.

### V4 host prerequisites

Prepare a fresh **Ubuntu 24.04 LTS x86_64** server or computer with sudo
access. ARM64 requires separate clean-host qualification. The V3 requirements
below apply only to V3. V4 is still in development.

**Planned single-command installation.** On a fresh supported Ubuntu host
with administrator access and working APT, one trusted command will install
missing dependencies including Docker Engine and Compose, verify the release
and start NT V4 with trading disabled. All runtime wheels must be ready and
verified before upload to GitHub Releases. No compilation runs on your server.

**Planned upgrades.** On an existing NT V4 server, `sudo ntctl upgrade`
will automatically back up and verify data, strategies and configuration
before applying a compatible release. Failed upgrades will trigger automatic
rollback. If recovery cannot be verified, the system will stay stopped and
alert the operator. Trading requires separate authorization to resume.
See the [upgrade procedure](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#planned-single-command-upgrade).
This command is not available in the development build.

**Manual setup for testing and troubleshooting.** The production command is
not available yet. These steps prepare the host only.

1. Install the host utilities on an online Ubuntu machine.

   ```bash
   sudo apt-get update
   sudo apt-get install ca-certificates curl bash coreutils diffutils mawk jq openssl tar gzip
   ```

2. Follow the [Docker setup and verification steps](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#v4-host-setup)
   for Docker Engine, CLI, containerd and the Docker Compose plugin. Use
   `docker compose` with a space. A legacy `docker-compose` binary alone is insufficient.
3. Check `sudo docker version` for both client and server, then run
   `docker compose version`. Allow at least 50 GB free on each filesystem
   serving `/opt`, `/var/lib`, `/var/log` and `/var/backups`, or more if the
   signed manifest requires it. This is the current preflight minimum.

The planned installer uses prebuilt images. You should not need Git, Python,
pip, Node.js, Rust, a compiler or a separate PostgreSQL server on the host.
For disconnected computers, stage the host packages before going offline.

### Source directory guide

| Task | Start here |
| --- | --- |
| Understand the roadmap and release criteria | [Development plan](docs/NT_V4_V3_MODERNISATION_PLAN.md) and [operations guide](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md) |
| Work on the V4 Python package | [ntv4/](ntv4/) for runtime, market data, risk and validation |
| Inspect the patched trading engine | [nautilus_core/](nautilus_core/) |
| Check pinned dependencies and data contracts | [config/v4/](config/v4/), [schemas/v4/](schemas/v4/) and [pyproject.toml](pyproject.toml) |
| Inspect deployment templates and packaging tools | [deploy/v4/](deploy/v4/) and [scripts/v4/](scripts/v4/) |
| Review tests and automation | [tests/v4/](tests/v4/) and [.github/workflows/](.github/workflows/) |
| Maintain the existing V3 platform | [ntv3/](ntv3/), [nui/](nui/), [runner/](runner/) and [installer/](installer/) |

### Planned V4 installation download

Extract each verified archive into its own empty versioned directory.
The planned online package keeps the installer and its supporting files
together. The installer selects the matching prebuilt runtime automatically.

```text
NT-V4-<version>/
├── README.md                   Quick start, prerequisites and support
├── LICENSE                     Distribution terms
├── release-manifest.json       Approved versions and artifact hashes
├── release-manifest.sig        Detached signature
├── release-verification.pub    Public copy, verify against an external key
├── SHA256SUMS                  Archive contents
└── payload/
    ├── installer               Single installation entry point
    ├── compose.pinned.yml      Services pinned by image digest
    ├── compose.release.yml     Release template
    ├── config.schema.json      Configuration contract
    ├── migration-compatibility.json
    ├── release-notes.md
    └── *.spdx.json             Software bills of materials
```

The release publishes prebuilt wheels separately for each supported target.
The online installer uses images built with those wheels. Offline staging
uses the same signed versions. Keep machine settings, credentials, databases,
logs and backups outside the extracted folder. See the
[installation and rollback guide](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#13-deployment-cutover-and-rollback)
for host paths and verification requirements.

## NT V4 migration status

NT V4 is an approved incremental migration design. The current M2A work is a
non-live provenance and development foundation only; it does not attest
trading readiness, change strategy behavior, add V4 schema, or authorize any
production, credential, exchange, release, or deployment action.

- [NT V4 V3 modernisation plan](docs/NT_V4_V3_MODERNISATION_PLAN.md) — canonical
  audit, architecture, task boundaries, and migration gates.
- [NT V4 implementation and operations guide](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
- [NT V4 read-only dashboard and offline verification](docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#pf9-read-only-dashboard)
  — controlled development, verification, and operational workflow.
- [NT V4 PF1.1 schema identity contract](docs/superpowers/specs/2026-12-08-v4-pf1-schema-identity-contract.md)
  — static source/object/adoption design evidence only; no database adoption or DDL authority.
- [NT V4 PF1.2 execution authority contract](docs/superpowers/specs/2026-12-08-v4-pf1-execution-authority-contract.md)
  — static identity/fencing/cutover/fallback design evidence only; no credentials, leases, runtime or exchange authority.
- [NT V4 PF1.3 operational control contract](docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md)
  — static lifecycle/restore/recovery/RBAC/health/alert design evidence only; no runtime controls or venue mutation.
- [NT V4 PF3.1 execution-event journal contract](docs/superpowers/specs/2026-12-11-v4-pf3-execution-event-journal-contract.md)
  — native event identity, replay/conflict, position/protection state and explicit external attribution; non-live evidence only.
- [NT V4 PF3.2 lifecycle command contract](docs/superpowers/specs/2026-12-11-v4-pf3-lifecycle-command-contract.md)
  — static desired/observed state, CAS command lifecycle, supervisor ownership and typed reconciliation evidence; no runtime or venue effect.
- [NT V4 PF3.3 native state and restart contract](docs/superpowers/specs/2026-12-12-v4-pf3-native-state-restart-contract.md)
  — static native order/position/protection evidence and fail-closed restart gating; no runtime or venue effect.
- [NT V4 PF4.1 account-bound admission contract](docs/superpowers/specs/2026-12-15-v4-pf4-account-admission-contract.md)
  — disabled static identity/lease/native-risk admission evidence only; no PF5, runtime or venue authority.
- [NT V4 PF4.2 risk-stop and terminal-protection contract](docs/superpowers/specs/2026-12-15-v4-pf4-risk-stop-protection-contract.md)
  — static persistent-stop, terminal-latch and native per-leg protection evidence only; no runtime, database or venue authority.
- [NT V4 PF5.1 financial journal contract](docs/superpowers/specs/2026-12-16-v4-pf5-financial-journal-contract.md)
  — static signed-root identity, exact Decimal and append-only lineage evidence only; no runtime, database or venue authority.
- [NT V4 PF5.2 versioned PnL calculator contract](docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md)
  — static journal-derived exact-Decimal PnL, valuation, capital and API/export equality evidence only; no `live_trades`, runtime or venue authority.
- [NT V4 PF5.3 financial admission contract](docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md)
  — static complete signal-to-journal-to-metric admission evidence only; no runtime, database or venue authority.
- [NT V4 PF6.1 reconciliation contract](docs/superpowers/specs/2026-12-17-v4-pf6-reconciliation-contract.md)
  — static native reconciliation completeness, generation, pagination and identity evidence only; observe-only with no venue, database or runtime effect.
- [NT V4 PF6.2 recovery contract](docs/superpowers/specs/2026-12-21-v4-pf6-recovery-contract.md)
  — static durable recovery/settlement episode, fencing, retry and typed-outcome evidence only; no persistence, dispatch or venue effect.
- [NT V4 PF6.3 adversarial recovery replay contract](docs/superpowers/specs/2026-12-21-v4-pf6-recovery-adversarial-contract.md)
  — static disposable replay evidence for ambiguity, duplicate delivery, partial fills, protection, ownership and readiness; no database, dispatch or venue effect.
- [NT V4 PF6.4 restore contract](docs/superpowers/specs/2026-12-21-v4-pf6-restore-contract.md)
  — static fail-closed isolated-restore evidence, writer fencing, receipt binding and post-backup venue-delta gates; no restore, database, Docker or venue effect.
- [NT V4 PF7.1 API and receipt contract](docs/superpowers/specs/2026-12-21-v4-pf7-api-contract.md)
  — static versioned projections/exports and truthful command/recovery receipts; no route, database, dispatch or venue effect.
- [NT V4 PF7.2/PF7.3 security and observability contract](docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md)
  — static server-side authorization evidence, readiness truth and alert receipts; no route, database, credential, process, venue or auto-remediation effect.
- [NT V4 PF8.1 supervisor, onboarding and CLI contract](docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md)
  — static supervisor lifecycle, synthetic onboarding and truthful CLI evidence only; no credentials, process, database, venue or deployment effect.
- [NT V4 PF7.2/PF7.3 implementation plan](docs/superpowers/plans/2026-12-22-v4-pf7-security-observability-contract.md)
  — bounded implementation and verification plan for the static/non-live contract.
- [AGENT_MEMORY.md](AGENT_MEMORY.md) and [SESSION_MEMORY.md](SESSION_MEMORY.md) —
  durable constraints and current evidence-backed implementation state.

## What is this?

NT-V3 is a **plug-in trading platform**: you supply your strategies, the
platform supplies everything else.

- **Live P&L + dashboard** — React 18 SPA backed by FastAPI + Postgres,
  positions update at 1 Hz via Server-Sent Events
- **Strategy plugins** — drop a Docker Compose overlay into `strategies.d/`,
  the platform discovers it via label
- **Market-data autopilot** — the Binance data-updater keeps Postgres fresh
  on a UTC schedule, no manual cron required
- **Observability** — health-monitor watches every container + auto-discovered
  strategies; routes alerts to Telegram if configured
- **Risk circuit breaker** — armed/tripped states with portfolio-level stop
  via the PG `commands` queue (graceful, no `docker kill`)
- **Remote commands** — force-exit, modify SL, reduce position from the UI
- **Python SDK** — automate any dashboard action from external scripts
- **Hardened by default** — non-root containers, read-only rootfs, cap-drop
  ALL, no-new-privileges; only one container holds the docker socket
  (Strict mode tecnativa proxy — read-only API)

## Platform services (`[3.1.16]`, 9 containers + strategies)

| Container | Image | Purpose |
|---|---|---|
| `nt-v3-postgres` | nt-v3-postgres:16-pgbr (postgres:16-alpine + pgBackRest) | Authoritative trade/event store; WS-2 schema (`live_trades` etc.); pgBackRest archive |
| `nt-v3-manager` | nt-v3-manager (built / pulled) | FastAPI dashboard + REST API + SSE stream |
| `nt-v3-redis` | redis:7-alpine | NT-core MessageBus stream broker (AOF, noeviction); 1 stream per strategy (un-consumed since the CDC translator was removed — Plan 14 S6) |
| `nt-v3-binance-data-updater` | nt-v3-binance-data-updater | UTC-scheduled candle/funding refresh |
| `nt-v3-health-monitor` | nt-v3-health-monitor | Watches platform + strategies + Redis disk-growth; Telegram alerts |
| `nt-v3-telegram-relay` | nt-v3-telegram-relay | Outbound Telegram alert gateway |
| `nt-v3-backup-scheduler` | nt-v3-backup-scheduler | All scheduled work: pgBackRest full/diff, pg_dump tiers, cold-archive, hot-tier-trim, disk-watch, freshness probe |
| `nt-v3-docker-socket-proxy` | tecnativa/docker-socket-proxy:0.3 | Strict-mode read-only Docker API gateway (`EXEC: 0`) for health-monitor |
| `nt-v3-backup-socket-proxy` | tecnativa/docker-socket-proxy:0.3 | Compartmentalized `EXEC: 1` proxy on private `nt-v3-backup-net`; only the scheduler can use it |

Plus your strategies (defined in `strategies.d/*.yml`, share the
`nt-v3-nautilus-runner` image — currently 4 in this deployment:
`nt-v3-ns4dca-ctl`, `nt-v3-s1-vd`, `nt-v3-s1-vd-v12-bidir`, `nt-v3-at-v11-ho`).

## Quick start

```bash
git clone https://github.com/neelmusic11/Nautilus_Trader_V3.git NT-V3
cd NT-V3
./scripts/bootstrap.sh                 # install Docker (Linux) — skip if already installed
./scripts/init-secrets.sh              # interactive: passwords, optional Telegram, optional Binance keys
./scripts/preflight.sh                 # verify host ports + secret files
gh auth login                          # one-time — required to download release assets (private repo)
./scripts/install-from-release.sh      # downloads pre-built wheel + brings up the stack (~5-10 min)
```

Open **http://localhost:${NT_V3_MANAGER_PORT:-8095}** → log in with the
password you set when prompted by `start.sh` (default: `admin`, which
`start.sh` nags you to change on every run until you do).

`install-from-release.sh` resolves the latest GitHub release tag, downloads
the pre-built `nautilus_trader-*.whl` for your architecture (~115 MB), verifies
its SHA-256 against the release's `SHA256SUMS.txt`, drops it into
`runner/wheelhouse/<arch>/`, then runs `start.sh` with `NT_CORE_BUILD_MODE=
release-wheel` — no Rust toolchain or Cython compile required.

> **First-deploy historical seed (3.1.18+):** the data-updater container
> automatically loads ~38M rows of 2-year historical OHLCV + funding data
> on its first boot before entering the hourly refresh loop. Wall time
> ~30-90 min once; sub-second no-op on every subsequent restart. Strategies
> should not be brought online until the seed completes — watch
> `docker logs -f nt-v3-binance-data-updater`. Tunable via
> `INITIAL_BACKFILL_DAYS_*` env vars in `.env` *before* the first start.
> Full doc: [docs/QUICKSTART.md → Step 6.5](docs/QUICKSTART.md#step-65--initial-historical-marketdata-seed-automatic-on-fresh-deploy-30-90-min).
>
> **Auth note**: this repo is private. The script auto-discovers a token
> from `gh auth token`, then `$GH_TOKEN`, then `$GITHUB_TOKEN`. On a fresh
> VPS without `gh`: `export GH_TOKEN=ghp_xxxx` (PAT with `repo:read` scope)
> before running the script.

Full walkthrough: [docs/QUICKSTART.md](docs/QUICKSTART.md).

### Four deployment paths

```text
End user    →  git clone + ./scripts/install-from-release.sh    ← Recommended
(fast)         Use when: deploying on a fresh VPS or workstation; you do not
               need to modify nautilus_core source.
               Cost: ~30-60 s wheel download + ~3-5 min image builds.

Developer   →  git clone + docker compose build  (NT_CORE_BUILD_MODE=local default)
               Use when: modifying nautilus_core source / testing patches.
               Cost: ~5-10 min Rust compile on first build (cached after).

Maintainer  →  git tag v3.x.y && git push --tags
               Use when: cutting a release. CI builds wheels (amd64+arm64),
               pushes 5 images to GHCR with provenance attestation, attaches
               wheels to GitHub Release with SHA256SUMS.txt.
               Runbook: docs/sys_docs/RELEASE_PROCESS.md.

Operator    →  export GHCR_OWNER=neelmusic11
(GHCR)         export NT_V3_VERSION=v3.1.17
               docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
               docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
               Use when: GHCR is reachable AND images are public/authed.
               Cost: ~1.5 GB pull (layered; only changed layers re-pulled).
```

Full architecture rationale (why GHCR not git-LFS, why custom wheel not vanilla
PyPI, etc.): [docs/sys_docs/DISTRIBUTION_MODEL.md](docs/sys_docs/DISTRIBUTION_MODEL.md).

> **Important**: NT-V3 vendors NautilusTrader with **5 custom patches**
> ([nautilus_core/PATCHES.md](nautilus_core/PATCHES.md)). The upstream
> `pip install nautilus_trader` from PyPI is **not compatible** and is
> disabled by design — you must use a wheel built from this repo.

## Adding a strategy (BYOS)

V3 ships with **zero strategy services**. Add yours by dropping a
docker-compose overlay into `strategies.d/`:

```bash
cp examples/strategies/strategy_compose_template.yml.example strategies.d/my_btc_long.yml
$EDITOR strategies.d/my_btc_long.yml      # set strategy_id, config path, secrets
echo 'STRATEGIES_DIR=/abs/path/to/your/strategies' >> .env
./scripts/start.sh                         # automatically picks it up
```

The platform/strategy contract, sample overlay, and lifecycle commands are
in [strategies.d/README.md](strategies.d/README.md).

### Running the shipped ns4dca CTL overlay

This repo also ships the maintained `strategies.d/ns4dca-ctl.yml` overlay for
the S11 ns4dca spot strategy. To use it on a fresh machine, clone the strategy
repo next to this one and set `STRATEGIES_DIR` to its `strategies/` directory:

```bash
git clone https://github.com/neelmusic11/Nautilus_Strategies.git Nautilus_Strategies
echo "STRATEGIES_DIR=$(pwd)/../Nautilus_Strategies/strategies" >> .env
./scripts/start.sh
```

The first data-updater boot seeds historical candles automatically. S11 will
load BTC 1h, pair 1h, and 5m warmup data from the marketdata DSN at restart.

## Requirements

| Requirement | Minimum |
|---|---|
| OS | Linux (Debian/Ubuntu/Fedora/RHEL), macOS 13+, Windows 10/11 (WSL2) |
| Docker | 24+ with Compose plugin |
| Architectures | amd64, arm64 (Raspberry Pi 4/5 supported) |
| Free disk | 20 GB |
| RAM | 4 GB (2 GB for platform + ~1 GB per strategy) |
| CPU | 2 cores |
| Network ports | 8095 (manager), 5433 (postgres, optional) — both configurable |

## Documentation

Docs are split into two folders by audience:

- [`docs/`](docs/) — **everything a user needs**: install, day-to-day
  operation, strategy deployment, API/SDK reference, troubleshooting.
- [`docs/sys_docs/`](docs/sys_docs/) — **operator / maintainer / internal
  reference**: architecture deep-dives, on-call runbooks, release process,
  distribution model, internal review docs. Most users will never need
  these; they exist for incident response, system maintenance, and
  contributors working on the platform itself.

### User docs ([`docs/`](docs/))

| Topic | Document |
|---|---|
| 0→running in 10 min | [docs/QUICKSTART.md](docs/QUICKSTART.md) |
| **Binance API key setup** (Demo + Live, HMAC + Ed25519, common pitfalls) | [docs/BINANCE_API_SETUP.md](docs/BINANCE_API_SETUP.md) |
| **Strategy deployment full reference** (BYOS, overlays, demo↔live) | [docs/STRATEGY_DEPLOYMENT.md](docs/STRATEGY_DEPLOYMENT.md) |
| **Strategy authoring guide v2** (dataclass-as-truth, the `ntv3` CLI, the 6 authoring checks) | [docs/STRATEGY_AUTHORING_GUIDE.md](docs/STRATEGY_AUTHORING_GUIDE.md) |
| Canonical config superset — design (the `gen-template` 3-tier model) | [docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md](docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md) |
| **Operator guide v2** (CLI create/validate/deploy + dashboard observation, safe fleet restart) | [docs/OPERATOR_GUIDE.md](docs/OPERATOR_GUIDE.md) |
| Strategy plugin pattern — minimum viable overlay | [strategies.d/README.md](strategies.d/README.md) |
| Day-to-day operator guide | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Production deploy (TLS, HA, sizing) | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| REST + SSE API | [docs/API.md](docs/API.md) |
| Python SDK | [docs/SDK_INTEGRATION.md](docs/SDK_INTEGRATION.md) |
| Auth, sessions, password reset | [docs/SESSION_AND_PASSWORD.md](docs/SESSION_AND_PASSWORD.md) |
| Symptom → fix | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Migrating from V2 (historical data import) | [CHANGELOG.md — Appendix A](CHANGELOG.md#appendix-a--migrating-historical-data-from-a-v2-deployment-to-v3) |

### System / operator / maintainer docs ([`docs/sys_docs/`](docs/sys_docs/))

| Topic | Document |
|---|---|
| Architecture, trust zones, reconciliation | [docs/sys_docs/ARCHITECTURE.md](docs/sys_docs/ARCHITECTURE.md) |
| **Data-domain conformance register** (the five Mission data domains → live tables, type/retention invariants) | [docs/sys_docs/DATA_DOMAINS_P2.md](docs/sys_docs/DATA_DOMAINS_P2.md) |
| Day-2 operator runbooks | [docs/sys_docs/OPERATIONS.md](docs/sys_docs/OPERATIONS.md) |
| Docker / compose command reference | [docs/sys_docs/DOCKER_COMMANDS.md](docs/sys_docs/DOCKER_COMMANDS.md) |
| **CDC translator on-call runbook** | [docs/sys_docs/CDC_TRANSLATOR_RUNBOOK.md](docs/sys_docs/CDC_TRANSLATOR_RUNBOOK.md) |
| **DR drill runbook** (pgBackRest restore + translator replay) | [docs/sys_docs/DR_DRILL_RUNBOOK.md](docs/sys_docs/DR_DRILL_RUNBOOK.md) |
| **Redis-loss rehearsal** (transient outage + recovery validation) | [docs/sys_docs/REDIS_LOSS_REHEARSAL.md](docs/sys_docs/REDIS_LOSS_REHEARSAL.md) |
| Storage tiering architecture | [docs/sys_docs/STORAGE_TIERING.md](docs/sys_docs/STORAGE_TIERING.md) |
| **Distribution model** (why GHCR; why custom wheel; deployment paths) | [docs/sys_docs/DISTRIBUTION_MODEL.md](docs/sys_docs/DISTRIBUTION_MODEL.md) |
| **Release process** (maintainer's tag-and-publish runbook) | [docs/sys_docs/RELEASE_PROCESS.md](docs/sys_docs/RELEASE_PROCESS.md) |
| Active workstreams + sync gates | [docs/sys_docs/BUILD_PROCESS.md](docs/sys_docs/BUILD_PROCESS.md) |
| Vendored NT core overview | [docs/sys_docs/NAUTILUS_CORE.md](docs/sys_docs/NAUTILUS_CORE.md) |
| Canonical NT core release checklist | [docs/sys_docs/NT_CORE_RELEASE_CHECKLIST.md](docs/sys_docs/NT_CORE_RELEASE_CHECKLIST.md) |
| Signing-unification plan ([3.1.17] epic) | [docs/sys_docs/SIGNING_UNIFICATION_PLAN.md](docs/sys_docs/SIGNING_UNIFICATION_PLAN.md) |
| NUI integration map / fix plan / reviews | [docs/sys_docs/NUI_INTEGRATION_MAP.md](docs/sys_docs/NUI_INTEGRATION_MAP.md), [NUI_FIX_PLAN.md](docs/sys_docs/NUI_FIX_PLAN.md), [NUI_REVIEW_2026-05-09.md](docs/sys_docs/NUI_REVIEW_2026-05-09.md), [NUI_CODE_REVIEW_2026-05-09.md](docs/sys_docs/NUI_CODE_REVIEW_2026-05-09.md) |
| Schema rollbacks | [postgres/rollback/README.md](postgres/rollback/README.md) |
| Binance signing unification — `[3.1.17]` plan | [docs/sys_docs/SIGNING_UNIFICATION_PLAN.md](docs/sys_docs/SIGNING_UNIFICATION_PLAN.md) |
| CDC translator runbook (WS-3 Option E operations) | [docs/sys_docs/CDC_TRANSLATOR_RUNBOOK.md](docs/sys_docs/CDC_TRANSLATOR_RUNBOOK.md) |
| Release history (full version history) | [CHANGELOG.md](CHANGELOG.md) |
| Archived plan + handover docs (frozen historical records, includes deep-dive reconciliation architecture) | [docs/_archive/](docs/_archive/) |

### Redesign + audit corpus (forensic records — committed for traceability)

These docs underpin the A→B→B+ redesign program. They are frozen forensic records, not user-facing surfaces. Listed here so they are linked from the canonical README (per the cross-reference CI gate). Most operators will not need them; they're for engineers tracing why a particular decision was made.

| Topic | Document |
|---|---|
| **Canonical development plan (2026-06-11, self-contained — supersedes the A→B→B+ plan; start here)** | [docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md](docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md) |
| **Per-phase working split — status dashboard (single source of truth for item status)** | [docs/dev_plan/00_INDEX.md](docs/dev_plan/00_INDEX.md) |
| Milestone 0 (blackout + forensic capture) & Re-Arm milestone | [docs/dev_plan/01_MILESTONE_0_AND_REARM.md](docs/dev_plan/01_MILESTONE_0_AND_REARM.md) |
| Pre-B P0 runtime gates | [docs/dev_plan/02_PRE_B_P0_RUNTIME_GATES.md](docs/dev_plan/02_PRE_B_P0_RUNTIME_GATES.md) |
| Phase A (done) · Phase B · Phase B+ | [03_PHASE_A.md](docs/dev_plan/03_PHASE_A.md) · [04_PHASE_B.md](docs/dev_plan/04_PHASE_B.md) · [05_PHASE_BPLUS.md](docs/dev_plan/05_PHASE_BPLUS.md) |
| Phase C (deferred) · Phase D (safety boot) · Phase E (zero-trades) | [06_PHASE_C_DEFERRED.md](docs/dev_plan/06_PHASE_C_DEFERRED.md) · [07_PHASE_D.md](docs/dev_plan/07_PHASE_D.md) · [08_PHASE_E.md](docs/dev_plan/08_PHASE_E.md) |
| Phase F (PG hardening) · Phase G (WS reconciliation, signed) · Phase G v2 target design (node-per-account + multi-broker) · Track 3 (ghosts) · Phase H (stats archive) | [09_PHASE_F.md](docs/dev_plan/09_PHASE_F.md) · [10_PHASE_G.md](docs/dev_plan/10_PHASE_G.md) · [10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md](docs/dev_plan/10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md) · [10b_PHASE_G_EXECUTION_PLAN.md](docs/dev_plan/10b_PHASE_G_EXECUTION_PLAN.md) · [10c_PHASE_G_AUDIT.md](docs/dev_plan/10c_PHASE_G_AUDIT.md) · [11_TRACK3_GHOST_PREVENTION.md](docs/dev_plan/11_TRACK3_GHOST_PREVENTION.md) · [12_PHASE_H_PORTFOLIO_STATS_HISTORY_ARCHIVE.md](docs/dev_plan/12_PHASE_H_PORTFOLIO_STATS_HISTORY_ARCHIVE.md) |
| DB Plan 13 (initdb-replay fix) & Plan 14 (schema rationalization) + sub-designs | [13_DB_INITDB_REPLAY_FIX_AND_REBUILD.md](docs/dev_plan/13_DB_INITDB_REPLAY_FIX_AND_REBUILD.md) · [14_DB_SCHEMA_RATIONALIZATION.md](docs/dev_plan/14_DB_SCHEMA_RATIONALIZATION.md) · [14a_DB_TABLE_INVENTORY.md](docs/dev_plan/14a_DB_TABLE_INVENTORY.md) · [14b_DB_EVENTS_UNIFICATION_DESIGN.md](docs/dev_plan/14b_DB_EVENTS_UNIFICATION_DESIGN.md) · [14d_BASE_IMAGE_PINS.md](docs/dev_plan/14d_BASE_IMAGE_PINS.md) · [14e_DB_NAUTILUS_NAMESPACE_DESIGN.md](docs/dev_plan/14e_DB_NAUTILUS_NAMESPACE_DESIGN.md) · [14f_DB_CANONICAL_PROJECTION_DELETION.md](docs/dev_plan/14f_DB_CANONICAL_PROJECTION_DELETION.md) |
| Canonical redesign plan (A→B→B+) | [docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md](docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) |
| Phase B plain-English README (orientation for the dense plan) | [docs/PHASE_B_README.md](docs/PHASE_B_README.md) |
| Plan audit (verified findings) | [docs/COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md](docs/COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md) |
| Original redesign plan (superseded by A→B→B+) | [docs/COMPLEXITY_REDESIGN_PLAN_2026_05_20.md](docs/COMPLEXITY_REDESIGN_PLAN_2026_05_20.md) |
| B.0 safety-first boot — design memo | [docs/B0_SAFETY_FIRST_BOOT_DESIGN.md](docs/B0_SAFETY_FIRST_BOOT_DESIGN.md) |
| Phase A done milestone runbook | [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md) |
| A3.T2.3 operator endpoints — LD-6 tag-and-allowlist closure memo | [docs/A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md](docs/A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md) |
| A-6 instrument-provider sidecar integration memo | [docs/A6_SIDECAR_INTEGRATION_2026_05_31.md](docs/A6_SIDECAR_INTEGRATION_2026_05_31.md) |
| Redis memory audit (2026-05-31 cleanup) | [docs/REDIS_MEMORY_AUDIT_2026_05_31.md](docs/REDIS_MEMORY_AUDIT_2026_05_31.md) |
| On-call runbook v2 (post-A.4 alerts) | [docs/OPS_RUNBOOK_v2.md](docs/OPS_RUNBOOK_v2.md) |
| First weekly digest (Phase A baseline) | [docs/digest_2026_05_22.md](docs/digest_2026_05_22.md) |
| KPI-D baseline digest | [docs/digests/digest_2026_05_30.md](docs/digests/digest_2026_05_30.md) |
| Phase A sign-off digest (draft, awaiting operator signature) | [docs/digests/digest_2026_06_01_phase_A_done.md](docs/digests/digest_2026_06_01_phase_A_done.md) |
| Phase B sign-off digest | [docs/digests/digest_2026_06_19_phase_B_done.md](docs/digests/digest_2026_06_19_phase_B_done.md) |
| Phase B+ sign-off digest (BP-001..005) | [docs/digests/digest_2026_06_23_phase_bplus_done.md](docs/digests/digest_2026_06_23_phase_bplus_done.md) |
| Phase 15 universal command lifecycle (force_exit) | [docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md](docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md) |
| Kill-switch daily-loss + autonomous-close fix (2026-06-21) | [docs/dev_plan/KILLSWITCH_DAILY_LOSS_AND_AUTONOMOUS_CLOSE_FIX_2026_06_21.md](docs/dev_plan/KILLSWITCH_DAILY_LOSS_AND_AUTONOMOUS_CLOSE_FIX_2026_06_21.md) |
| 2026-05-23 fleet handover | [docs/HANDOVER_2026_05_23.md](docs/HANDOVER_2026_05_23.md) |
| 2026-05-20 dev kickoff handover | [docs/HANDOVER_DEV_KICKOFF_2026_05_20.md](docs/HANDOVER_DEV_KICKOFF_2026_05_20.md) |
| Gate 1 (NT core) review report | [docs/GATE1_REPORT.md](docs/GATE1_REPORT.md) |
| V2 → V3 historical data import | [docs/MIGRATING_FROM_V2.md](docs/MIGRATING_FROM_V2.md) |
| NUI dashboard table audit | [docs/NUI_TABLE_AUDIT_2026-05-09.md](docs/NUI_TABLE_AUDIT_2026-05-09.md) |
| NUI Wave-5 implementation plan | [docs/NUI_WAVE5_IMPL_PLAN.md](docs/NUI_WAVE5_IMPL_PLAN.md) |
| 2026-05-20 platform audit (verified) | [docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md](docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md) |
| 2026-05-20 platform audit (raw) | [docs/AUDIT_NT-V3_2026_05_20.md](docs/AUDIT_NT-V3_2026_05_20.md) |
| 2026-05-20 platform audit TODO list (verified) | [docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md](docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md) |
| 2026-05-20 platform audit TODO list (raw) | [docs/AUDIT_NT-V3_2026_05_20_TODO.md](docs/AUDIT_NT-V3_2026_05_20_TODO.md) |
| 2026-05-20 platform audit TODO list (A→B→B+ scope) | [docs/AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md](docs/AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md) |
| Redesign findings (DB, NUI, wiring, complexity, adversarial) | [10_db_findings.md](docs/10_db_findings.md), [11_nui_findings.md](docs/11_nui_findings.md), [12_wiring_findings.md](docs/12_wiring_findings.md), [13_complexity_findings.md](docs/13_complexity_findings.md), [14_adversarial_findings.md](docs/14_adversarial_findings.md) |
| Findings verification (DB, NUI, wiring, complexity, adversarial) | [20_db_verification.md](docs/20_db_verification.md), [21_nui_verification.md](docs/21_nui_verification.md), [22_wiring_verification.md](docs/22_wiring_verification.md), [23_complexity_verification.md](docs/23_complexity_verification.md), [24_adversarial_verification.md](docs/24_adversarial_verification.md) |
| Pre-execution inventory snapshots | [00_docs_inventory.md](docs/00_docs_inventory.md), [00_journey_today.md](docs/00_journey_today.md), [01_complexity_inventory.md](docs/01_complexity_inventory.md), [01_component_inventory.md](docs/01_component_inventory.md), [02_config_source_map.md](docs/02_config_source_map.md), [02_failure_modes_history.md](docs/02_failure_modes_history.md), [03_change_amplification_trace.md](docs/03_change_amplification_trace.md) |
| Redesign options (A/B/C analyses, before A→B→B+ was chosen) | [03_redesign_option_A_incremental.md](docs/03_redesign_option_A_incremental.md), [04_redesign_option_B_aggressive.md](docs/04_redesign_option_B_aggressive.md), [05_redesign_option_C_greenfield.md](docs/05_redesign_option_C_greenfield.md) |
| Cost / roadmap matrices | [06_comparison_matrix.md](docs/06_comparison_matrix.md), [07_roadmap_per_option.md](docs/07_roadmap_per_option.md), [08_phase_b_endpoint_analysis.md](docs/08_phase_b_endpoint_analysis.md) |

### Working records — hardening plans, audits, fix-logs, handovers (frozen, engineer-facing)

These are internal working records committed for traceability. They are **not**
user-facing surfaces; most operators will never need them. They are linked here
so the README cross-reference CI gate stays green (`tests/test_i_installer_and_docs.py`).
New audit/handover/plan docs added under `docs/` must be linked here (or filed
under an already-excluded tree — `docs/_archive/`, `docs/sys_docs/_forensics/`,
`docs/nautilus_core_docs/`) or that gate turns red.

| Topic | Document(s) |
|---|---|
| **P1/P2 hardening — canonical ticket plan + sub-plans** | [PLAN_FINAL_P1_P2_TICKETS.md](docs/PLAN_FINAL_P1_P2_TICKETS.md) · [PLAN_P1_SECURITY_SECRETS.md](docs/PLAN_P1_SECURITY_SECRETS.md) · [PLAN_P2_DB_INTEGRITY.md](docs/PLAN_P2_DB_INTEGRITY.md) |
| P1/P2 hardening — append-only fix logs | [FIX_LOG_P1.md](docs/FIX_LOG_P1.md) · [FIX_LOG_P2.md](docs/FIX_LOG_P2.md) |
| P1/P2 hardening — plan audits | [AUDIT_P1.md](docs/sys_docs/_audit/2026-07-03_p1p2_plan_audits/AUDIT_P1.md) · [AUDIT_P2_01-06.md](docs/sys_docs/_audit/2026-07-03_p1p2_plan_audits/AUDIT_P2_01-06.md) · [AUDIT_P2_07-09.md](docs/sys_docs/_audit/2026-07-03_p1p2_plan_audits/AUDIT_P2_07-09.md) · [AUDIT_P2_10-12_ALEMBIC_VERIFICATION.md](docs/sys_docs/_audit/2026-07-03_p1p2_plan_audits/AUDIT_P2_10-12_ALEMBIC_VERIFICATION.md) |
| P1/P2 hardening — live-apply evidence | [p1-05-pg-grants.md](docs/sys_docs/_evidence/2026-07/p1-05-pg-grants.md) · [t-p2-03-live-apply.md](docs/sys_docs/_evidence/2026-07/t-p2-03-live-apply.md) · [t-p2-04-operational-numeric.md](docs/sys_docs/_evidence/2026-07/t-p2-04-operational-numeric.md) · [t-p2-05-live-apply.md](docs/sys_docs/_evidence/2026-07/t-p2-05-live-apply.md) |
| Restart drawdown rollout | [restart-drawdown-baseline-rollout.md](docs/sys_docs/runbooks/restart-drawdown-baseline-rollout.md) |
| Recent feature implementation plans | [2026-07-19-pnl-display-telegram-bridge-plan.md](docs/superpowers/plans/2026-07-19-pnl-display-telegram-bridge-plan.md) · [2026-07-22-conditional-order-reconciliation.md](docs/superpowers/plans/2026-07-22-conditional-order-reconciliation.md) · [2026-07-23-individual-strategy-pause-resume.md](docs/superpowers/plans/2026-07-23-individual-strategy-pause-resume.md) · [2026-07-30-nt-core-portfolio-integration.md](docs/superpowers/plans/2026-07-30-nt-core-portfolio-integration.md) · [2026-08-04-risk-engine-core-integration.md](docs/superpowers/plans/2026-08-04-risk-engine-core-integration.md) · [2026-08-07-nui-manual-recovery-controls.md](docs/superpowers/plans/2026-08-07-nui-manual-recovery-controls.md) · [2026-08-08-nui-capital-overleverage.md](docs/superpowers/plans/2026-08-08-nui-capital-overleverage.md) |
| NT V4 M2B modular validation authorities | [M2B reuse-first validation design](docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md) · [M2B.1 modular validation and S11 simulation plan](docs/superpowers/plans/2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md) · [M2B.1 trusted-source completion amendment](docs/superpowers/plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md) · [M2B.1 evidence-based storage estimation design](docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md) · [M2B.1 storage estimation implementation plan](docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md) · [M2B.2 modular restart-readiness plan](docs/superpowers/plans/2026-12-04-v4-m2b2-modular-restart-readiness.md) |
| Portfolio/accounting and safety tickets | [PORTFOLIO_ACCOUNTING_INTEGRATION.md](docs/PORTFOLIO_ACCOUNTING_INTEGRATION.md) · [TICKET_2026_07_26_KILL_SWITCH_METADATA_WATERMARK_GRANT.md](docs/TICKET_2026_07_26_KILL_SWITCH_METADATA_WATERMARK_GRANT.md) · [TICKET_2026_07_27_NUI_CAPITAL_TRADE_JOURNAL.md](docs/TICKET_2026_07_27_NUI_CAPITAL_TRADE_JOURNAL.md) · [TICKET_2026_07_30_S3_PAUSED_POSITIONS_UNMANAGED.md](docs/TICKET_2026_07_30_S3_PAUSED_POSITIONS_UNMANAGED.md) · [TICKET_2026_08_05_NAUTILUS_CORE_LOGGING_INTEGRATION.md](docs/TICKET_2026_08_05_NAUTILUS_CORE_LOGGING_INTEGRATION.md) |
| 2026-06-10 full-system complexity audit corpus | [NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md](docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md) · [NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md](docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md) · [NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md](docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md) · [NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_ADVERSARIAL_REVIEW_2026_06_10.md](docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_ADVERSARIAL_REVIEW_2026_06_10.md) · [NT_V3_COMPLEXITY_AUDIT_ADVERSARIAL_MEMORY_2026_06_10.md](docs/sys_docs/_audit/NT_V3_COMPLEXITY_AUDIT_ADVERSARIAL_MEMORY_2026_06_10.md) · [NT_V3_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md](docs/sys_docs/_audit/NT_V3_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md) · [NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md](docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md) · [NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md](docs/sys_docs/_plan_audit/NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md) · [COMPLEXITY_AUDIT_LOG.md](docs/COMPLEXITY_AUDIT_LOG.md) |
| Layered adversarial audit (L-series) | [L-1-security.md](docs/sys_docs/_audit/L-1-security.md) · [L-2-concurrency.md](docs/sys_docs/_audit/L-2-concurrency.md) · [L-3-financial.md](docs/sys_docs/_audit/L-3-financial.md) · [L-4-chaos.md](docs/sys_docs/_audit/L-4-chaos.md) · [L-5-trading.md](docs/sys_docs/_audit/L-5-trading.md) · [L-6-frontend.md](docs/sys_docs/_audit/L-6-frontend.md) · [L-6-frontend-deep.md](docs/sys_docs/_audit/L-6-frontend-deep.md) · [L-7-api.md](docs/sys_docs/_audit/L-7-api.md) · [L-8-ops.md](docs/sys_docs/_audit/L-8-ops.md) |
| Plan audits (PA-series) + NUI adversarial audits | [PA-1-db-sql.md](docs/sys_docs/_plan_audit/PA-1-db-sql.md) · [PA-2-manager-core.md](docs/sys_docs/_plan_audit/PA-2-manager-core.md) · [PA-3-frontend.md](docs/sys_docs/_plan_audit/PA-3-frontend.md) · [PA-4-remaining-and-sequence.md](docs/sys_docs/_plan_audit/PA-4-remaining-and-sequence.md) · [NUI_ADVERSARIAL_AUDIT_2026-05-09.md](docs/sys_docs/NUI_ADVERSARIAL_AUDIT_2026-05-09.md) · [NUI_ADVERSARIAL_AUDIT_PLAN.md](docs/sys_docs/NUI_ADVERSARIAL_AUDIT_PLAN.md) · [NUI_PLAN_ADVERSARIAL_AUDIT_2026-05-09.md](docs/sys_docs/_plan_audit/NUI_PLAN_ADVERSARIAL_AUDIT_2026-05-09.md) |
| Phase audits + specs (G0 / I / Phase-0 / Phase-15) | [10d_PHASE_G0_MARGIN_SAFETY.md](docs/dev_plan/10d_PHASE_G0_MARGIN_SAFETY.md) · [16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md](docs/dev_plan/16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md) · [PHASE0_AUDIT_V2_2026_07_03.md](docs/PHASE0_AUDIT_V2_2026_07_03.md) · [PHASE15_LIVE_STATE_REAUDIT_REMEDIATION_2026_06_20.md](docs/sys_docs/_audit/PHASE15_LIVE_STATE_REAUDIT_REMEDIATION_2026_06_20.md) · [PHASE15_UNIVERSAL_COMMAND_LIFECYCLE_LEAD_AUDIT_2026_06_19.md](docs/sys_docs/_audit/PHASE15_UNIVERSAL_COMMAND_LIFECYCLE_LEAD_AUDIT_2026_06_19.md) |
| Session handovers (A3 → Wave 4 / T-P2) | [HANDOVER_2026_05_28_A3T4.md](docs/HANDOVER_2026_05_28_A3T4.md) · [HANDOVER_2026_05_28_A3T5_BG.md](docs/HANDOVER_2026_05_28_A3T5_BG.md) · [HANDOVER_2026_05_29_A3T5_BETA1.md](docs/HANDOVER_2026_05_29_A3T5_BETA1.md) · [HANDOVER_2026_05_30_POLISH_BATCH.md](docs/HANDOVER_2026_05_30_POLISH_BATCH.md) · [HANDOVER_2026_07_12.md](docs/HANDOVER_2026_07_12.md) · [HANDOVER_2026_07_12_wave4.md](docs/HANDOVER_2026_07_12_wave4.md) · [HANDOVER_2026_07_13_t_p2_07.md](docs/HANDOVER_2026_07_13_t_p2_07.md) · [HANDOVER_2026_07_13_t_p2_08.md](docs/HANDOVER_2026_07_13_t_p2_08.md) |
| Other working records (spec/threat-model/session/plan) | [A8_SPEC_REINTERPRETATION_2026_05_30.md](docs/A8_SPEC_REINTERPRETATION_2026_05_30.md) · [INTEGRATION_CHECKLIST.md](docs/INTEGRATION_CHECKLIST.md) · [MULTI_EXCHANGE_PLAN.md](docs/MULTI_EXCHANGE_PLAN.md) · [OPEN_QUESTIONS.md](docs/OPEN_QUESTIONS.md) · [SESSION_STATE.md](docs/SESSION_STATE.md) · [THREAT_MODEL_v2.md](docs/sys_docs/THREAT_MODEL_v2.md) · [POSITION_INJECTION_PLAN.md](docs/sys_docs/POSITION_INJECTION_PLAN.md) · [2026-06-21_session_recon_3g_mcl5_reconcile.md](docs/sys_docs/_sessions/2026-06-21_session_recon_3g_mcl5_reconcile.md) |
| Identity-repair and open-trade-dust working records | [hide-open-trade-dust design](docs/superpowers/specs/2026-10-06-hide-open-trade-dust-design.md) · [hide-open-trade-dust plan](docs/superpowers/plans/2026-10-06-hide-open-trade-dust.md) · [universal reconciliation identity-repair design](docs/superpowers/specs/2026-10-06-universal-reconciliation-identity-repair-design.md) · [identity-repair integration plan](docs/superpowers/plans/2026-10-09-universal-reconciliation-identity-repair-integration.md) · [identity-repair operator runbook](docs/sys_docs/runbooks/reconciliation-identity-repair-operator.md) · [cross-repository handoff](docs/superpowers/startup/reconciliation-identity-repair/CROSS_REPOSITORY_HANDOFF.md) · [initial execution checklist](docs/superpowers/startup/reconciliation-identity-repair/INITIAL_EXECUTION_CHECKLIST.md) · [project startup record](docs/superpowers/startup/reconciliation-identity-repair/PROJECT_STARTUP_RECORD.md) · [risk snapshot](docs/superpowers/startup/reconciliation-identity-repair/RISK_SNAPSHOT.md) |
| Binance accounting design and phased implementation records | [rolling virtual-wallet design](docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md) · [rolling-wallet phased implementation](docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md) · [development handoff](docs/superpowers/plans/2026-10-26-binance-pnl-rolling-wallet-development-handoff.md) · [phase 4 execution](docs/superpowers/plans/2026-10-30-binance-pnl-phase4-execution.md) · [phase 4 task 43](docs/superpowers/plans/2026-11-09-binance-accounting-phase4-task43.md) · [phase 4 task 44](docs/superpowers/plans/2026-11-10-binance-accounting-phase4-task44.md) · [phase 4/5 standing authorization](docs/superpowers/plans/2026-11-19-binance-accounting-phase4-phase5-standing-authorization.md) · [task 47 demo reset/deployment](docs/superpowers/plans/2026-11-19-binance-accounting-task47-demo-reset-deployment.md) |
| Binance accounting operator runbooks | [coordinator](docs/sys_docs/runbooks/accounting-coordinator.md) · [reconciliation](docs/sys_docs/runbooks/accounting-reconciliation.md) · [release evidence](docs/sys_docs/runbooks/accounting-release-evidence.md) · [reset](docs/sys_docs/runbooks/accounting-reset.md) |
| Binance accounting execution handoff | [next-session prompt](docs/superpowers/startup/binance-pnl-rolling-wallet/NEXT_SESSION_PROMPT.md) |
| Baseline-v2 recovery and qualification authority | [canonical qualification plan](docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md) · [governance amendment design](docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md) |
| USDT-M subaccount architecture authority | [master implementation plan](docs/superpowers/plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md) · [migration proposal](docs/superpowers/plans/2026-11-21-usdtm-subaccount-migration-proposal.md) · [architecture audit](docs/superpowers/specs/2026-11-21-usdtm-subaccount-architecture-audit.md) · [development governance](docs/superpowers/specs/2026-11-22-development-governance-and-strategy-lifecycle-design.md) · [context authority](docs/superpowers/specs/2026-11-22-usdtm-subaccount-context-authority-and-validity-audit-design.md) · [whole-system validity audit](docs/superpowers/startup/usdtm-subaccount-migration/WHOLE_SYSTEM_VALIDITY_AUDIT.md) · [project startup record](docs/superpowers/startup/usdtm-subaccount-migration/PROJECT_STARTUP_RECORD.md) · [risk snapshot](docs/superpowers/startup/usdtm-subaccount-migration/RISK_SNAPSHOT.md) · [initial checklist](docs/superpowers/startup/usdtm-subaccount-migration/INITIAL_EXECUTION_CHECKLIST.md) |
| Subaccount authority reconciliation and stopped PLAN-T00 handoff | [reconciliation plan](docs/superpowers/plans/2026-11-25-subaccount-authority-reconciliation.md) · [startup record](docs/superpowers/startup/subaccount-authority-reconciliation/PROJECT_STARTUP_RECORD.md) · [risk snapshot](docs/superpowers/startup/subaccount-authority-reconciliation/RISK_SNAPSHOT.md) · [initial checklist](docs/superpowers/startup/subaccount-authority-reconciliation/INITIAL_EXECUTION_CHECKLIST.md) · [PR #151 abandonment](docs/superpowers/startup/subaccount-authority-reconciliation/PR_151_ABANDONMENT.md) · [PLAN-T00 handoff](docs/superpowers/startup/usdtm-subaccount-migration/PLAN_T00_HANDOFF.md) |

## Two install paths

**Trusted runtime modes** (managed `reduce_position` + native execution reconciliation enabled):

- **`local`** (default for `./scripts/start.sh`) — runner image builds the wheel
  from vendored `nautilus_core/` at image-build time on your host.
- **`release-wheel`** (default for GHCR-pulled images) — runner image baked with
  a CI-built canonical wheel from the same vendored source.

Both modes produce identical runtime behavior. Use `release-wheel` for
production deploys via `docker-compose.prod.yml`; use `local` for development
or fresh-source builds.

1. **Build from source — `local` mode** —
   `./scripts/start.sh` builds every image locally from the cloned repo,
   including a source install of the vendored `nautilus_core/` into the
   strategy runner image.
2. **Pull pre-built — `release-wheel` mode (production)** — once your fork has
   cut a tagged release via GitHub Actions
   (see [docs/sys_docs/RELEASE_PROCESS.md](docs/sys_docs/RELEASE_PROCESS.md)), operators pull the GHCR
   images that were built from this repo's canonical NT core wheels:
   ```bash
   GHCR_OWNER=<your-org> NT_V3_VERSION=v3.1.17 \
   NT_V3_RUNNER_IMAGE=ghcr.io/<your-org>/nt-v3-nautilus-runner:v3.1.17 \
     docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
   ```

**Vendor fallback** (PyPI `nautilus-trader==1.224.0`) is intentionally
degraded: managed `reduce_position` and native execution reconciliation are
disabled. Only used when neither trusted mode is available.

> **Critical checkpoint:** trusted runtimes are `local` and `release-wheel`.
> If you bypass those and force a vendor NT runtime, managed
> `reduce_position` and execution reconciliation are disabled by design. Do not
> run live/demo operator reductions on a vendor NT runtime. If an operator
> pulls a pre-built vendor image directly, they must leave
> reduce/reconciliation workflows off until they return to a trusted runtime.

## Make targets

```bash
make start     # start the stack
make stop      # stop the stack (data preserved)
make restart   # stop + start
make status    # show container health
make logs      # tail all logs
make health    # GET /api/v1/admin/health
make smoke     # run smoke test suite
make build     # rebuild Docker images
make pg-backup # backup postgres
make pg-vacuum # VACUUM ANALYZE
make shell-manager   # bash shell in manager
make shell-postgres  # psql shell in postgres
```

Plus operational scripts under `scripts/`:

```bash
./scripts/watchdog.sh           # cron-friendly liveness check
./scripts/backup.sh             # pg_dump + retention
./scripts/restore.sh            # interactive restore from backup
./scripts/daily-health.sh       # DBA-style daily snapshot
./scripts/security-audit.sh     # per-container hardening check
./scripts/emergency-restart.sh  # graceful full-stack restart
./scripts/migrate-v2-data.sh    # one-shot V2 → V3 historical import
```

## Connect your NautilusTrader strategy

Add `nui_bridge_actor.py` to your strategy's actors list:

```python
from shared.nui_bridge_actor import NuiBridgeActor, NuiBridgeActorConfig

bridge_config = NuiBridgeActorConfig(
    pg_dsn=os.environ["POSTGRES_DSN"],     # or POSTGRES_DSN_FILE
    strategy_id="my_strategy",
    heartbeat_interval_secs=30,
)

node_config = TradingNodeConfig(
    actors=[bridge_config],
    ...
)
```

The bridge actor publishes live P&L, heartbeats, and risk state via
PostgreSQL NOTIFY. See [docs/SDK_INTEGRATION.md](docs/SDK_INTEGRATION.md).

## Automate with the Python SDK

```python
import os

from nui.sdk.client import NTClient

client = NTClient(
    base_url="http://localhost:8095",
    password=(os.environ["NUI_PASSWORD"]),
)

strategies = client.list_strategies()
trades = client.get_trades("my_strategy-001")
client.force_exit("my_strategy-001", "trade_abc123")

for event_type, payload in client.stream_events():
    if event_type == "upnl_tick":
        print(payload["upnl_usdt"])
```

## Project structure

```
NT-V3/
├── nui/                       ← Dashboard manager + SDK
├── runner/                    ← nt-v3-nautilus-runner Dockerfile (shared by strategies)
├── ops/
│   ├── binance-data-updater/  ← B3: market-data autopilot
│   └── health-monitor/        ← B2: container + PG-freshness watcher
├── strategy_actor/shared/     ← Shared Python modules (bridge actor, mixins)
├── strategies.d/              ← Operator strategy plugins (gitignored)
├── nautilus_core/             ← Vendored NautilusTrader 1.224.0
├── postgres/
│   ├── init/                  ← 28 forward migrations
│   └── rollback/              ← reverse migrations + README
├── scripts/                   ← start, stop, init-secrets, watchdog, backup, …
├── installer/                 ← Cross-platform install wrappers
├── examples/                  ← integration_example.py, minimal_strategy.py
├── tests/                     ← pytest suite (~197 test functions)
├── docs/                      ← All documentation
├── .github/workflows/         ← release.yml (GHCR multi-arch CI)
├── docker-compose.yml         ← Platform services (no strategies)
├── docker-compose.prod.yml    ← Override: GHCR-pull instead of local-build
├── docker-compose.dev.yml     ← Override: dev-port + extra logging
├── Makefile
└── VERSION
```

## License

NT-V3 is MIT licensed. See [LICENSE](LICENSE).

The vendored NautilusTrader core is LGPL-3.0. See `nautilus_core/LICENSE`.
