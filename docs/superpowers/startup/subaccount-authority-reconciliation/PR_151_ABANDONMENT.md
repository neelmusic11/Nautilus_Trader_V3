# PR #151 Controlled-Abandonment Record

## Decision

Abandon draft [PR #151](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/151)
without merge. Close it administratively only after the clean replacement branch is
published, link the replacement draft PR in the closing comment, and preserve its remote
branch and all local history.

## Why the path is not authoritative

PR #151 is a raw revert of merged baseline-v2 PR #150. Its published head
`ab257673ce8a1e9d59b5617430ba4cd96fd82145` changes 289 files and failed the migration
test suite while its script/Compose lint job passed. It does not restore one reviewed
architecture-authority lineage from deployed `main`.

The local controlled-revert continuation at
`c165e9f0b560e8632c87a5fefccb5a44340a80fc` contains fifteen unpublished commits and
an uncommitted governance-test edit. Those records may contain useful forensic lessons,
but they are not copied into this branch and do not authorize a compatibility layer,
schema successor, product change, or runtime action.

## Replacement lineage

The replacement is the documentation-only branch
`codex/subaccount-authority-reconciliation`, rooted directly at deployed GitHub `main`
`3af26a9536547dbe7df61ae0c9224a2eb4007546`. It mechanically restores the reviewed
authority documents from commit `964fa955bed25995c0f820ac4dfae73fdf0ad632`, reconciles
their provenance and cross-references to current `main`, and opens one draft PR.

Closing PR #151 is not a merge, revert deployment, rollback, product change, branch
deletion, runtime action, or trading action.
