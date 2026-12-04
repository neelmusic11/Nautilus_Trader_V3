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
- Implementation allowed: `no`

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

Stop at the execution gate with the approved, independently reviewed
specification and separate READY B.1/B.2 plans. Before B.1 begins, raise free
space above `25,000,000,000` bytes, pass dataset/worktree/catalog post-run
headroom, freshly revalidate exact platform/golden/deployed-delta sources, and
obtain separate implementation plus public-download approval. B.2 remains
prohibited until B.1 and its reviewed `m2b-p1y-qualification` are accepted and
B.2 receives separate execution approval.
