# Subaccount Baseline V2 Risk Snapshot

## Classification

- Gate: hard-gate
- Risk: critical
- Scope: static qualification of recovered deployed source
- Runtime authority: false
- PLAN-T00: disabled

## Active risks

1. **Existing CI build hazard.** The ordinary accounting release lanes can build images
   and run containers. Baseline-v2 must receive a separately proven static-only route;
   no phase execution mode may be invoked locally or in the baseline route.
2. **Private companion authority is unresolved.** Required `Nautilus_Strategies` branch
   refs and an Actions read mechanism were not proven at plan-writing time. Qualification
   must stop at Task 6 unless exact immutable authority is supplied or a reviewed fixture
   amendment replaces it.
3. **GitHub enforcement is unavailable.** Protection and ruleset capability returned
   HTTP 403, while merge, rebase, and squash remain enabled. Checks are governance-required,
   not server-required; merge and the first `main` push remain disabled.
4. **Recovered history is operationally sensitive.** The 220-commit recovered range is
   preserved, while the old 56-commit architecture lineage is excluded. Merge, copy,
   cherry-pick, rebase, or squash across that boundary would destroy the intended authority.
5. **Image labels are incomplete evidence.** Local images include the deployed revision,
   other revisions, and images without revision labels. No image label proves a running
   filesystem or authorizes redeployment.
6. **Evidence may contain secrets or operator paths.** Every accepted object must be
   captured before emission, redacted, no-echo scanned, mode `0600`, content-addressed,
   and independently verified. Any match quarantines and blocks.
7. **Storage growth is bounded but residuals are retained.** Current projected headroom
   exceeds 10 GiB. Evidence and secure pytest roots are deliberate residuals; no automatic
   deletion, pruning, cache removal, or reclamation is allowed.

## Safety boundary

This phase changes only enumerated governance, tests, workflow, and documentation paths.
It cannot change trading, orders, positions, lifecycle, accounting, capital, settlement,
reconciliation, drawdown, recovery, strategy, venue, database, or migration behavior.

Before merge, rollback is branch abandonment. After a future separately authorized
merge, rollback is an additive revert of qualification corrections. Recovered history,
the preserved old branch, and immutable migrations are never rewritten.

## Stop conditions

Stop without fallback for authority drift, unexpected remote branch/PR state, secret
detection, extra failure predicates, an unlisted path, unknown storage peak, projected
free space below 10 GiB, missing companion authority, skipped-success CI behavior,
manifest/digest drift, prohibited command reachability, or inability to prove no runtime
action. Never retry an unchanged failure.
