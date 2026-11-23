# Subaccount Baseline V2 Risk Snapshot

## Classification

- Gate: hard-gate
- Risk: critical
- Scope: static qualification of recovered deployed source
- Runtime authority: false
- PLAN-T00: disabled

## Active risks

1. **Ordinary CI retains heavy release capability.** The exact baseline-v2 pull request
   is confined to a fail-closed static route. Ordinary accounting release lanes still
   contain image/container and release operations, so classifier or dependency drift
   remains a hard stop. The embedded classifier is regression-tested against the exact
   schema-v7 predecessor blob and routes the reserved PR to `static_route=true`.
2. **GitHub enforcement is unavailable.** Protection and ruleset capability returned
   HTTP 403, while merge, rebase, and squash remain enabled. Checks are
   governance-required, not server-required; merge, ready-for-review, repository-setting
   changes, and every `main` push remain disabled.
3. **Recovered history is operationally sensitive.** The 220-commit recovered range is
   preserved, while the old 56-commit architecture lineage is excluded. Merge, copy,
   cherry-pick, rebase, or squash across that boundary would destroy the intended
   authority.
4. **The companion repository is immutable cross-repository authority.** Schema v8 pins
   the clean remediation ref to commit `6459d02e87c91940a77d3e11556e36595e1b28d8`
   and tree `2ce59d12ecb54960e3cfef664e4eaab9933386b0`. A missing read credential,
   ref drift, dirty checkout, different tree, or any path beyond the two-path allowlist
   blocks qualification.
5. **Image labels are incomplete evidence.** Local images include the deployed revision,
   other revisions, and images without revision labels. No image label proves a running
   filesystem or authorizes redeployment.
6. **Evidence may contain secrets or operator paths.** Every accepted object is captured
   before emission, redacted, no-echo scanned, mode `0600`, content-addressed, and
   independently verified. Any match quarantines and blocks.
7. **Storage growth is bounded but residuals are retained.** Projected free space exceeds
   10 GiB. Evidence, secure pytest allocations, and the companion worktree are deliberate
   residuals; no automatic deletion, pruning, cache removal, or reclamation is allowed.

## Resolved qualification hazards

- The initial companion candidate failed static qualification and remains historical.
- The first S99 remediation object lost four lifecycle audit calls and activated a
  previously unwired daily-kill configuration value. Schema v8 instead binds the
  additive correction that restores log-before-`super()` behavior and preserves the
  legacy-effective `0.08` threshold.
- The first schema-v8 embedded classifier referenced the schema-v6 lock blob. A focused
  RED now requires the schema-v7 predecessor, and direct execution proves the reserved
  pull request reaches the static route while a marker-changing main push blocks.
- Every manifest entry is `CORRECTED`; the immutable projection, exact evidence hashes,
  and all seven original RED predicates remain preserved.

## Safety boundary

This phase changes only the enumerated governance, tests, workflow, S99 companion
composition seam, and documentation paths. The S99 correction preserves the effective
gate threshold and event/fill dispatch. It does not change signals, orders, positions,
accounting, capital, settlement, reconciliation, drawdown policy, recovery, cadence,
venue behavior, database behavior, or migrations.

Before merge, rollback is branch abandonment. After a future separately authorized
merge, rollback is an additive revert of qualification corrections. Recovered history,
the preserved old branches, authority locks, and immutable migrations are never
rewritten.

## Stop conditions

Stop without fallback for authority drift, unexpected remote branch/PR state, secret
detection, extra failure predicates, an unlisted path, unknown storage peak, projected
free space below 10 GiB, missing or mismatched companion authority, skipped-success CI
behavior, manifest/digest drift, prohibited command reachability, or inability to prove
no runtime action. Never retry an unchanged failure.
