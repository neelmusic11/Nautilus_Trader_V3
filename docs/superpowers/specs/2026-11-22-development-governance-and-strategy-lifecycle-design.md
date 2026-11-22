# NT-V3 Development Governance and Strategy Lifecycle Design

**Status:** user-approved design for master-plan integration

**Date:** 2026-11-22
**Applies to:** the per-strategy Binance sub-account migration and every task executed
from its master implementation plan

## 1. Purpose and authority

This design adds an execution-governance contract around the approved NT-V3
architecture. It defines:

- a repeatable strategy onboarding and offboarding methodology;
- a repository-controlled context memory that survives session compaction;
- token-efficient, evidence-oriented agent orchestration;
- manual-intervention-only storage management;
- reuse-first Python/Rust development rules; and
- branch, push, and pull-request history requirements.

It adds no runtime orchestrator, workflow service, event bus, trading authority, or
automatic cleanup mechanism. The manager and existing durable goals remain the product
lifecycle authority. This design governs how humans and development agents implement,
test, review, and preserve that architecture.

## 2. Strategy onboarding methodology

Onboarding extends the existing manifest, validation, Add goal, observer, lifecycle,
and release gates. It is not a second deployment path.

### 2.1 Intake and classification

Before product edits, create an onboarding record that binds:

- strategy ID and accountable owner;
- Futures or Spot account variant;
- declared instruments and data cadence;
- strategy state and restart/save-load requirements;
- every entry, modify, child-order, retry, and exit path;
- venue-native and strategy-managed protection behavior;
- dependencies, public APIs, and exact repository baselines;
- expected account modes, keys, permissions, capital, and risk limits; and
- acceptance, rollback, and offboarding responsibilities.

Futures onboarding requires the approved SINGLE_ASSET/USDT/HEDGE/ISOLATED contract.
Spot onboarding requires complete inventory, opening-cost-basis, and transfer-valuation
authority. A strategy that cannot satisfy its product-specific contract is rejected
before account binding or artifact build.

### 2.2 Reuse and compatibility assessment

The onboarding record inventories existing NT-V3, Strategies, NautilusTrader, Python,
and Rust capabilities before approving new code. It identifies:

- modules that can be reused unchanged;
- modules that require a thin compatibility adapter;
- behavior that must remain strategy-specific;
- private or duplicated mechanisms that must not be extended; and
- any proposed dependency with its necessity and failure boundary.

The default is reuse. A new abstraction is permitted only when no reviewed existing or
native capability satisfies the exact contract and a focused failing test demonstrates
the missing boundary.

### 2.3 Behavioral freeze and test ladder

Before migration, freeze representative behavior for signals, sizing, instrument
selection, state persistence, order identity, entry-intent behavior, protection,
partial fills, unknown acknowledgements, emergency exits, and reports. Onboarding must
pass, in order:

1. manifest and static contract tests;
2. strategy unit and golden-behavior tests;
3. adapter and native RiskEngine tests;
4. accounting, capital, drawdown, and lifecycle integration tests;
5. restart, replay, concurrency, and fault-injection tests;
6. content-addressed wheel/image verification; and
7. a separately authorized, flat demo canary.

Failure leaves the strategy unbound or in its durable nontrading state. A generated
overlay, built image, started container, or successful enqueue is not onboarding
completion.

### 2.4 Activation sequence

The executable sequence remains:

1. validate the product-discriminated manifest and immutable references;
2. persist the non-authoritative bootstrap goal and unbound pool;
3. run the exclusive read-only bootstrap observer;
4. obtain signed identity, mode, coverage, flatness, and orderlessness evidence;
5. atomically create the model-v2 epoch, ACTIVE binding, deployment and credential
   authority, ATTESTING lifecycle revision, and ACTIVE observer assignment;
6. start the runner hard-REDUCING with callbacks/submission disabled;
7. verify the execution credential and reconcile all local and venue work;
8. attain HALTED through a fenced execution attestation;
9. observe and settle the user-controlled funding contribution;
10. prove capital, collateral, drawdown, treasury, and continuous authority; and
11. require an explicit manager-owned RUNNING CAS.

The implementation ledger and canonical context file record each boundary, evidence
identifier, commit, artifact digest, reviewer verdict, rollback, and next safe action.

## 3. Strategy offboarding methodology

Offboarding is the existing durable Remove goal, not container deletion.

### 3.1 Entry block and reduction

The manager records the remove-goal identity and writes desired REDUCING. The workflow:

- blocks every exposure-increasing path;
- cancels increasing regular, algo, emulated, queued, and ambiguous work;
- reconciles partial fills and unknown submissions by deterministic identity;
- executes exact-leg exits through native RiskEngine; and
- retains verified venue-native or strategy-managed protection until flat.

Restart resumes the same goal. Identical evidence produces no duplicate lifecycle
revision, order, incident, or repair loop.

### 3.2 Closure sequence

The independent observer must prove flat, orderless, quiescent, liability-free HALTED
state. Then:

1. revoke the trade key while retaining the read-only observer key;
2. open the predeclared treasury window;
3. let the user sweep funds directly in Binance;
4. classify, journal, reconcile, and settle the sweep;
5. close the accounting epoch without rewriting history;
6. stop runner and observer;
7. revoke the observer key;
8. record terminal RETIRED; and
9. tombstone the binding.

An interruption leaves the durable Remove goal unresolved in the safe state. Historical
events, reports, evidence, artifacts required for rollback, and audit references are
never deleted as part of offboarding.

## 4. Canonical implementation context

The shared authority is the git-tracked file:

`docs/superpowers/startup/usdtm-subaccount-migration/IMPLEMENTATION_CONTEXT.md`

Codex persistent memory stores only a concise project pointer and durable working
preferences. It does not duplicate active task state, evidence, or the plan.

### 4.1 Required context fields

The file contains:

- monotonic context revision, update time, writer, and content hash;
- current objective and explicit non-goals;
- approved decisions and immutable safety invariants;
- exact NT-V3, Strategies, core, schema, artifact, and policy baselines;
- current task, completed prerequisites, and next safe action;
- owned files, branches, commits, remote branches, and PRs;
- tests and evidence completed and still required;
- blockers, assumptions, stop conditions, and pending approvals;
- agent assignments and the context revision/hash they consumed;
- free disk space, projected peak, and any storage intervention state; and
- proposed context deltas returned by agents but not yet accepted.

The primary agent is the sole writer. Subagents read the current revision and return a
small proposed delta with evidence references. They never edit the context file.

### 4.2 Update and compaction protocol

The primary agent updates the context:

- after every material decision, reviewed task, or commit;
- before and after an agent handoff;
- before pausing, ending a session, or deliberately compacting/summarizing context;
- when the environment signals approaching context pressure; and
- whenever authority, blockers, repository state, or the next safe action changes.

Automatic compaction may occur without an actionable pre-hook. To make that safe, the
context is also checkpointed at every material boundary rather than waiting for the
last possible token. After any unexpected compaction or new session, work stops until
the primary agent reloads the context, reads the targeted plan section, and reconciles
`git status`, current branch, recent commits, remote state, agent ownership, and pending
approvals. Any mismatch becomes a recorded blocker, not an inferred continuation.

## 5. Agentic orchestration and token discipline

Agent orchestration is a development practice only. It does not add a product service.

### 5.1 Roles and ownership

- The primary agent owns plan sequencing, shared files, context writes, integration,
  external approvals, and final claims.
- A worker owns one bounded file set or responsibility and does not revert concurrent
  work.
- An explorer answers a narrow codebase question without editing.
- A reviewer receives clean, precise evidence and remains independent of the author.

Only one agent writes a given file or responsibility at a time. Recursive delegation is
prohibited unless the plan explicitly requires it. Use the minimum number of agents
needed for independent work or review.

### 5.2 Handoff packet

Every delegated task supplies:

- exact task number and objective;
- exact paths and responsibility boundary;
- prohibited files/actions;
- base commit and branch;
- canonical context path, revision, and hash;
- relevant spec and plan sections;
- expected tests, commands, and output format; and
- the required context delta and evidence references on return.

An agent that observes a changed context revision, overlapping ownership, dirty
unexpected file, missing evidence, or broader required scope stops and reports it.

### 5.3 Token-efficient evidence practice

- Read the context index first, then only relevant plan/spec/code ranges.
- Prefer `rg`, targeted line ranges, exact symbols, and capped command output.
- Store large logs and evidence as files with hashes; return paths and decisive excerpts.
- Do not paste full conversation history into agent prompts.
- Do not repeatedly reread unchanged whole documents or repositories.
- Return findings, diffs, commands, exit codes, unresolved risks, and a proposed context
  delta rather than a long process narrative.
- Reuse an existing agent for a genuinely related follow-up; use a fresh reviewer when
  independence matters.

## 6. Storage management

Storage cleanup is manual-intervention-only.

### 6.1 Preflight

Before every wheel/image build or storage-heavy integration run, record:

- filesystem free bytes and percentage;
- Docker image, container, volume, and build-cache inventory;
- worktree and existing wheel/artifact sizes;
- retained rollback and evidence materials; and
- a conservative projected peak for the planned operation.

If current free space is below 10 GB, or the projected peak would leave less than
10 GB, stop before the operation and request manual intervention. Unknown projected
usage is itself a reason to request direction before a large build.

### 6.2 Prohibited automatic action

No agent, script, test, release command, or post-merge hook may automatically delete,
prune, garbage-collect, or overwrite images, containers, volumes, caches, wheelhouses,
worktrees, logs, artifacts, or evidence.

Agents may produce a cleanup inventory containing exact path/object ID, size,
ownership, last known use, reproducibility, dependency/rollback references, and
estimated reclaimable space. The user performs cleanup manually. After intervention,
the primary agent remeasures storage and records evidence before resuming.

Current artifacts, last-known-good rollback artifacts, signed evidence, required test
fixtures, and reproducibility materials are protected. An old item becomes a candidate
only after reference checks prove no active deployment, rollback packet, open PR,
worktree, audit, or test depends on it.

## 7. Reuse-first implementation rules

Every task begins with a reuse inventory. The selection order is:

1. an existing reviewed project module;
2. a public NautilusTrader interface;
3. the Python standard library or Rust standard library at an existing Rust boundary;
4. an already-pinned maintained dependency; and
5. a small focused new module.

Python remains the default for orchestration, policy, database, CLI, and workflow code.
Rust is used only at an existing Rust boundary or for a measured correctness or
performance requirement. There is no speculative Rust rewrite.

A new dependency requires a written gap analysis, version pin, license/security review,
failure-mode assessment, maintenance owner, and a failing test showing why existing or
native code is insufficient. Do not add a duplicate lifecycle engine, accounting
framework, retry system, orchestration service, serialization format, or generic utility
layer. Thin adapters isolate external APIs and retain compatibility tests.

## 8. Git and GitHub history

Use one branch and pull request per independently reviewable plan task.

- Branch from the exact reviewed base using `codex/<task-name>`.
- Use small conventional commits that identify the task, context revision, and evidence.
- Do not amend or rewrite a commit after evidence review; add a corrective commit.
- Never force-push, push directly to the protected/default branch, or mix unrelated
  changes.
- Open a draft PR after the first coherent commit and push each reviewed checkpoint.
- Cross-repository tasks use separate linked PRs with exact counterpart references.
- Before pushing, reconcile remote state, verify branch/diff scope, run the task checks,
  update the canonical context, and scan for secrets/generated artifacts.
- After pushing, record the remote branch, commit, PR, and evidence in the context and
  implementation ledger.
- Mark ready only after independent review and full evidence.

Push, draft-PR creation, ready-for-review transition, merge, deployment, branch deletion,
and tag deletion are distinct actions. The plan authorizes push and draft-PR creation at
the task checkpoint, but merge, deployment, destructive cleanup, and branch deletion
remain separately authorized. No automatic deletion follows merge.

## 9. Plan integration and acceptance

The master implementation plan will:

- add these contracts to its authority and mandatory per-task protocol;
- expand Task 0 to initialize the context and lifecycle runbook;
- make onboarding explicit in the manifest, compatibility, Add-goal, release, and
  canary tasks;
- make offboarding explicit in the Remove goal and acceptance matrix;
- add context-hash, handoff, storage, reuse, push, and PR evidence to every task ledger;
- extend the release gate with non-destructive context/storage/build checks; and
- make a task incomplete while its context, evidence, ownership, remote history, or
  storage headroom is unknown.

Required adversarial tests include stale context after compaction, a worker using a
superseded context hash, concurrent file ownership, missing context delta, build below
the 10 GB threshold, unknown projected peak, embedded cleanup commands, unnecessary
dependency introduction, onboarding interruption at every durable boundary, offboarding
restart with retained protection, rejected force-push/history rewrite, and a PR that
cannot trace its exact plan task and evidence.

The target result is not more machinery. It is one durable direction of travel: agents
can resume accurately, strategies enter and leave safely, builds stop before storage
exhaustion, existing code is reused, and reviewed GitHub history preserves every task.
