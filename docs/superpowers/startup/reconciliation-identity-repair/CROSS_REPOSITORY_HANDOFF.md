# Universal Reconciliation Identity Repair — Cross-Repository Handoff

**Recorded:** 2026-10-07

This record is the execution boundary required before any feature edit in the
external strategy repository. It records observations only; it does not grant
permission to deploy, restart a container, run a live repair, or mutate
production data.

## Isolated implementation worktrees

| Repository responsibility | Isolated worktree | Branch | HEAD at record time |
| --- | --- | --- | --- |
| NT-V3 schema, manager APIs, UI, SDK compatibility, dry run, and runbook | `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair` | `codex/universal-reconciliation-identity-repair` | `6516179d6d4d5c0152930f95e947e8e66780019b` (`fix: remove identity repair scope guard on rollback`) |
| Nautilus strategy bridge and strategy tests | `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair` | `codex/universal-reconciliation-identity-repair` | `dabda68f268b997dcb3030ca798c12eb4735370b` (`Wire live strategies for safety lane and core logging`) |

The primary repositories are intentionally not implementation locations:

| Primary repository | Branch at inspection | Boundary status |
| --- | --- | --- |
| `/home/neelesh/NT-V3` | `codex/windows-release-wheels` | Dirty; preserve all existing changes. |
| `/home/neelesh/Nautilus_Strategies` | `codex/nui-single-journal-pnl-capital` | Dirty; preserve all existing changes. |

## Pre-existing dirty target paths

The following feature-adjacent paths were already dirty in the primary
worktrees when this boundary was recorded. They are not part of this feature
unless their owner supplies a clean, reviewed handoff. Do not copy, overwrite,
stage, reset, stash, or resolve their existing hunks from either primary
worktree.

| Primary repository | Pre-existing dirty feature-adjacent paths |
| --- | --- |
| NT-V3 | `nui/manager/static/v3/components/v3_app.jsx`; `nui/manager/static/v3/data/nt_data.js`; `nui/manager/static/v3/dist/v3_app.js`; `docs/superpowers/plans/2026-10-06-universal-reconciliation-identity-repair.md` (untracked) |
| Nautilus_Strategies | `strategies/shared/nui_bridge_actor.py`; `strategies/shared/position_reconciler.py`; `strategies/shared/tests/test_position_close_writeback.py` |

At record time the strategy implementation worktree itself is clean and **no
external strategy source has changed for this identity-repair execution**.
The NT-V3 implementation worktree contains one pre-existing, unrelated
untracked file, `docs/superpowers/plans/2026-10-06-universal-reconciliation-identity-repair-preflight-addendum.md`; it remains outside this task's ownership.

## Approved scope and ownership

The approved design and implementation plan limit this feature to a durable,
evidence-driven reconciliation identity-repair workflow. Ownership is:

| Owner | Permitted feature area |
| --- | --- |
| NT-V3 worktree | Migration and rollback, manager reconciliation API/read model, UI counters and Health → Reconciliation views, SDK compatibility protections, dry-run tooling, tests, and operator runbook. |
| Nautilus_Strategies worktree | Pure evidence/fingerprint module, `NUIBridgeActor` candidate observation and sole rebind command claim/verification path, and strategy/bridge tests. |

The only permitted journal identity mutation is the bridge-owned,
candidate-versioned compare-and-swap update of `live_trades.nt_position_id`.
No feature path may use `recon_adopt`, mark-closed, purge, or symbol-only
matching as ownership proof. Automatic enqueue remains disabled until all
specified compatibility, test, review, and operator dry-run gates are
satisfied.

## Safe editing rule

Before every feature edit, inspect the target's current diff and status. Add
only the files explicitly named by the approved plan; stage and commit only
task-owned paths in the relevant isolated worktree. If a target has an
overlapping pre-existing change, stop and request owner direction rather than
overwriting, rebasing, resetting, stashing, or bulk-formatting it. Preserve the
two primary dirty worktrees unchanged.

No implementation action in either worktree authorizes production deployment,
container rebuild/restart, live repair, command enqueue, or production data
mutation. Those require the documented verification, read-only dry run, rollout
plan, and explicit operator approval.

## Current Task 0 pre-edit handoff — 2026-10-10

This entry supersedes only the stale worktree/status observations above. It does
not supersede the approved scope, mutation boundary, or safe editing rule.

- Integration worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration`
- Integration branch: `codex/universal-reconciliation-identity-repair-integration`
- Pre-edit HEAD: `c87b33dc5ea343710176545223fede1fab41312b`
- Current `origin/main` and merge base: `82c903c940788573a5a4fbfd79d31b1a532bffe2`
- Divergence at inspection: 13 commits ahead, 0 behind.
- Dirty-hunk inspection: no unstaged or staged paths; `git diff --check`
  passed. There are no overlapping edits to resolve before Task 0 validation.
- Named owner approval: `neelesh` (`neelmusic11@gmail.com`), repository owner
  and requesting operator, explicitly approved the constrained Task 0 sequence
  in the 2026-10-10 continuation request. This approval is limited to isolated
  build/test, audit, and TDD corrections on the review branches.
- Ownership amendment source: no standalone 2026-10-09 amendment file or commit
  was found in this integration branch/history. The explicit amendment in the
  2026-10-10 operator request controls: legacy orphan-close sends only bare
  `GeneratePositionStatusReports`; identity mismatch sends only the readiness
  query and consumes only its envelope; neither trigger may issue both requests;
  readiness must not enter orphan-close or core reconciliation handling.
- Preserved boundaries: no deployment, production-data mutation, live repair,
  container rebuild/restart, schema application, automatic repair, or merge to
  `main` is authorized. Both canonical roots and all protected recovery assets
  remain outside the edit boundary.

### Task 0 validation outcome

- The isolated core build completed from `nautilus_core/` with
  `make VERBOSE=true build-debug`; both required extension imports resolved from
  this integration worktree.
- The final four-file readiness suite passed with `221 passed`. The command used
  `-o addopts=''` only because the isolated environment lacks the provider for
  stale `--new-first --failed-first` ordering options; assertions and selected
  tests were unchanged.
- Independent audit confirmed that readiness publishes only its terminal
  envelope and does not invoke legacy report publication, mass status, or core
  reconciliation helpers. PR #146 contains no bridge dual-request routing.
- Audit-discovered monotonic-generation, verified-mode-proof, and
  canceled-flight cleanup defects were corrected through TDD and then approved
  by independent spec-compliance and code-quality reviews.
- Task 0 validation does not authorize repair-writer/migration execution,
  automatic enqueue, deployment, or merge. The Strategies routing split remains
  a separate fresh-current-main worktree task.

## Bridge execution-client routing decision — 2026-10-11

The operator approved the following Task 0 bridge boundary after the first
adversarial audit found that `MessageBus.topics()` exposes subscriber topics,
not the normal execution clients registered directly with the execution
engine. Topic discovery is therefore not an admissible source of the readiness
`client_id`.

- `GeneratePositionReadiness` keeps its explicit, core-versioned `client_id`,
  `account_id`, `request_id`, and instrument contract. Core continues to own
  the registry, single-flight key, generation, timeout, and terminal envelope.
- The composition root passes the exact configured execution-client ID into
  `NUIBridgeConfig` only when the node has exactly one execution client. The
  bridge does not infer it from venue names, account prefixes, symbols, or
  message-bus topics.
- The configuration is broker-neutral: a future single-client Bybit, Kraken,
  or other adapter supplies its configured client ID through the same field;
  no `BINANCE` constant or adapter-specific identity rule belongs in the
  bridge.
- Zero-client, dry-run, and multi-client/dual nodes fail closed and emit no
  readiness request. Supporting a multi-client node later requires an explicit
  reviewed account-to-client mapping; it must not be guessed from position
  data.
- When the cache has an authoritative opening-order-to-client mapping, the
  bridge may use it only as a consistency check against the configured value.
  A conflict rejects the request; absence does not weaken the explicit
  composition-root binding.
- This routing value is transport scope, not ownership proof. Only the strict,
  fresh, raw-native readiness envelope may become identity-repair evidence.

The operator also approved gating the Task-0-only strategy test module when the
installed vendor wheel lacks the new public contracts, paired with a separate
always-runnable compatibility test proving the bridge imports and fails closed
without readiness support. This decision does not enable automatic repair or
authorize any runtime, deployment, database, or production-state change.

## Repair mutation ownership amendment — 2026-10-13

This later operator-approved boundary supersedes the earlier statement that
`NUIBridgeActor` directly updates `live_trades.nt_position_id`:

- the bridge is the readiness/cache proof orchestrator and never issues direct
  journal identity SQL;
- the manager submits authenticated intent as repair ID plus expected candidate
  version and never supplies or directly writes free-form identity values;
- one versioned `SECURITY DEFINER` database command function owns candidate and
  journal locking, exact-scope/version/hash/revision checks, the one-column CAS,
  immutable audit insertion, and the `pending_verification` transition;
- automatic enqueue, migration application, live repair, and deployment remain
  disabled and outside the current authorization.
