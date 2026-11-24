# Accounting Reset Runbook

An accounting reset is a financial control operation: it closes no venue position, cancels no order, and changes no Binance balance. It creates a new accounting epoch from fresh, signed Binance evidence only after the selected pool is proven flat and orderless. A normal process or container restart always resumes the same epoch.

## Authority boundary

Development, CI, and release-gate success do not authorize a reset. Preview requires an authenticated local recovery administrator and CSRF protection. Execution additionally requires separate operator authorization for the named demo or live account. Never execute a reset to repair a reconciliation difference, make a rollback pass, or replace missing history.

The manager uses only the scoped `accounting_manager` capability. It cannot write journal tables directly or use coordinator ingestion credentials.

## Preconditions

Before requesting a preview:

1. Identify the exact pool and Binance environment; do not infer them from a strategy name.
2. Confirm the accounting coordinator is healthy and signed evidence is fresh.
3. Confirm no deployment, restart, mode change, or other operator action is in progress.
4. Obtain explicit reset authorization. For a real reset, the venue account must be flat and orderless for the pool.
5. Preserve the current epoch and reconciliation evidence. Append-only financial rows are never deleted for a reset.

`COMPLETE_EMPTY` readiness evidence is not venue-flat proof. Preview independently reads signed Binance account, position, and open-order state.

## Preview

Use the existing Accounting control in NUI. It calls:

```text
POST /api/v1/accounting/pools/{pool_id}/reset/preview
```

Review the returned pool, environment, account fingerprint, mode, current Binance baseline, inventory, opening `HOUSE` postings, risk timezone, source hash, and these preconditions:

- `fresh=true`
- `flat=true`
- `orderless=true`

Preview is non-financial: it creates an expiring, immutable `PREVIEWED` control/audit record but no epoch, journal posting, allocation, or wallet. The token is single-use and expires within 15 minutes. Do not copy a preview between accounts or operators.

## Execute

Only after a second operator review, execute through the same NUI confirmation flow. The request carries the server-issued preview ID, token, payload hash, and source hash to:

```text
POST /api/v1/accounting/pools/{pool_id}/reset
```

The manager atomically consumes the preview, then re-fetches signed Binance evidence outside the database transaction. Any expiry, hash change, account/mode drift, position, open order, stale source, or credential mismatch returns a conflict or unavailable result and creates no epoch. Refresh the preview; never retry with edited fields.

On success, one protected transaction creates and validates the candidate epoch and balanced opening `HOUSE` postings, activates it, and records immutable success evidence. Entry authorization remains disabled until reconciliation is independently healthy.

## Failure and recovery

- `409`: preview expired, was consumed, or signed evidence drifted. Obtain a new preview.
- `422`: malformed or out-of-scope request. Correct the request; do not bypass validation.
- `503`: signed venue evidence or the accounting capability is unavailable. Restore that dependency before retrying.
- Interrupted execution: inspect the control record and reconciliation response. Never assume success and never submit the same token blindly.

A failed final signed check leaves the consumed control record as `FAILED` with audit evidence and no epoch. A candidate activation failure rolls back the complete candidate transaction.

## Restart and rollback

A restart reacquires the coordinator advisory lock, resumes the same durable epoch, and replays overlap windows idempotently. It must not be used as a reset mechanism. Verify the epoch ID is unchanged after any separately authorized restart.

Application rollback is forward-operational: set `ACCOUNTING_LEDGER_MODE=shadow` in a reviewed deployment and retain every journal, epoch, reset-control, and audit row. The Phase 1 Binance headline remains available. Do not downgrade or delete financial schema containing evidence.

## Release evidence status

The Phase 2 release lane exercises reset contracts with mocked signed sources and disposable databases only. Demo accounting reset and operator canary remain `NOT EXERCISED (authorization-gated)` unless a separate operator record says otherwise.
