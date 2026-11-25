# NT-V3 Whole-System Validity Audit

**Status:** reviewed pre-implementation authority companion, reconciled to deployed
GitHub `main`; generated lock/tooling remains Task 0 work

**Date:** 2026-11-22

**Architecture-authority reconciliation:** 2026-11-25. Approved content was restored
from commit `964fa955bed25995c0f820ac4dfae73fdf0ad632` (tree
`b9a3bafc1aa16366ebd92eb94c277a83984343b2`) onto deployed GitHub `main`
`3af26a9536547dbe7df61ae0c9224a2eb4007546` (tree
`eb0387ac84b78b47710312c60dbd5a2a4be037ce`) without importing runtime history.

**Reciprocal authority:** [master implementation plan](../../plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md), [context-authority design](../../specs/2026-11-22-usdtm-subaccount-context-authority-and-validity-audit-design.md), and the non-authorizing [PLAN-T00 handoff](PLAN_T00_HANDOFF.md)

## 1. Audit verdict

The corrected task graph is structurally implementable and acyclic. No runtime feature is
accepted merely because it is described: each task is fail-closed by its inline contract,
its reciprocal entry below, immutable feasibility evidence, predecessor interfaces, and a
state-bound receipt. Tasks 16, 17, and 18 remain externally blocked until their exact
capability and one-shot approval predicates become true. Task 13 may start one selected
product lane at a time after the offline release gate; each lane's action remains
blocked until its own entitlement and one-shot approval exist, and whole-task completion
requires both lanes. Task 14 may analyze the two accepted canary domains, but each
policy application remains separately blocked by its one-shot external gate. Task 17
is optional and has no critical-path consumer.

The audit rejects five feature shapes by construction:

1. lifecycle repair by repeated polling or process restart;
2. aggregate-net or generic liquidation as a Hedge-mode exact exit;
3. query-end, timer expiry, or native reconciliation completion as publication proof;
4. cross-product reuse of Futures/Spot canary or finality evidence;
5. governance memory, agent summaries, or an uncommitted working tree as authority.

The first accepted binding lifecycle is `ATTESTING`; pre-binding preparation is a durable
bootstrap goal, not a `PROVISIONED` binding state. `WAITING_FOR_TREASURY` and
`WAITING_FOR_OPERATOR` are goal statuses, not desired lifecycle states. Capital,
drawdown, or evidence invalidation may set the runner's effective native risk to
`REDUCING` and request a manager transition, but only the manager writes desired state.

## 2. Architecture slices and sole authority

| Slice | Sole writer / authority | Derived consumers | Safe failure | Forbidden alternate path |
|---|---|---|---|---|
| Development authority | locked primary context writer plus validated authority modes | every task gate and reviewer | last valid committed authority | conversation memory, self-authorizing tool, stale receipt |
| Manifest/dossier | reviewed immutable files; validator is pure | deployment, binding, Add goal | rejected before authority creation | secret values, mutable tags, second registry |
| Physical identity/binding | migration-020 functions and constraints after signed observer proof | lifecycle, settlement, capital, reporting | unbound or ATTESTING | PROVISIONED binding, manual row insert, shared ownership |
| Observer evidence | exactly one ACTIVE observer lease/generation | settlement, lifecycle attestation, capital, drawdown | UNSETTLED/BLOCKED | query-end completeness, duplicate writer |
| Settlement/journal | append-only observer/accounting authority | capital and lifecycle gates | UNSETTLED/BLOCKED | renewable timeout window, rewritten evidence |
| Capital/holds | correction-aware policy writer and atomic admission function | runtime adapter | effective REDUCING plus manager request | model-v1 reservations, registry equity, pending double count |
| Desired lifecycle | manager CAS only | runner effective native state, CLI, relay | REDUCING/ATTESTING/HALTED | runner/relay/Docker promotion |
| Order submission/exits | serialized adapter through native RiskEngine | venue and reconciliation | deny increase; exact exit only | bypass native risk, aggregate-net Hedge decision |
| Durable goals | manager goal revision writer | Add/Upgrade/Treasury/Remove/emergency | finite WAITING_FOR_OPERATOR | timer-created duplicate goal/order/incident |
| Product proof | separate Futures and Spot gates/namespaces | finality and cutover | affected product disabled | generic canary or cross-product extrapolation |
| Cutover/treasury | user performs transfer; observers classify both sides | target activation and source close | domains stay open/nontrading | NT-V3 transfer, close-before-settle |
| Core upgrade | final stable pinned artifact behind unchanged adapter | flat product canaries | retain reviewed patched core | migration+upgrade combination, real-money RC |

## 3. Stable invariant and decision registry

| ID | Rule | Enforcement and falsification |
|---|---|---|
| INV-AUTH-001 | Only the committed spec-plan-audit-lock-context-receipt chain authorizes work. | Task 0 validator; stale/hash/cold-start tests. |
| INV-SCOPE-001 | A receipt owns exact paths/actions; discovery cannot silently broaden it. | Scope resolver; foreign diff and future-test rejection. |
| INV-STORAGE-001 | Current and projected free space stay at least 10 GB; cleanup is user-only. | One-shot storage receipts; replay/drift/manual Phase B tests. |
| INV-GIT-001 | Every task has traceable branch, commits, push, draft PR, evidence, and merge order. | Context/ledger gates; no force/default push or hidden stack. |
| INV-IDENT-001 | One strategy deployment owns one physical account, epoch, and LiveNode. | Unique constraints, signed identity, Add/cutover tests. |
| INV-BIND-001 | ACTIVE binding exists only after signed identity/mode/flat/orderless proof. | Migration 020 and bootstrap transaction tests. |
| INV-OBS-001 | Exactly one ACTIVE observer owns each evidence domain. | Assignment constraints, lease/generation fencing. |
| INV-SETTLE-001 | SETTLED requires typed coverage and durable journal/reconciliation; no completeness claim. | Evidence/settlement property tests. |
| INV-CAP-001 | Capital uses correction lineage, hard bounds, and product-specific signed cohorts. | Migration 021 and policy tests. |
| INV-ENTRY-001 | Every increase consumes current authority and one atomic hold including pending exposure. | Adapter/admission concurrency tests. |
| INV-LIFE-001 | Manager is sole desired-state writer; promotion is explicit fenced CAS. | ACL/writer scans and lifecycle tests. |
| INV-RISK-001 | Native risk is never bypassed; REDUCING accepts only exact non-flipping exits. | Compiled-wheel exact-leg parity matrix. |
| INV-RECOVERY-001 | Durable retries are finite; identical evidence cannot duplicate side effects. | State exploration and WAITING_FOR_OPERATOR tests. |
| INV-DRAWDOWN-001 | Drawdown uses signed settled cohorts and never self-resets on price/time/restart. | Drawdown/correction/restart tests. |
| INV-PRODUCT-001 | Futures and Spot proof, finality, and evidence are non-interchangeable. | Domain-bound receipts and cross-scope rejection. |
| INV-RELEASE-001 | Wheels/images/evidence are content-addressed and exact reviewed materials are imported. | Release provenance and extension-hash tests. |
| INV-TREASURY-001 | Only the user transfers; exact windows and bilateral observers classify funds. | Approval/consumption and transfer identity tests. |
| INV-HISTORY-001 | Evidence, revisions, dossiers, goals, and patch history are append-only. | Constraint, downgrade, offboarding, and rollback tests. |

| ID | Decision |
|---|---|
| ADR-GOV-001 | Use a fail-closed reciprocal authority lock and canonical context, not agent memory. |
| ADR-STORAGE-001 | Never auto-delete or overwrite artifacts; stop below 10 GB and request manual intervention. |
| ADR-ARCH-001 | Use one account, one LiveNode, one runner, and one observer per strategy unit. |
| ADR-ACCOUNT-001 | Reuse the existing pool/epoch/snapshot/event/journal spine; do not replace it. |
| ADR-SETTLE-001 | Model-v2 settlement is the derived three-state SETTLED/UNSETTLED/BLOCKED projection. |
| ADR-LIFE-001 | Manager owns desired lifecycle; runner owns only fail-closed effective native risk. |
| ADR-CORE-001 | Isolate NautilusTrader behind one public adapter; backport exact exit first and upgrade last. |
| ADR-PRODUCT-001 | Futures and Spot have separate canary, finality, evidence, and rollback authority. |

## 4. Dependency DAG and interface order

| Task | Direct predecessors | Produced interface(s) | Direct consumers |
|---|---|---|---|
| PLAN-T00 | none | IFACE-GOV-001, whole-system-state-model-v1, authority-lock-v1 | PLAN-T01, PLAN-T02, PLAN-T03, PLAN-T04, PLAN-T05, PLAN-T06, PLAN-T12 |
| PLAN-T01 | PLAN-T00 | IFACE-MANIFEST-001 | PLAN-T02, PLAN-T03, PLAN-T04, PLAN-T12 |
| PLAN-T02 | PLAN-T00, PLAN-T01 | IFACE-SCHEMA-001 | PLAN-T03, PLAN-T05, PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T12 |
| PLAN-T03 | PLAN-T00, PLAN-T01, PLAN-T02 | IFACE-UNIT-001 | PLAN-T04, PLAN-T05, PLAN-T11, PLAN-T12 |
| PLAN-T04 | PLAN-T00, PLAN-T01, PLAN-T03 | IFACE-LIFECYCLE-FOUNDATION-001, IFACE-RUNTIME-001 | PLAN-T06, PLAN-T08, PLAN-T09, PLAN-T12 |
| PLAN-T05 | PLAN-T00, PLAN-T02, PLAN-T03 | IFACE-EVIDENCE-001 | PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T10, PLAN-T12 |
| PLAN-T06 | PLAN-T00, PLAN-T02, PLAN-T04, PLAN-T05 | IFACE-CAPITAL-001 | PLAN-T07, PLAN-T08, PLAN-T10, PLAN-T12 |
| PLAN-T07 | PLAN-T02, PLAN-T05, PLAN-T06 | IFACE-DISPATCH-001 | PLAN-T08, PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T08 | PLAN-T02, PLAN-T04, PLAN-T05, PLAN-T06, PLAN-T07 | IFACE-LIFECYCLE-001 | PLAN-T09, PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T09 | PLAN-T04, PLAN-T08 | IFACE-RECOVERY-001 | PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T10 | PLAN-T05, PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T09 | IFACE-DRAWDOWN-001 | PLAN-T11, PLAN-T12 |
| PLAN-T11 | PLAN-T03, PLAN-T07, PLAN-T08, PLAN-T09, PLAN-T10 | IFACE-ADD-001 | PLAN-T12, PLAN-T15 |
| PLAN-T12 | PLAN-T00, PLAN-T01, PLAN-T02, PLAN-T03, PLAN-T04, PLAN-T05, PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T09, PLAN-T10, PLAN-T11 | IFACE-RELEASE-001 | PLAN-T13, PLAN-T15 |
| PLAN-T13 | PLAN-T12 | IFACE-CANARY-FUTURES-001, IFACE-CANARY-SPOT-001 | PLAN-T14, PLAN-T15, PLAN-T16, PLAN-T17 |
| PLAN-T14 | PLAN-T13 | IFACE-FINALITY-FUTURES-001, IFACE-FINALITY-SPOT-001 | PLAN-T15, PLAN-T16 |
| PLAN-T15 | PLAN-T11, PLAN-T12, PLAN-T13, PLAN-T14 | IFACE-WORKFLOW-001 | PLAN-T16, PLAN-T18 |
| PLAN-T16 | PLAN-T13, PLAN-T14, PLAN-T15 | IFACE-CUTOVER-001 | PLAN-T18 |
| PLAN-T17 | PLAN-T13 | IFACE-PROVISION-001 | none |
| PLAN-T18 | PLAN-T15, PLAN-T16 | IFACE-CORE-UPGRADE-001 | none |

The graph has no cycle, self-dependency, future producer, or critical dependency on
`PLAN-T17`. `PLAN-T12` is deliberately cumulative. `PLAN-T13` contains two
separately completable sub-gates rather than one generic canary. `PLAN-T16` reaches its
point of no return only at the first accepted user transfer; recovery after that point is
forward-only bilateral settlement/correction.

`PLAN-T04` establishes the manager-only desired-lifecycle writer foundation before
capital work. Migration 020 creates the append-only drawdown provider relation but it
begins empty; Tasks 6 and 8 consume that seam deny-only, and Task 10 later supplies the
sole signed writer and integration proof. Therefore lifecycle ownership, capital, and
drawdown form an ordered chain rather than a hidden provider cycle.

## 5. Feature ownership and terminal purpose

| Task | Accountable features | Terminal or downstream purpose |
|---|---|---|
| PLAN-T00 | FEAT-GOV-AUTHORITY-001, FEAT-GOV-STATE-EXPLORER-001, FEAT-GOV-STORAGE-001 | PLAN-T01, PLAN-T02, PLAN-T03, PLAN-T04, PLAN-T05, PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T09, PLAN-T10, PLAN-T11, PLAN-T12, PLAN-T13, PLAN-T14, PLAN-T15, PLAN-T16, PLAN-T17, PLAN-T18 |
| PLAN-T01 | FEAT-MANIFEST-001, FEAT-ONBOARDING-DOSSIER-001 | PLAN-T02, PLAN-T03, PLAN-T11 |
| PLAN-T02 | FEAT-BINDING-SCHEMA-001 | PLAN-T03, PLAN-T05, PLAN-T06, PLAN-T08, PLAN-T11, PLAN-T15 |
| PLAN-T03 | FEAT-STRATEGY-UNIT-001 | PLAN-T04, PLAN-T05, PLAN-T11 |
| PLAN-T04 | FEAT-EXACT-EXIT-001, FEAT-LIFECYCLE-FOUNDATION-001, FEAT-RUNTIME-FENCE-001 | PLAN-T06, PLAN-T08, PLAN-T09, PLAN-T12, PLAN-T18 |
| PLAN-T05 | FEAT-EVIDENCE-GENERATION-001, FEAT-SETTLEMENT-001 | PLAN-T06, PLAN-T07, PLAN-T08, PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T06 | FEAT-ADMISSION-HOLD-001, FEAT-CAPITAL-001, FEAT-RUNNING-AUTHORITY-001 | PLAN-T07, PLAN-T08, PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T07 | FEAT-MODEL-DISPATCH-001 | PLAN-T08, PLAN-T10, PLAN-T11, PLAN-T12 |
| PLAN-T08 | FEAT-LIFECYCLE-001, FEAT-CONTINUOUS-AUTHORITY-001 | PLAN-T09, PLAN-T10, PLAN-T11, PLAN-T12, PLAN-T15 |
| PLAN-T09 | FEAT-EMERGENCY-GOAL-001 | PLAN-T10, PLAN-T11, PLAN-T12, PLAN-T15 |
| PLAN-T10 | FEAT-DRAWDOWN-001, FEAT-SPOT-AUTHORITY-001 | PLAN-T11, PLAN-T12, PLAN-T16 |
| PLAN-T11 | FEAT-ADD-GOAL-001 | PLAN-T12, PLAN-T13, PLAN-T15, PLAN-T16 |
| PLAN-T12 | FEAT-OFFLINE-RELEASE-001 | PLAN-T13, PLAN-T15, PLAN-T16, PLAN-T18 |
| PLAN-T13 | FEAT-FUTURES-CANARY-001, FEAT-SPOT-CANARY-001 | PLAN-T14, PLAN-T15, PLAN-T16, PLAN-T17 |
| PLAN-T14 | FEAT-FUTURES-FINALITY-001, FEAT-SPOT-FINALITY-001 | PLAN-T15, PLAN-T16 |
| PLAN-T15 | FEAT-UPGRADE-GOAL-001, FEAT-TREASURY-GOAL-001, FEAT-REMOVE-GOAL-001 | PLAN-T16, PLAN-T18 |
| PLAN-T16 | FEAT-SHARED-CUTOVER-001 | PLAN-T18 |
| PLAN-T17 | FEAT-OPTIONAL-PROVISION-001 | terminal reviewed capability/evidence |
| PLAN-T18 | FEAT-CORE-UPGRADE-001 | terminal reviewed capability/evidence |

Every listed feature has one owner. Shared files have sequential, not concurrent,
ownership through merged predecessor tasks. A task that discovers another required path
must stop with `PLAN_AMENDMENT_REQUIRED`; a directory entry is an explicit bounded
ownership root, not permission to touch unrelated siblings.

## 6. Feasibility evidence registry

The entries below identify the immutable source basis available after reconciliation.
Active IDs bind deployed `main`; retired IDs remain visible only to preserve provenance
and may not authorize work. Task 0
must materialize them as strict evidence records with source type, blob/commit, range or
symbol, SHA-256, capture/freshness rule, environment, product/evidence domain, reviewer,
and predicate. External entitlements and approvals are deliberately not asserted.

| Evidence family | Immutable basis | What it proves / limit |
|---|---|---|
| SOURCE-NTV3-3AF26A9 | NT-V3 commit `3af26a9536547dbe7df61ae0c9224a2eb4007546`, tree `eb0387ac84b78b47710312c60dbd5a2a4be037ce` | Active deployed source baseline for PLAN-T00. |
| SOURCE-NTV3-B2C79E4 (RETIRED) | NT-V3 commit `b2c79e457745ed876de48bdaf146c36ae6a3bb19`, tree `2172a6cea7ba5f130a495b4e46280eac93f0c5a9` | Preserved forensic source baseline only; replaced by SOURCE-NTV3-3AF26A9. |
| SPEC-ARCHITECTURE | SHA-256 `d8624738ce2f3b5e23240d476b4f32ab0ebcfd945bb0a37bcd5c93f23f1d9757` | Approved product architecture/invariants with pre-binding bootstrap separated from binding lifecycle, an initially empty fail-closed drawdown provider seam, and a durable complete RUNNING/admission tuple. |
| SPEC-GOVERNANCE | SHA-256 `92e40ebbd3238dc18840310864bc347434f2e21d6898c39e468ea180e716577c` | Approved development and strategy lifecycle procedure. |
| SPEC-CONTEXT-AUTHORITY | SHA-256 `55fbd3d9c32dc59c228f55db6e93ae4120533c428f6eafdf2ae8cd806074928d` | Approved reciprocal authority/context design, including non-interchangeable phase-bound task receipts. |
| SOURCE-CORE-RISK-B9A46E8 | `nautilus_core/nautilus_trader/risk/engine.pyx`, SHA-256 `b9a46e8cc0ad2c357d2d04d3f0052c8b2976b93c2b8a1e694059720b29df0e69` | Current v1.224 aggregate-net REDUCING defect and native-risk seam. |
| SOURCE-SDK-CLIENT-E1BAC4F | `nui/sdk/client.py`, SHA-256 `e1bac4f628b47766c3979aed38ddd94637adb1b6cbac1a442dc9bbd6dd49427f` | Current submit/recovery/pause and pending-work surfaces. |
| SOURCE-VENUE-BINANCE-9770F66 | `nui/sdk/venue_binance.py`, SHA-256 `9770f66a97100a2c5497312e85aa331ef856fc73ba6761884f32265522d3f5d1` | Existing signed Futures/Spot reader capability; not publication completeness. |
| SOURCE-NTV3-DEPLOY-3AF26A9 | `ntv3/strategy/deploy.py`, SHA-256 `912c68e232dbec432e462361b206e7051fcd8238bf4e820b5d876714f2ffb575` | Active CLI generation/restart seam; no durable Upgrade/Remove. |
| SOURCE-NTV3-DEPLOY-B2C79E4 (RETIRED) | same path/hash at the preserved source baseline | Replaced by SOURCE-NTV3-DEPLOY-3AF26A9. |
| SOURCE-RELEASE-3AF26A9 | `scripts/test-accounting-release.sh`, SHA-256 `69868f4d1b3a15f7553a15637b1d39f8e93fff36a8ba172844ec7a8e9653225d` | Active release lane and automatic-cleanup sites requiring Task 0 remediation. |
| SOURCE-RELEASE-B2C79E4 (RETIRED) | `scripts/test-accounting-release.sh`, SHA-256 `d7f4c2447fc6a62fb9d7c167b40d91acebf61d2e055b8233bf21bd91e6feabc0` | Preserved forensic hash only; replaced by SOURCE-RELEASE-3AF26A9. |
| SOURCE-STRATEGIES-1F40E1B | Strategies commit `1f40e1b779cff9789bec382081040adf329f483e` | Frozen strategy behavior and entry-path baseline. |
| SOURCE-UPSTREAM-056F31E | Official NautilusTrader commit `056f31ebd43d84df9a3afde2e58ef2167759d061` | Exact single-leg REDUCING, logical Hedge close intent; still defaults/reset ACTIVE and warns on incomplete reconciliation. |
| SOURCE-MIGRATIONS-011-018 | Canonical migrations 011–018 at `3af26a9`; migration 011 SHA-256 `d9f8e8a573b7e65bf72c205e6c6e3d6682e010aa912b3e01f8135ff8a8a086f6`, 012 `a22d4d7f9876ac42ceedf60dcbbd64abf046a116d196981defc7bb659d8a9b7e`, 013 `ab2eea807019f58932b201e825c86bf12d007993a96ee2e7d0b2373485d3ef2a`, 014 `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312`, 015 `f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685`, 016 `2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330`, 017 `2300d5217a9042dbfe457478d2fa05fad86f3d2ad7c8554e1fe4165e21e85145`, 018 `536fe83f71cc5e8b7e96b0435e6688e9f873a63e30dfccc8f0a5d329e6641c2e` | Active reusable accounting spine and immutable model-v1 compatibility boundary. Canonical head is 018. |
| SOURCE-MIGRATIONS-011-019 (RETIRED) | Preserved `b2c79e4` migrations including unmerged `019_accounting_source_settlement` | Forensic only. Revision identifier 019 is reserved and must not be imported, executed, reused, or treated as a current dependency. Replaced by SOURCE-MIGRATIONS-011-018. |
| SOURCE-MIGRATION-016 | `alembic/versions/016_fixed_capital_reservations.py`, SHA-256 `2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330` | Model-v1 reservation/claim/lease coupling that model-v2 must not reuse. |
| SOURCE-MIGRATIONS-014-016 | migration 014 SHA-256 `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312`; migration 015 `f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685`; migration 016 `2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330` | Complete virtual-owner writer family requiring explicit model-version dispatch. |
| SOURCE-ACCOUNTING-3AF26A9 | coordinator `main.py` SHA-256 `578b60ff5a7f511d70d21982c600dbb62398491c4108956615c8a1112f5c507d`; `repository.py` `bdb9a9c16e1d329adf70e11655e703f30825dd61111ad8c2b1d029c356f70da8`; `ledger.py` `4d7ac5d5a43d1328de55ef9d250817d3b35c30151902cce21a298acda17416c0` | Active reconciliation, allocation, journal, and Spot-authority seams and limitations; current `main` has no source-settlement writer. |
| SOURCE-ACCOUNTING-CURRENT (RETIRED) | preserved coordinator `58b254ab0ade1835b1885d7c9062811f0d7d82fe4d56f467b382674dd9301fde`; repository `ef7326bc7832bd1912da45e755b0844ecfa31d94b6fe4c8414ffcd1edf554c90`; ledger `4d7ac5d5a43d1328de55ef9d250817d3b35c30151902cce21a298acda17416c0` | Ambiguous historical ID; replaced by SOURCE-ACCOUNTING-3AF26A9. |
| SOURCE-MANAGER-3AF26A9 | `routers/strategies_2.py` SHA-256 `047803e061000e6cc78dac1486bb43d716aa42e1de635f72d0ea19f9371dfc73`; `manager.py` `610d401f2b4f700fa3b3dc314e5fd43021fe14c8abf55b924eec3298ede3376f` | Active duplicate lifecycle/restart authority requiring consolidation. |
| SOURCE-MANAGER-CURRENT (RETIRED) | same path/hash evidence under an unversioned ID | Replaced by SOURCE-MANAGER-3AF26A9. |
| SOURCE-MANAGER-REPORTS-3AF26A9 | `routers/strategies.py` SHA-256 `afb53f393f6ee153a2d5e014553b58a6593a6f82917e6653a4b819c6f728de80` | Active registry-derived equity/reporting inputs that cannot remain drawdown authority. |
| SOURCE-MANAGER-REPORTS-CURRENT (RETIRED) | same path/hash evidence under an unversioned ID | Replaced by SOURCE-MANAGER-REPORTS-3AF26A9. |
| SOURCE-RELAY-3AF26A9 | `kill_switch_daemon.py` SHA-256 `c103c6c4d5915af9890459a4f3d9a345724fea6429b5164dda3a756d6f81c36f`; `auto_remediation.py` `6c16d497fb0c454dd52c2790ac241f2782123b0d250f4c05d1ab1778dd7fc9dd` | Active direct relay/Docker lifecycle paths to remove in favor of manager requests. |
| SOURCE-RELAY-CURRENT (RETIRED) | same path/hash evidence under an unversioned ID | Replaced by SOURCE-RELAY-3AF26A9. |

### 6.1 Task feasibility record requirements

Each listed `FEAS-*` ID is a distinct immutable record even where a row shares a source
family. Task 0's schema rejects an ID absent from this table, an unhashable source, an
expired external observation, a product/account-tier mismatch, or a predicate that is
not executable. `At start` means recapture after predecessor merge; `at action` means
recapture immediately before consuming the one-shot approval.

| Task | Required feasibility records | Source/capability boundary | Freshness |
|---|---|---|---|
| PLAN-T00 | FEAS-T00-LOCAL-GIT; FEAS-T00-PYTHON-STDLIB | SOURCE-NTV3-3AF26A9 plus exact local Git/Python capability probe | at GENESIS start |
| PLAN-T01 | FEAS-T01-STRATEGY-INVENTORY; FEAS-T01-VALIDATE-SOURCE | SOURCE-STRATEGIES-1F40E1B and SOURCE-NTV3-DEPLOY-3AF26A9 | at start |
| PLAN-T02 | FEAS-T02-MIGRATION-SPINE; FEAS-T02-POSTGRES-CONSTRAINTS | SOURCE-MIGRATIONS-011-018 and pinned PostgreSQL-16 behavior | at start and disposable-DB RED |
| PLAN-T03 | FEAS-T03-COMPOSE-TEMPLATE; FEAS-T03-DEPLOY-SOURCE | SOURCE-NTV3-DEPLOY-3AF26A9 and exact template blob | at start |
| PLAN-T04 | FEAS-T04-CORE-V1224; FEAS-T04-ENTRY-PATHS; FEAS-T04-LIFECYCLE-WRITERS; FEAS-T04-UPSTREAM-056F31E | complete pre-edit entry/writer inventories, patchable manager/core seams, pinned sources, and available compiled-wheel toolchain; routing/ACL/wheel equality are exit evidence | at start |
| PLAN-T05 | FEAS-T05-ACCOUNTING-SPINE; FEAS-T05-BINANCE-READERS | SOURCE-MIGRATIONS-011-018 and SOURCE-VENUE-BINANCE-9770F66; no completeness claim | at start |
| PLAN-T06 | FEAS-T06-ACCOUNTING-COHORT; FEAS-T06-ENTRY-INTENT | accepted IFACE-EVIDENCE-001 plus exact Strategies intent source | at start |
| PLAN-T07 | FEAS-T07-LEGACY-WRITER-SOURCE; FEAS-T07-MODEL-V2-SCHEMA | SOURCE-MIGRATIONS-014-016 plus accepted IFACE-SCHEMA-001 | at start and call-graph scan |
| PLAN-T08 | FEAS-T08-MANAGER-SOURCE; FEAS-T08-NATIVE-RISK-FENCE | SOURCE-MANAGER-3AF26A9 plus accepted compiled IFACE-RUNTIME-001 | at start |
| PLAN-T09 | FEAS-T09-CURRENT-RECOVERY-PATHS; FEAS-T09-RUNTIME-ADAPTER | SOURCE-MANAGER-3AF26A9, SOURCE-RELAY-3AF26A9, accepted IFACE-RUNTIME-001 | at start |
| PLAN-T10 | FEAS-T10-SIGNED-SPINE; FEAS-T10-SPOT-SOURCE-LIMITS | SOURCE-ACCOUNTING-3AF26A9 plus accepted signed evidence/capital cohorts | at start; Spot lineage cannot be inferred |
| PLAN-T11 | FEAS-T11-BINANCE-ENTITLEMENT-REQUIRED; FEAS-T11-PURPOSE-SEPARATION | accepted purpose-separated unit/schema; entitlement remains an external execution constraint | at start and Add action |
| PLAN-T12 | FEAS-T12-GOVERNANCE-CONTROLS; FEAS-T12-RELEASE-LANE-SOURCE | accepted IFACE-GOV-001 plus SOURCE-RELEASE-3AF26A9 after Task-0 remediation | every release phase |
| PLAN-T13 | FEAS-T13-OFFLINE-RELEASE; FEAS-T13-SELECTED-LANE-CAPABILITY | accepted offline release plus the selected lane's entitled account/keys and immutable approval record | at each selected product action; both lanes required for completion |
| PLAN-T14 | FEAS-T14-FUTURES-CANARY-EVIDENCE; FEAS-T14-SPOT-CANARY-EVIDENCE | accepted product canary roots with exact non-overlapping scope | at analysis start; approvals at policy action |
| PLAN-T15 | FEAS-T15-CLI-SOURCE; FEAS-T15-GOAL-SCHEMA; FEAS-T15-USER-TREASURY-BOUNDARY | accepted CLI/schema interfaces and user-only treasury actor contract | at start and each treasury action |
| PLAN-T16 | FEAS-T16-LIVE-ENTITLEMENT; FEAS-T16-MAINTENANCE-APPROVAL; FEAS-T16-TREASURY-APPROVAL | exact live account tier; PREP consumes maintenance authority, TRANSFER consumes accepted PREP evidence plus separate treasury authority | at each phase/action |
| PLAN-T17 | FEAS-T17-ACCOUNT-TIER-ENTITLEMENT; FEAS-T17-DOCUMENTED-API | provider-primary documented API and entitled account tier | at action; expiry per provider evidence profile |
| PLAN-T18 | FEAS-T18-FINAL-STABLE-RELEASE; FEAS-T18-FUTURES-CANARY-APPROVAL; FEAS-T18-OFFLINE-TOOLCHAIN; FEAS-T18-SPOT-CANARY-APPROVAL | OFFLINE starts from stable source/rollback/toolchain capability; each product action starts from the accepted OFFLINE packet plus its own approval | at each phase/action |

### 6.2 External gate registry

| Gate ID | Exact authority | Non-authority |
|---|---|---|
| GATE-DEMO-FUTURES-001 | one Futures demo account/artifact/run/attempt | Spot, fleet, live, retry |
| GATE-DEMO-SPOT-001 | one Spot demo account/artifact/run/attempt | Futures, fleet, live, retry |
| GATE-FINALITY-FUTURES-001 | one exact Futures policy scope/version application | Spot or generic policy |
| GATE-FINALITY-SPOT-001 | one exact Spot policy scope/version application | Futures or generic policy |
| GATE-TREASURY-001 | one asset/amount/direction/source/target/window/attempt | another transfer or retry |
| GATE-CUTOVER-001 | one maintenance packet, account set, artifacts, and run | treasury transfer or changed packet |
| GATE-PROVISIONING-001 | one non-treasury provider operation/account/product | transfer/withdrawal or another account |
| GATE-CORE-UPGRADE-FUTURES-001 | one exact stable-core packet and one flat Futures canary attempt | Spot, release candidate, changed packet, retry |
| GATE-CORE-UPGRADE-SPOT-001 | one exact stable-core packet and one flat Spot canary attempt | Futures, release candidate, changed packet, retry |

### 6.3 Producer-interface acceptance rule

An `IFACE-*` value is accepted only when its producer task reaches the exact exit state,
all required evidence hashes and adversarial tests are accepted, its PR is merged, and
the consumer's task receipt binds that producer commit and evidence version. A symbol,
file, migration, container, or successful command alone is not an interface. The
producer task block is the canonical schema for its output; the DAG table is the
canonical direct consumer order. Incompatible output discovery is
`PLAN_AMENDMENT_REQUIRED`, never an implicit adapter or fallback.

`PROVEN_WITH_CONSTRAINTS` means every listed predicate in the paired task contract must
evaluate true at task start. `BLOCKED_EXTERNAL_CAPABILITY` is intentional for Tasks 16,
17, and 18; the validator must not issue a normal implementation/action receipt until
the named external evidence and approval records exist. Task 13 uses constrained
lane-scoped receipts: a lane cannot act without its entitlement and approval, while the
other lane may remain pending. Task 14's analysis receipt is constrained by both accepted
canaries; its policy-application receipts still require separate product approvals.

## 7. Whole-system state validity

The derived finite model must cover authority, binding/bootstrap, lifecycle, evidence/
settlement, capital/holds, order/exit, durable goals, product canaries/finality, treasury/
cutover, storage, and core upgrade. For every durable transition it must enumerate stale,
missing, duplicate, reordered and contradictory evidence; crash before/after write;
restart; concurrent invalidation versus submission; partial fill; timeout/rate limit;
ambiguous ACK; observer loss/duplication; and Futures/Spot branches.

Required properties are: one writer, no unproved promotion, no duplicate side effect,
entry fail-closure, exact-exit availability, monotonic terminal latch, bounded retry,
replay equivalence, product isolation, and a reachable safe state after every
interruption. Any unexplored frontier, guard hit, missing transition/coverage cell, or
non-deterministic repeated digest is `STATE_SPACE_INCOMPLETE`, not a warning.

## 8. Reciprocal per-task audit entries

### AUDIT-T00 ↔ PLAN-T00

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T00",
  "plan_task_id": "PLAN-T00",
  "plan_source_anchor": "#task-0-freeze-baselines-and-establish-development-governance",
  "plan_contract_sha256": "55bc35d3f5ee43b78c8de0ef69d4467e57c34b1ec14542d5ebe0fa34dc662950",
  "audit_source_anchor": "#audit-t00--plan-t00",
  "product_scope": [],
  "evidence_domain_ids": [
    "EVIDENCE-AUTHORITY-OFFLINE-V1"
  ],
  "required_predecessors": [],
  "accepted_producer_contracts": [],
  "governing_invariants": [
    "INV-AUTH-001",
    "INV-GIT-001",
    "INV-RECOVERY-001",
    "INV-SCOPE-001",
    "INV-STORAGE-001"
  ],
  "owned_features": [
    "FEAT-GOV-AUTHORITY-001",
    "FEAT-GOV-STATE-EXPLORER-001",
    "FEAT-GOV-STORAGE-001"
  ],
  "outputs": [
    "IFACE-GOV-001",
    "authority-lock-v1",
    "whole-system-state-model-v1"
  ],
  "downstream_consumers": [
    "PLAN-T01",
    "PLAN-T02",
    "PLAN-T03",
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T09",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12",
    "PLAN-T13",
    "PLAN-T14",
    "PLAN-T15",
    "PLAN-T16",
    "PLAN-T17",
    "PLAN-T18"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T00-LOCAL-GIT",
    "FEAS-T00-PYTHON-STDLIB"
  ],
  "feasibility_predicates": [
    "clean_base == committed_plan_audit_pair_commit",
    "disk_current_and_projected_free_gib >= 10"
  ],
  "domain_identity_contracts": [
    "development_task = task_id + authority_hash + base_tree + assignment_digest + attempt_nonce"
  ],
  "safe_failure_state": "GENESIS or governance amendment stops with the last valid committed authority controlling and candidate bytes non-authoritative.",
  "rollback_boundary": "Before first coherent governance commit, discard only staged candidate bytes after preserving evidence; after it, use GOVERNANCE_TOOL_AMENDMENT or CONTEXT_RECOVERY only.",
  "permitted_successors": [
    "PLAN-T01",
    "PLAN-T02",
    "PLAN-T03",
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T12"
  ]
}
```

### AUDIT-T01 ↔ PLAN-T01

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T01",
  "plan_task_id": "PLAN-T01",
  "plan_source_anchor": "#task-1-lock-the-declarative-manifest-contract",
  "plan_contract_sha256": "42b45ea6195b630d8769bb086c20dc0707444c6bddfe8d5b07a9869406f59afb",
  "audit_source_anchor": "#audit-t01--plan-t01",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-MANIFEST-V1",
    "EVIDENCE-SPOT-MANIFEST-V1"
  ],
  "required_predecessors": [
    "PLAN-T00"
  ],
  "accepted_producer_contracts": [
    "IFACE-GOV-001"
  ],
  "governing_invariants": [
    "INV-AUTH-001",
    "INV-HISTORY-001",
    "INV-IDENT-001",
    "INV-PRODUCT-001"
  ],
  "owned_features": [
    "FEAT-MANIFEST-001",
    "FEAT-ONBOARDING-DOSSIER-001"
  ],
  "outputs": [
    "IFACE-MANIFEST-001"
  ],
  "downstream_consumers": [
    "PLAN-T02",
    "PLAN-T03",
    "PLAN-T11"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T01-STRATEGY-INVENTORY",
    "FEAS-T01-VALIDATE-SOURCE"
  ],
  "feasibility_predicates": [
    "all_retained_strategies_have_named_dossier_owner == true",
    "governance_gate == valid"
  ],
  "domain_identity_contracts": [
    "dossier = path + content_sha256",
    "manifest = strategy_id + environment + manifest_sha256"
  ],
  "safe_failure_state": "Invalid or incomplete manifest/dossier remains rejected and creates no deployment authority.",
  "rollback_boundary": "Schema and validation change can be reverted before any accepted manifest; accepted manifest revisions remain historical.",
  "permitted_successors": [
    "PLAN-T02",
    "PLAN-T03",
    "PLAN-T04",
    "PLAN-T12"
  ]
}
```

### AUDIT-T02 ↔ PLAN-T02

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T02",
  "plan_task_id": "PLAN-T02",
  "plan_source_anchor": "#task-2-add-versioned-binding-deployment-and-lifecycle-schema",
  "plan_contract_sha256": "1efecfe4886f04c3de78fe18ea56de5f0003e9d2ab08352f07e10cd9f15e8852",
  "audit_source_anchor": "#audit-t02--plan-t02",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-SCHEMA-V1",
    "EVIDENCE-SPOT-SCHEMA-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T01"
  ],
  "accepted_producer_contracts": [
    "IFACE-GOV-001",
    "IFACE-MANIFEST-001"
  ],
  "governing_invariants": [
    "INV-BIND-001",
    "INV-HISTORY-001",
    "INV-IDENT-001",
    "INV-LIFE-001",
    "INV-SETTLE-001"
  ],
  "owned_features": [
    "FEAT-BINDING-SCHEMA-001"
  ],
  "outputs": [
    "IFACE-SCHEMA-001"
  ],
  "downstream_consumers": [
    "PLAN-T03",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T08",
    "PLAN-T11",
    "PLAN-T15"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T02-MIGRATION-SPINE",
    "FEAS-T02-POSTGRES-CONSTRAINTS"
  ],
  "feasibility_predicates": [
    "immutable_migration_hashes_match == true",
    "migration_head == 018"
  ],
  "domain_identity_contracts": [
    "binding = binding_id",
    "credential = binding_id + revision",
    "goal = goal_id + revision",
    "lifecycle = binding_id + generation"
  ],
  "safe_failure_state": "Migration transaction rolls back with no partial objects; downgrade refuses whenever any 020-owned row exists.",
  "rollback_boundary": "Downgrade is allowed only when every row introduced by 020 is absent, including bootstrap evidence.",
  "permitted_successors": [
    "PLAN-T03",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T12"
  ]
}
```

### AUDIT-T03 ↔ PLAN-T03

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T03",
  "plan_task_id": "PLAN-T03",
  "plan_source_anchor": "#task-3-generate-one-runner-plus-observer-strategy-unit",
  "plan_contract_sha256": "392a42cd1da7ab33a94ee3ed94b558c80b8c1ab15745e262f29071f9f039dde1",
  "audit_source_anchor": "#audit-t03--plan-t03",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-UNIT-V1",
    "EVIDENCE-SPOT-UNIT-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T01",
    "PLAN-T02"
  ],
  "accepted_producer_contracts": [
    "IFACE-GOV-001",
    "IFACE-MANIFEST-001",
    "IFACE-SCHEMA-001"
  ],
  "governing_invariants": [
    "INV-IDENT-001",
    "INV-OBS-001",
    "INV-PRODUCT-001",
    "INV-RELEASE-001"
  ],
  "owned_features": [
    "FEAT-STRATEGY-UNIT-001"
  ],
  "outputs": [
    "IFACE-UNIT-001"
  ],
  "downstream_consumers": [
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T11"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T03-COMPOSE-TEMPLATE",
    "FEAS-T03-DEPLOY-SOURCE"
  ],
  "feasibility_predicates": [
    "binding_state == absent",
    "manifest_validation == accepted"
  ],
  "domain_identity_contracts": [
    "unit = manifest_sha256 + runner_digest + strategy_artifact_digest + observer_config_hash"
  ],
  "safe_failure_state": "Generation fails without overwriting an existing overlay or starting any service.",
  "rollback_boundary": "Delete only a newly generated unaccepted overlay by explicit user action; retained manifests/dossiers are unchanged.",
  "permitted_successors": [
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T11",
    "PLAN-T12"
  ]
}
```

### AUDIT-T04 ↔ PLAN-T04

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T04",
  "plan_task_id": "PLAN-T04",
  "plan_source_anchor": "#task-4-establish-the-lifecycle-writer-foundation-runtime-fence-and-temporary-exact-leg-reducing-backport",
  "plan_contract_sha256": "71ef59edb939a1d537d94cb67d4f3946b0d55f992192ef4c45c2c52c7d483568",
  "audit_source_anchor": "#audit-t04--plan-t04",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-CORE-PINNED-V1",
    "EVIDENCE-FUTURES-RUNTIME-V1",
    "EVIDENCE-SPOT-RUNTIME-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T01",
    "PLAN-T03"
  ],
  "accepted_producer_contracts": [
    "IFACE-GOV-001",
    "IFACE-MANIFEST-001",
    "IFACE-SCHEMA-001",
    "IFACE-UNIT-001"
  ],
  "governing_invariants": [
    "INV-ENTRY-001",
    "INV-LIFE-001",
    "INV-PRODUCT-001",
    "INV-RELEASE-001",
    "INV-RISK-001"
  ],
  "owned_features": [
    "FEAT-EXACT-EXIT-001",
    "FEAT-LIFECYCLE-FOUNDATION-001",
    "FEAT-RUNTIME-FENCE-001"
  ],
  "outputs": [
    "IFACE-LIFECYCLE-FOUNDATION-001",
    "IFACE-RUNTIME-001"
  ],
  "downstream_consumers": [
    "PLAN-T06",
    "PLAN-T08",
    "PLAN-T09",
    "PLAN-T12",
    "PLAN-T18"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T04-CORE-V1224",
    "FEAS-T04-ENTRY-PATHS",
    "FEAS-T04-LIFECYCLE-WRITERS",
    "FEAS-T04-UPSTREAM-056F31E"
  ],
  "feasibility_predicates": [
    "active_entry_and_lifecycle_writer_inventory_complete == true",
    "compiled_wheel_toolchain_available == true",
    "manager_boundary_patchable_without_new_service == true",
    "pinned_core_tree_matches_reviewed_hash == true"
  ],
  "domain_identity_contracts": [
    "exact_exit = account_id + instrument_id + position_id + side + leaves_quantity",
    "order = deployment_id + client_order_id"
  ],
  "safe_failure_state": "Effective native state remains REDUCING; increases and ambiguous exits are denied; no partial adapter rollout.",
  "rollback_boundary": "Use the unchanged prior image only while flat/nontrading; never roll back to aggregate-net REDUCING for an active Hedge account.",
  "permitted_successors": [
    "PLAN-T06",
    "PLAN-T08",
    "PLAN-T09",
    "PLAN-T12"
  ]
}
```

### AUDIT-T05 ↔ PLAN-T05

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T05",
  "plan_task_id": "PLAN-T05",
  "plan_source_anchor": "#task-5-implement-fenced-evidence-generations-and-durable-model-v2-settlement",
  "plan_contract_sha256": "48e447ef81fae944204d689752c69c8af494f7fd59da815bf5c3acab34776f29",
  "audit_source_anchor": "#audit-t05--plan-t05",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-ACCOUNTING-V1",
    "EVIDENCE-SPOT-ACCOUNTING-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T02",
    "PLAN-T03"
  ],
  "accepted_producer_contracts": [
    "IFACE-GOV-001",
    "IFACE-SCHEMA-001",
    "IFACE-UNIT-001"
  ],
  "governing_invariants": [
    "INV-HISTORY-001",
    "INV-OBS-001",
    "INV-PRODUCT-001",
    "INV-SETTLE-001"
  ],
  "owned_features": [
    "FEAT-EVIDENCE-GENERATION-001",
    "FEAT-SETTLEMENT-001"
  ],
  "outputs": [
    "IFACE-EVIDENCE-001"
  ],
  "downstream_consumers": [
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T05-ACCOUNTING-SPINE",
    "FEAS-T05-BINANCE-READERS"
  ],
  "feasibility_predicates": [
    "coverage_schema_matches_product == true",
    "observer_assignment_count == 1",
    "query_end_is_not_completeness == true"
  ],
  "domain_identity_contracts": [
    "evidence = binding_id + generation_id + endpoint_set_hash",
    "settlement = binding_id + epoch_id + episode_id + revision"
  ],
  "safe_failure_state": "Generation is rejected or projects UNSETTLED/BLOCKED; lifecycle and capital cannot promote.",
  "rollback_boundary": "Append a superseding evidence/settlement revision; never rewrite raw evidence or prior dispositions.",
  "permitted_successors": [
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T12"
  ]
}
```

### AUDIT-T06 ↔ PLAN-T06

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T06",
  "plan_task_id": "PLAN-T06",
  "plan_source_anchor": "#task-6-add-correction-aware-capital-authority-and-model-v2-admission-holds",
  "plan_contract_sha256": "7b7eb40058be3e36a02a6105b30f8269df09cc24059332453176654e99b24db6",
  "audit_source_anchor": "#audit-t06--plan-t06",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-CAPITAL-V1",
    "EVIDENCE-SPOT-CAPITAL-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T02",
    "PLAN-T04",
    "PLAN-T05"
  ],
  "accepted_producer_contracts": [
    "IFACE-EVIDENCE-001",
    "IFACE-GOV-001",
    "IFACE-LIFECYCLE-FOUNDATION-001",
    "IFACE-RUNTIME-001",
    "IFACE-SCHEMA-001"
  ],
  "governing_invariants": [
    "INV-CAP-001",
    "INV-ENTRY-001",
    "INV-LIFE-001",
    "INV-PRODUCT-001"
  ],
  "owned_features": [
    "FEAT-ADMISSION-HOLD-001",
    "FEAT-CAPITAL-001",
    "FEAT-RUNNING-AUTHORITY-001"
  ],
  "outputs": [
    "IFACE-CAPITAL-001"
  ],
  "downstream_consumers": [
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T06-ACCOUNTING-COHORT",
    "FEAS-T06-ENTRY-INTENT"
  ],
  "feasibility_predicates": [
    "manager_writer_foundation_accepted == true",
    "pending_domain_inventory_complete == true",
    "positive_compounding_enabled == false"
  ],
  "domain_identity_contracts": [
    "capital = binding_id + policy_revision + source_event_id + correction_lineage",
    "hold = binding_id + deployment_id + command_identity",
    "running_authority = binding_id + authority_revision"
  ],
  "safe_failure_state": "Runner locally fail-closes effective native risk to REDUCING and requests a manager-owned durable transition; capital remains conservative.",
  "rollback_boundary": "Disable new model-v2 admissions and append a corrective policy/disposition; never delete holds or corrections.",
  "permitted_successors": [
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T12"
  ]
}
```

### AUDIT-T07 ↔ PLAN-T07

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T07",
  "plan_task_id": "PLAN-T07",
  "plan_source_anchor": "#task-7-retire-legacy-virtual-writes-before-model-v2-activation",
  "plan_contract_sha256": "01638bd67d6077b3beb9eed5545b1234535b8ac612d2b99ff8973393e4678571",
  "audit_source_anchor": "#audit-t07--plan-t07",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-DISPATCH-V1",
    "EVIDENCE-SPOT-DISPATCH-V1"
  ],
  "required_predecessors": [
    "PLAN-T02",
    "PLAN-T05",
    "PLAN-T06"
  ],
  "accepted_producer_contracts": [
    "IFACE-CAPITAL-001",
    "IFACE-EVIDENCE-001",
    "IFACE-SCHEMA-001"
  ],
  "governing_invariants": [
    "INV-CAP-001",
    "INV-HISTORY-001",
    "INV-IDENT-001"
  ],
  "owned_features": [
    "FEAT-MODEL-DISPATCH-001"
  ],
  "outputs": [
    "IFACE-DISPATCH-001"
  ],
  "downstream_consumers": [
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T07-LEGACY-WRITER-SOURCE",
    "FEAS-T07-MODEL-V2-SCHEMA"
  ],
  "feasibility_predicates": [
    "legacy_writer_call_graph_complete == true",
    "replacement_interfaces_exist == true"
  ],
  "domain_identity_contracts": [
    "dispatch = account_model_version + writer_interface_id + binding_id"
  ],
  "safe_failure_state": "Model-v2 activation and canary are blocked; model-v1 remains unchanged.",
  "rollback_boundary": "Disable model-v2 activation; preserve both dispatch evidence and all model-v1 history.",
  "permitted_successors": [
    "PLAN-T08",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ]
}
```

### AUDIT-T08 ↔ PLAN-T08

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T08",
  "plan_task_id": "PLAN-T08",
  "plan_source_anchor": "#task-8-integrate-manager-lifecycle-authority-and-enforce-continuous-admission-authority",
  "plan_contract_sha256": "43865117578204df1a9c148dfed29c873263797103cf7d64d06e9524da1b7b96",
  "audit_source_anchor": "#audit-t08--plan-t08",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-LIFECYCLE-V1",
    "EVIDENCE-SPOT-LIFECYCLE-V1"
  ],
  "required_predecessors": [
    "PLAN-T02",
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T07"
  ],
  "accepted_producer_contracts": [
    "IFACE-CAPITAL-001",
    "IFACE-DISPATCH-001",
    "IFACE-EVIDENCE-001",
    "IFACE-LIFECYCLE-FOUNDATION-001",
    "IFACE-RUNTIME-001",
    "IFACE-SCHEMA-001"
  ],
  "governing_invariants": [
    "INV-ENTRY-001",
    "INV-LIFE-001",
    "INV-RECOVERY-001",
    "INV-RISK-001"
  ],
  "owned_features": [
    "FEAT-CONTINUOUS-AUTHORITY-001",
    "FEAT-LIFECYCLE-001"
  ],
  "outputs": [
    "IFACE-LIFECYCLE-001"
  ],
  "downstream_consumers": [
    "PLAN-T09",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12",
    "PLAN-T15"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T08-MANAGER-SOURCE",
    "FEAS-T08-NATIVE-RISK-FENCE"
  ],
  "feasibility_predicates": [
    "exact_leg_backport_installed == true",
    "manager_writer_acl_exclusive == true",
    "typed_execution_coverage_complete == true"
  ],
  "domain_identity_contracts": [
    "attestation = binding_id + attestation_generation + evidence_hash",
    "lifecycle = binding_id + generation"
  ],
  "safe_failure_state": "Effective native risk is REDUCING and one manager transition request is durable; no component promotes lifecycle.",
  "rollback_boundary": "Manager appends a safer desired revision; terminal latches and consumed attestations are never reversed.",
  "permitted_successors": [
    "PLAN-T09",
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ]
}
```

### AUDIT-T09 ↔ PLAN-T09

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T09",
  "plan_task_id": "PLAN-T09",
  "plan_source_anchor": "#task-9-consolidate-emergency-reduction-into-a-durable-reconcile-to-goal-path",
  "plan_contract_sha256": "f53b62cc143d66cb51f2d6f59f69533f09d63547646b86dbad647e0ef9ffbcc3",
  "audit_source_anchor": "#audit-t09--plan-t09",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-RECOVERY-V1",
    "EVIDENCE-SPOT-RECOVERY-V1"
  ],
  "required_predecessors": [
    "PLAN-T04",
    "PLAN-T08"
  ],
  "accepted_producer_contracts": [
    "IFACE-LIFECYCLE-001",
    "IFACE-RUNTIME-001"
  ],
  "governing_invariants": [
    "INV-LIFE-001",
    "INV-RECOVERY-001",
    "INV-RISK-001"
  ],
  "owned_features": [
    "FEAT-EMERGENCY-GOAL-001"
  ],
  "outputs": [
    "IFACE-RECOVERY-001"
  ],
  "downstream_consumers": [
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12",
    "PLAN-T15"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T09-CURRENT-RECOVERY-PATHS",
    "FEAS-T09-RUNTIME-ADAPTER"
  ],
  "feasibility_predicates": [
    "exact_exit_available == true",
    "manager_is_only_desired_lifecycle_writer == true"
  ],
  "domain_identity_contracts": [
    "command = goal_id + step + target_position_id",
    "recovery = goal_id + operation_identity"
  ],
  "safe_failure_state": "Goal enters WAITING_FOR_OPERATOR after finite attempts; REDUCING and protection remain; polling becomes quiescent.",
  "rollback_boundary": "No unsafe rollback exists while nonflat; forward recovery resumes the same goal only with new evidence or reviewed recovery revision.",
  "permitted_successors": [
    "PLAN-T10",
    "PLAN-T11",
    "PLAN-T12"
  ]
}
```

### AUDIT-T10 ↔ PLAN-T10

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T10",
  "plan_task_id": "PLAN-T10",
  "plan_source_anchor": "#task-10-replace-unsigned-drawdown-authority-with-the-settled-signed-account-cohort",
  "plan_contract_sha256": "cf34b56f8c45df34b4618877fdf7479238714f4d73b1be399bc8c799cf5b8034",
  "audit_source_anchor": "#audit-t10--plan-t10",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-DRAWDOWN-V1",
    "EVIDENCE-SPOT-INVENTORY-V1"
  ],
  "required_predecessors": [
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T09"
  ],
  "accepted_producer_contracts": [
    "IFACE-CAPITAL-001",
    "IFACE-DISPATCH-001",
    "IFACE-EVIDENCE-001",
    "IFACE-LIFECYCLE-001",
    "IFACE-RECOVERY-001"
  ],
  "governing_invariants": [
    "INV-CAP-001",
    "INV-DRAWDOWN-001",
    "INV-LIFE-001",
    "INV-PRODUCT-001"
  ],
  "owned_features": [
    "FEAT-DRAWDOWN-001",
    "FEAT-SPOT-AUTHORITY-001"
  ],
  "outputs": [
    "IFACE-DRAWDOWN-001"
  ],
  "downstream_consumers": [
    "PLAN-T11",
    "PLAN-T12",
    "PLAN-T16"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T10-SIGNED-SPINE",
    "FEAS-T10-SPOT-SOURCE-LIMITS"
  ],
  "feasibility_predicates": [
    "cross_product_evidence_reuse == false",
    "registry_equity_not_authoritative == true",
    "spot_opening_lineage_complete == true"
  ],
  "domain_identity_contracts": [
    "drawdown = binding_id + epoch_id + cohort_revision",
    "spot_authority = binding_id + epoch_id + inventory_revision + valuation_policy_version"
  ],
  "safe_failure_state": "Drawdown is UNAVAILABLE or latched; effective risk remains REDUCING and S11 activation is blocked.",
  "rollback_boundary": "Append corrected cohort/authority evidence; never erase a drawdown latch or invent missing Spot cost basis.",
  "permitted_successors": [
    "PLAN-T11",
    "PLAN-T12"
  ]
}
```

### AUDIT-T11 ↔ PLAN-T11

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T11",
  "plan_task_id": "PLAN-T11",
  "plan_source_anchor": "#task-11-implement-the-durable-isolated-account-add-goal",
  "plan_contract_sha256": "bbc738443d09208783430abbb8cdc89a7cad77407e680f30a2609f9219126aee",
  "audit_source_anchor": "#audit-t11--plan-t11",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-ADD-V1",
    "EVIDENCE-SPOT-ADD-V1"
  ],
  "required_predecessors": [
    "PLAN-T03",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T09",
    "PLAN-T10"
  ],
  "accepted_producer_contracts": [
    "IFACE-DISPATCH-001",
    "IFACE-DRAWDOWN-001",
    "IFACE-LIFECYCLE-001",
    "IFACE-RECOVERY-001",
    "IFACE-UNIT-001"
  ],
  "governing_invariants": [
    "INV-BIND-001",
    "INV-IDENT-001",
    "INV-LIFE-001",
    "INV-OBS-001",
    "INV-TREASURY-001"
  ],
  "owned_features": [
    "FEAT-ADD-GOAL-001"
  ],
  "outputs": [
    "IFACE-ADD-001"
  ],
  "downstream_consumers": [
    "PLAN-T12",
    "PLAN-T13",
    "PLAN-T15",
    "PLAN-T16"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T11-BINANCE-ENTITLEMENT-REQUIRED",
    "FEAS-T11-PURPOSE-SEPARATION"
  ],
  "feasibility_predicates": [
    "execution_credential_authority_absent_at_binding_insert == true",
    "observer_credential_verified == true",
    "runner_effective_state == REDUCING"
  ],
  "domain_identity_contracts": [
    "add = goal_id + operation_identity",
    "bootstrap_attestation = goal_id + evidence_hash",
    "credential = binding_id + revision"
  ],
  "safe_failure_state": "Goal remains durably nontrading in ATTESTING, REDUCING, HALTED, WAITING_FOR_TREASURY, or WAITING_FOR_OPERATOR as appropriate.",
  "rollback_boundary": "Before funding, tombstone only through durable goal after evidence preservation; after funding use Remove/Treasury workflow.",
  "permitted_successors": [
    "PLAN-T12",
    "PLAN-T15"
  ]
}
```

### AUDIT-T12 ↔ PLAN-T12

**Validity finding:** source-feasible under the exact predecessor and receipt predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T12",
  "plan_task_id": "PLAN-T12",
  "plan_source_anchor": "#task-12-build-the-complete-offline-release-gate-and-manual-packets",
  "plan_contract_sha256": "7e9ceeaaec9ec566593e341a0c5a616b11af272f5bf6f689a236e4fa87dd71fa",
  "audit_source_anchor": "#audit-t12--plan-t12",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-RELEASE-V1",
    "EVIDENCE-SPOT-RELEASE-V1"
  ],
  "required_predecessors": [
    "PLAN-T00",
    "PLAN-T01",
    "PLAN-T02",
    "PLAN-T03",
    "PLAN-T04",
    "PLAN-T05",
    "PLAN-T06",
    "PLAN-T07",
    "PLAN-T08",
    "PLAN-T09",
    "PLAN-T10",
    "PLAN-T11"
  ],
  "accepted_producer_contracts": [
    "IFACE-ADD-001",
    "IFACE-CAPITAL-001",
    "IFACE-DISPATCH-001",
    "IFACE-DRAWDOWN-001",
    "IFACE-EVIDENCE-001",
    "IFACE-GOV-001",
    "IFACE-LIFECYCLE-001",
    "IFACE-MANIFEST-001",
    "IFACE-RECOVERY-001",
    "IFACE-RUNTIME-001",
    "IFACE-SCHEMA-001",
    "IFACE-UNIT-001"
  ],
  "governing_invariants": [
    "INV-AUTH-001",
    "INV-PRODUCT-001",
    "INV-RECOVERY-001",
    "INV-RELEASE-001",
    "INV-STORAGE-001"
  ],
  "owned_features": [
    "FEAT-OFFLINE-RELEASE-001"
  ],
  "outputs": [
    "IFACE-RELEASE-001"
  ],
  "downstream_consumers": [
    "PLAN-T13",
    "PLAN-T15",
    "PLAN-T16",
    "PLAN-T18"
  ],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [
    "FEAS-T12-GOVERNANCE-CONTROLS",
    "FEAS-T12-RELEASE-LANE-SOURCE"
  ],
  "feasibility_predicates": [
    "all_predecessor_prs_merged == true",
    "all_storage_receipts_valid == true",
    "state_exploration_frontier_size == 0"
  ],
  "domain_identity_contracts": [
    "artifact = materials_hash + content_sha256",
    "release = run_id + authority_lock_hash + source_tree + scope_manifest_hash"
  ],
  "safe_failure_state": "Phase A stops with immutable evidence and WAITING_FOR_MANUAL_CLEANUP; Phase B is read-only and never reruns Phase A.",
  "rollback_boundary": "No product rollback is needed for an offline rejection; preserve evidence and fix through the owning predecessor task or authority amendment.",
  "permitted_successors": [
    "PLAN-T13",
    "PLAN-T15"
  ]
}
```

### AUDIT-T13 ↔ PLAN-T13

**Validity finding:** each product lane is feasible only after the offline gate and that selected lane's entitlement and one-shot approval; the other lane may remain pending, but no successor can start until both are accepted. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T13",
  "plan_task_id": "PLAN-T13",
  "plan_source_anchor": "#task-13-run-two-separately-authorized-flat-demo-canaries",
  "plan_contract_sha256": "31be51a4a1fc094b92aa94948e39faf066124ae7f42739e25bb3687cb81de957",
  "audit_source_anchor": "#audit-t13--plan-t13",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-CANARY-V1",
    "EVIDENCE-SPOT-CANARY-V1"
  ],
  "required_predecessors": [
    "PLAN-T12"
  ],
  "accepted_producer_contracts": [
    "IFACE-RELEASE-001"
  ],
  "governing_invariants": [
    "INV-IDENT-001",
    "INV-PRODUCT-001",
    "INV-RISK-001",
    "INV-SETTLE-001",
    "INV-TREASURY-001"
  ],
  "owned_features": [
    "FEAT-FUTURES-CANARY-001",
    "FEAT-SPOT-CANARY-001"
  ],
  "outputs": [
    "IFACE-CANARY-FUTURES-001",
    "IFACE-CANARY-SPOT-001"
  ],
  "downstream_consumers": [
    "PLAN-T14",
    "PLAN-T15",
    "PLAN-T16",
    "PLAN-T17"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T13-OFFLINE-RELEASE",
    "FEAS-T13-SELECTED-LANE-CAPABILITY"
  ],
  "feasibility_predicates": [
    "offline_release_gate == accepted",
    "selected_lane_entitlement == verified",
    "selected_lane_gate == approved_unconsumed"
  ],
  "domain_identity_contracts": [
    "canary = gate_id + approval_id + attempt_nonce + product + account_fingerprint + artifact_digest"
  ],
  "safe_failure_state": "Only the affected canary stays REDUCING/HALTED or WAITING_FOR_OPERATOR; its approval is consumed and retry requires fresh approval.",
  "rollback_boundary": "Stop at flat/orderless attested HALTED, preserve evidence and labelled residuals, and use the product-specific rollback artifact.",
  "permitted_successors": [
    "PLAN-T14",
    "PLAN-T15",
    "PLAN-T16",
    "PLAN-T17"
  ]
}
```

### AUDIT-T14 ↔ PLAN-T14

**Validity finding:** feasible only after both exact product canary interfaces are accepted; analysis may proceed then, while each policy application remains separately approval-gated. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T14",
  "plan_task_id": "PLAN-T14",
  "plan_source_anchor": "#task-14-review-and-separately-approve-product-scoped-positive-finality-policies",
  "plan_contract_sha256": "2b46d047db999c684ffcd594f32921aee57872984355fd51590b41f9be848f12",
  "audit_source_anchor": "#audit-t14--plan-t14",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-FINALITY-V1",
    "EVIDENCE-SPOT-FINALITY-V1"
  ],
  "required_predecessors": [
    "PLAN-T13"
  ],
  "accepted_producer_contracts": [
    "IFACE-CANARY-FUTURES-001",
    "IFACE-CANARY-SPOT-001"
  ],
  "governing_invariants": [
    "INV-CAP-001",
    "INV-PRODUCT-001",
    "INV-SETTLE-001"
  ],
  "owned_features": [
    "FEAT-FUTURES-FINALITY-001",
    "FEAT-SPOT-FINALITY-001"
  ],
  "outputs": [
    "IFACE-FINALITY-FUTURES-001",
    "IFACE-FINALITY-SPOT-001"
  ],
  "downstream_consumers": [
    "PLAN-T15",
    "PLAN-T16"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T14-FUTURES-CANARY-EVIDENCE",
    "FEAS-T14-SPOT-CANARY-EVIDENCE"
  ],
  "feasibility_predicates": [
    "both_canary_interfaces_accepted == true",
    "policy_scope_exactly_matches_evidence == true"
  ],
  "domain_identity_contracts": [
    "policy = product + policy_version + endpoint_set + account_tier + observer_version + coverage_version + evidence_interval"
  ],
  "safe_failure_state": "Affected product stays disabled; no policy revision or activation CAS occurs.",
  "rollback_boundary": "Disable the affected policy and require re-evaluation of still-pending positives under the current stricter approved policy.",
  "permitted_successors": [
    "PLAN-T15",
    "PLAN-T16"
  ]
}
```

### AUDIT-T15 ↔ PLAN-T15

**Validity finding:** feasible only while every recorded constraint remains true. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T15",
  "plan_task_id": "PLAN-T15",
  "plan_source_anchor": "#task-15-implement-durable-upgrade-treasury-window-and-remove-workflows",
  "plan_contract_sha256": "04e207a9dd6aff7141985f94ec3aba11e8c9867351c11980ed589c760d6d1d07",
  "audit_source_anchor": "#audit-t15--plan-t15",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-WORKFLOW-V1",
    "EVIDENCE-SPOT-WORKFLOW-V1"
  ],
  "required_predecessors": [
    "PLAN-T11",
    "PLAN-T12",
    "PLAN-T13",
    "PLAN-T14"
  ],
  "accepted_producer_contracts": [
    "IFACE-ADD-001",
    "IFACE-CANARY-FUTURES-001",
    "IFACE-CANARY-SPOT-001",
    "IFACE-FINALITY-FUTURES-001",
    "IFACE-FINALITY-SPOT-001",
    "IFACE-RELEASE-001"
  ],
  "governing_invariants": [
    "INV-HISTORY-001",
    "INV-LIFE-001",
    "INV-RECOVERY-001",
    "INV-TREASURY-001"
  ],
  "owned_features": [
    "FEAT-REMOVE-GOAL-001",
    "FEAT-TREASURY-GOAL-001",
    "FEAT-UPGRADE-GOAL-001"
  ],
  "outputs": [
    "IFACE-WORKFLOW-001"
  ],
  "downstream_consumers": [
    "PLAN-T16",
    "PLAN-T18"
  ],
  "feasibility": "PROVEN_WITH_CONSTRAINTS",
  "feasibility_evidence": [
    "FEAS-T15-CLI-SOURCE",
    "FEAS-T15-GOAL-SCHEMA",
    "FEAS-T15-USER-TREASURY-BOUNDARY"
  ],
  "feasibility_predicates": [
    "durable_goal_schema_available == true",
    "exact_exit_and_protection_path_verified == true",
    "treasury_actor == user"
  ],
  "domain_identity_contracts": [
    "step = goal_id + step_name + expected_binding_and_lifecycle_revisions",
    "workflow = goal_id + operation_identity"
  ],
  "safe_failure_state": "Workflow remains in its last safe durable status, usually REDUCING, HALTED, WAITING_FOR_TREASURY, or WAITING_FOR_OPERATOR, with one incident.",
  "rollback_boundary": "Before point of no return restore only by explicit goal revision; after credential revocation/transfer/epoch close use forward-only recovery.",
  "permitted_successors": [
    "PLAN-T16",
    "PLAN-T18"
  ]
}
```

### AUDIT-T16 ↔ PLAN-T16

**Validity finding:** correctly split into separately receipted PREP and TRANSFER phases; each remains blocked until its own external capability, predecessor evidence, and approval predicates exist. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T16",
  "plan_task_id": "PLAN-T16",
  "plan_source_anchor": "#task-16-perform-the-globally-quiescent-shared-account-cutover",
  "plan_contract_sha256": "003208e3170b37432981096b4674e3914b8f84a6e4146dfbc048e7d1c3e9cf88",
  "audit_source_anchor": "#audit-t16--plan-t16",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-CUTOVER-V1",
    "EVIDENCE-SHARED-SOURCE-CUTOVER-V1",
    "EVIDENCE-SPOT-CUTOVER-V1"
  ],
  "required_predecessors": [
    "PLAN-T13",
    "PLAN-T14",
    "PLAN-T15"
  ],
  "accepted_producer_contracts": [
    "IFACE-CANARY-FUTURES-001",
    "IFACE-CANARY-SPOT-001",
    "IFACE-FINALITY-FUTURES-001",
    "IFACE-FINALITY-SPOT-001",
    "IFACE-RELEASE-001",
    "IFACE-WORKFLOW-001"
  ],
  "governing_invariants": [
    "INV-HISTORY-001",
    "INV-IDENT-001",
    "INV-PRODUCT-001",
    "INV-SETTLE-001",
    "INV-TREASURY-001"
  ],
  "owned_features": [
    "FEAT-SHARED-CUTOVER-001"
  ],
  "outputs": [
    "IFACE-CUTOVER-001"
  ],
  "downstream_consumers": [
    "PLAN-T18"
  ],
  "feasibility": "BLOCKED_EXTERNAL_CAPABILITY",
  "feasibility_evidence": [
    "FEAS-T16-LIVE-ENTITLEMENT",
    "FEAS-T16-MAINTENANCE-APPROVAL",
    "FEAS-T16-TREASURY-APPROVAL"
  ],
  "feasibility_predicates": [
    "execution_phase == 'PREP' -> GATE_CUTOVER_001 == approved_unconsumed",
    "execution_phase == 'PREP' -> both_product_canaries_accepted == true",
    "execution_phase == 'PREP' -> offline_compatibility_evidence_accepted == true",
    "execution_phase == 'TRANSFER' -> GATE_TREASURY_001 == approved_unconsumed",
    "execution_phase == 'TRANSFER' -> preparation_evidence_accepted == true",
    "execution_phase in ('PREP','TRANSFER')"
  ],
  "domain_identity_contracts": [
    "cutover = cutover_operation_id",
    "transfer = cutover_operation_id + source_account + target_account + asset + amount + direction"
  ],
  "safe_failure_state": "No further target activates; source/target domains stay open and observable; recovery follows the durable transfer/cutover operation.",
  "rollback_boundary": "Before the first user transfer, restore only through explicit maintenance decision; the first accepted transfer is the point of no return and requires forward-only bilateral settlement or reviewed treasury correction.",
  "permitted_successors": [
    "PLAN-T18"
  ]
}
```

### AUDIT-T17 ↔ PLAN-T17

**Validity finding:** correctly blocked before action until external capability and approval evidence exists. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T17",
  "plan_task_id": "PLAN-T17",
  "plan_source_anchor": "#task-17-optional-non-treasury-provisioning-assistance",
  "plan_contract_sha256": "02d8f270bae88b3156d83b9a9f443633fa19604adff7100820241cbf984c32a3",
  "audit_source_anchor": "#audit-t17--plan-t17",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-FUTURES-PROVISION-V1",
    "EVIDENCE-SPOT-PROVISION-V1"
  ],
  "required_predecessors": [
    "PLAN-T13"
  ],
  "accepted_producer_contracts": [
    "IFACE-CANARY-FUTURES-001",
    "IFACE-CANARY-SPOT-001"
  ],
  "governing_invariants": [
    "INV-IDENT-001",
    "INV-PRODUCT-001",
    "INV-TREASURY-001"
  ],
  "owned_features": [
    "FEAT-OPTIONAL-PROVISION-001"
  ],
  "outputs": [
    "IFACE-PROVISION-001"
  ],
  "downstream_consumers": [],
  "feasibility": "BLOCKED_EXTERNAL_CAPABILITY",
  "feasibility_evidence": [
    "FEAS-T17-ACCOUNT-TIER-ENTITLEMENT",
    "FEAS-T17-DOCUMENTED-API"
  ],
  "feasibility_predicates": [
    "GATE_PROVISIONING_001 == approved_unconsumed",
    "documented_api == verified",
    "manual_workflow_stable == true"
  ],
  "domain_identity_contracts": [
    "provision = operation_identity + provider_account_locator + requested_product"
  ],
  "safe_failure_state": "Task is NOT_APPLICABLE or WAITING_FOR_OPERATOR; manual runbook remains authoritative and architecture is unblocked.",
  "rollback_boundary": "Revoke only newly created nonfunded credentials/accounts through reviewed provider procedure; preserve audit records.",
  "permitted_successors": []
}
```

### AUDIT-T18 ↔ PLAN-T18

**Validity finding:** correctly separated into an offline source/parity/build phase and two product-scoped action phases; each phase is blocked only on its own pre-existing capability/evidence/approval predicates. The safe failure and rollback boundaries are architectural requirements, not operator suggestions.

```json
{
  "audit_entry_id": "AUDIT-T18",
  "plan_task_id": "PLAN-T18",
  "plan_source_anchor": "#task-18-upgrade-to-official-nautilustrader-last-and-remove-the-temporary-patch",
  "plan_contract_sha256": "3f0207a3ddbb72b782858689b606178e390574ad344a962596862b3bf59d4e92",
  "audit_source_anchor": "#audit-t18--plan-t18",
  "product_scope": [
    "FUTURES",
    "SPOT"
  ],
  "evidence_domain_ids": [
    "EVIDENCE-CORE-UPGRADE-V1",
    "EVIDENCE-FUTURES-CORE-CANARY-V1",
    "EVIDENCE-SPOT-CORE-CANARY-V1"
  ],
  "required_predecessors": [
    "PLAN-T15",
    "PLAN-T16"
  ],
  "accepted_producer_contracts": [
    "IFACE-CUTOVER-001",
    "IFACE-WORKFLOW-001"
  ],
  "governing_invariants": [
    "INV-ENTRY-001",
    "INV-HISTORY-001",
    "INV-RELEASE-001",
    "INV-RISK-001"
  ],
  "owned_features": [
    "FEAT-CORE-UPGRADE-001"
  ],
  "outputs": [
    "IFACE-CORE-UPGRADE-001"
  ],
  "downstream_consumers": [],
  "feasibility": "BLOCKED_EXTERNAL_CAPABILITY",
  "feasibility_evidence": [
    "FEAS-T18-FINAL-STABLE-RELEASE",
    "FEAS-T18-FUTURES-CANARY-APPROVAL",
    "FEAS-T18-OFFLINE-TOOLCHAIN",
    "FEAS-T18-SPOT-CANARY-APPROVAL"
  ],
  "feasibility_predicates": [
    "execution_phase == 'CANARY_FUTURES' -> GATE_CORE_UPGRADE_FUTURES_001 == approved_unconsumed",
    "execution_phase == 'CANARY_FUTURES' -> offline_upgrade_packet_accepted == true",
    "execution_phase == 'CANARY_SPOT' -> GATE_CORE_UPGRADE_SPOT_001 == approved_unconsumed",
    "execution_phase == 'CANARY_SPOT' -> offline_upgrade_packet_accepted == true",
    "execution_phase == 'OFFLINE' -> official_release_channel == stable",
    "execution_phase == 'OFFLINE' -> rollback_inputs_accepted == true",
    "execution_phase in ('OFFLINE','CANARY_FUTURES','CANARY_SPOT')"
  ],
  "domain_identity_contracts": [
    "canary = approval_id + attempt_nonce + product",
    "upgrade = upstream_commit + wheel_sha256 + image_digest + adapter_contract_version"
  ],
  "safe_failure_state": "Stay on the reviewed pinned core/adapter and rollback image; do not remove the temporary patch.",
  "rollback_boundary": "Rollback each flat product canary through the unchanged adapter contract; after any incompatible persistent-state change use reviewed forward repair.",
  "permitted_successors": []
}
```

## 9. Adversarial whole-plan conclusions

1. **No circular repair authority:** evidence/capital/drawdown can only fail-close and
   request one manager-owned transition. Durable goal identity, finite retries, and
   WAITING_FOR_OPERATOR eliminate timer-driven repair loops.
2. **No bootstrap chicken-and-egg:** the observer proves the unbound account first; the
   atomic ACTIVE binding contains observer authority but no execution credential
   authority. The runner verifies the trade credential only while hard-REDUCING with
   callbacks and submission disabled.
3. **No incomplete-reconciliation promotion:** typed endpoint/page/gap coverage, local
   queues, execution tasks, emulator/exec-algo work, regular/algo venue orders, positions,
   and liabilities form the attestation. A boolean or zero count alone cannot pass.
4. **No Hedge exit ambiguity:** current-core activation is impossible before the
   compiled exact-leg backport and adapter parity tests. The later official upgrade
   removes the patch only after the same contract passes from upstream behavior.
5. **No false accounting completeness:** positive economics remain pending until a
   separately approved product-scoped horizon; losses/corrections remain conservative.
6. **No product extrapolation:** Futures and Spot each require canary, finality decision,
   evidence namespace, approval, review, and rollback. S11 cannot migrate on Futures
   evidence.
7. **No offboarding data loss:** Remove preserves protection until exact flatness,
   revokes credentials in order, uses a user-only sweep, settles before epoch close, and
   never deletes history or storage.
8. **No optional critical path:** provisioning assistance has no consumer and cannot
   authorize Add, canary, cutover, or core upgrade.
9. **No storage exhaustion loop:** every storage mutation has a fresh one-shot receipt;
   below 10 GB or unknown peak stops for manual intervention, and Phase B never reruns
   the producing phase.
10. **No hidden context:** a cold reviewer must reconstruct the next action from committed
    pointer → context → lock → plan/audit pair → specs/evidence → Git → receipt only.
11. **No partial authority bootstrap:** GENESIS validates and commits the complete tool,
    schema, test, lock, state-model, context, and governance set atomically; remediation
    begins only under the resulting normal receipt.
12. **No lifecycle/drawdown provider cycle:** Task 4 establishes the sole desired-state
    writer, migration 020 supplies an empty fail-closed drawdown relation, Tasks 6/8
    deny without it, and Task 10 supplies the sole signed provider.
13. **No future-owned test:** every planned new test is created by its current task or a
    merged predecessor; Task 12 owns cutover compatibility evidence before the live
    window, while Task 16 only consumes it.
14. **No self-starting cutover:** Task 16 PREP can start before global quiescence under
    maintenance authority; TRANSFER requires the accepted PREP checkpoint plus a fresh
    treasury approval and cannot reuse the PREP receipt.
15. **No asserted implementation as feasibility:** Task 4 starts from inventories,
    patchable boundaries, pinned source, and toolchain capability; routing, exclusive
    ACL, bypass absence, and compiled-wheel equality are exit evidence.
16. **No aggregate activation token:** every RUNNING revision and admission hold binds
    composite FKs for the exact lifecycle, deployment, credentials, execution,
    settlement, capital, drawdown, and treasury tuple; a boolean/hash cannot substitute.
17. **No self-authorizing core upgrade:** T18-OFFLINE creates the exact parity/build
    packet; separate Futures and Spot receipts/approvals alone may consume it, and any
    artifact change invalidates both.

## 10. Audit acceptance boundary

This document validates the architecture and sequence; it does not claim Task 0 tooling,
product code, canary, cutover, or release evidence already exists. Task 0 must generate
the strict schemas, authority lock, fixed-point model, context, and validators and prove
that every JSON block and hash above is accepted. A content change to any paired block
invalidates its hash and requires the applicable amendment mode and independent review.

Merge of the architecture-authority reconciliation is necessary but insufficient to
start that work. PLAN-T00 and GENESIS remain stopped until a separate explicit
post-merge authorization revalidates the exact merged GitHub `main` and creates a fresh
task branch/worktree as specified by the PLAN-T00 handoff.
