# V4 M2B Project Startup Record

## Project

- Name: NT V4 — S11 non-live simulation and restart/data-readiness proof
- Date: 2026-12-04 (Asia/Dubai)
- Approved decision: C1, reuse-first hybrid
- Requested by: repository owner/user

## Startup Decision

- Gate mode: `hard-gate`
- Project type: `migration` plus data-pipeline and simulation integration
- Risk level: `critical` because the source strategy is trading and financial
  behavior, even though this milestone is strictly non-live
- Repo state: `inspect-first`
- Selected workflow: validated design -> written specification -> independent
  specification review -> user approval -> implementation planning -> isolated
  TDD -> independent review -> exact-SHA CI
- Implementation allowed: `yes` for V4-2B.1 fixture/offline development under
  the approved plan. As amended on 2026-12-06, scoped commits and normal
  non-force pushes of the two named feature branches are allowed after offline
  closeout. Task 13, PR/merge/release/deployment, production access, and B.2
  remain separately gated.

## Approved Scope

- `V4-2B.1`: integrate S11 in simulation/non-live validation.
- `V4-2B.2`: prove data readiness, strategy state/reconciliation restart,
  duplicate/out-of-order handling, and persistent desired pause in disposable
  resources.
- Use the C1 architecture: official Binance Spot archives first, existing
  credential-free REST code for tail/gap repair, native Nautilus catalog,
  existing S11 calculations, and existing lifecycle/archive safety patterns.
- Bind the controlled golden baseline to strategy main merge
  `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa`; characterize deployed accounting
  integration `0aa85dae7a3764c57eda2b80b9249b105c8dabec` separately.
- Treat S11 as the first source-locked strategy adapter, not as the validation
  framework. Acquisition, normalization, catalog publication, feature/signal
  evaluation contracts, entry-gate tracing, simulation orchestration, and
  restart proof must have strategy-neutral interfaces and configuration so
  later strategies can add adapters without forking the pipeline.
- Treat those adapters as trusted, reviewed, source-locked project code. The
  explicit registry is a symbolic allowlist/integrity control, not a
  same-process sandbox for hostile Python plugins.
- Use the explicit states `development_complete`,
  `external_qualification_complete`, and `release_eligible`; Task 13 blocks the
  latter two but not offline development completion or feature-branch sync.

## Explicit Non-Authority

- No V4-2C or later task.
- No release, image, wheel, tag, deployment, live/paper exchange connection,
  exchange credential, production database, production service, or production
  data access.
- No strategy alpha/risk behavior change in this milestone.
- No worktree, download, or disk-heavy action until free space is at least
  `25,000,000,000` bytes and a dataset-specific headroom preflight passes.

## Data Boundary

- Current supported cadence: operational Spot 5m ingestion and live Spot bars,
  with an ambiguous/futures-backed PostgreSQL 1h warmup path.
- Consumer-required cadence: unambiguous Binance Spot 5m and 1h bars.
- Canonical M2B source: official Binance public archive artifacts and their
  checksum files; public REST is repair-only.
- Required universe: resolved from the selected S11 configuration, currently
  155 tradable pairs plus BTC (156 unique symbols), never a downloader constant.
- Required window: configurable; default `P1Y`; every run seals the resolved
  UTC interval.

## Immediate Next Step

Continue from the clean local B.1 candidates recorded in the 2026-12-06 plan
amendment. Commit the amendment separately, perform the focused trusted-source
conformance check, run offline Task 14A, and normally push the strategy feature
branch before the platform feature branch. Do not run Task 13 until a new
explicit download/execution instruction and fresh projected post-run headroom
check pass. B.2 remains prohibited until B.1's reviewed
`m2b-p1y-qualification` is accepted and B.2 receives separate approval.
