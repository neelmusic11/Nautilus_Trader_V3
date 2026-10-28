# Accounting Reconciliation Runbook

Pool reconciliation compares fresh signed Binance state with the append-only journal rebuilt from the active epoch. It is account authority, separate from the existing strategy-level core-versus-`live_trades` drift report.

## Read the result

Use NUI or the authenticated read-only endpoint:

```text
GET /api/v1/accounting/pools/{pool_id}/reconciliation
```

The response identifies the pool and epoch, expected and observed amounts, difference, signed-source freshness, evidence watermark, status, and whether entry authorization is enabled.

| Status | Meaning | Operator response |
|---|---|---|
| `RECONSTRUCTING` | Approved cutoff replay or baseline proof is incomplete | Keep entries blocked; allow replay to continue and inspect watermarks |
| `HEALTHY` | Fresh source and exact conservation checks pass | Preserve evidence; this alone does not authorize activation or deployment |
| `STALE` | Signed snapshot or source coverage is outside its freshness contract | Restore ingestion/freshness; do not reset or relabel the result |
| `BROKEN` | A material unexplained difference exists | Keep entries blocked and trace the first missing/duplicate source event |
| `BLOCKED_EXTERNAL` | Venue/account mode or another external prerequisite blocks proof | Correct the external condition under operator control |

## Conservation contracts

For Futures USDT:

```text
expected wallet = epoch baseline wallet + post-baseline USDT economics
expected margin = expected wallet + signed unrealized PnL
```

Either wallet or margin difference at an absolute value of `0.001 USDT` or more is blocking. Any native-asset quantity difference is blocking. Fees, funding, realized PnL, deposits, withdrawals, and transfers retain their original signs and typed source identity; unexplained economics stays in `HOUSE/UNATTRIBUTED` rather than being called trading PnL.

For Spot, reconcile USDT cash and every non-USDT asset independently. USDT difference at `0.001 USDT` or more is blocking; each native asset quantity must tie exactly at exchange precision. Never net Spot inventory into Futures collateral.

Balanced events and `HOUSE` postings must tie exactly. Corrections are compensating events that reference the original identity; journal events and postings are append-only.

## Triage sequence

1. Confirm the pool/environment/account identity and active epoch ID.
2. Confirm signed snapshot freshness and the covered-through watermark for every required source.
3. Rebuild from durable source events and compare the Decimal projection with the incremental projection.
4. Locate the earliest missing, duplicate, mis-signed, or misclassified event. Check overlap-page restart boundaries and venue idempotency keys.
5. Confirm capital movements are typed as deposits, withdrawals, or transfers and that Spot trade/inventory evidence is complete.
6. Preserve the failed reconciliation and logs. Do not mutate rows, insert a balancing amount, reset the epoch, or loosen the threshold.

Coordinator crash/restart recovery must reuse the same epoch, replay overlapping pages, and produce no duplicate posting or lost event. A restart that creates a new epoch is a release-blocking defect.

## Release checks

Run the non-mutating gates from the repository root:

```bash
./scripts/test-accounting-release.sh phase2
python3 -m pytest -q tests/accounting \
  -k 'journal or ledger or reset or restart or calendar or reconciliation'
```

The revision-labelled artifact is written under `docs/sys_docs/_forensics/accounting/phase2/`. It proves fixture/disposable-database behavior only. Soak, demo reset, operator canary, deployment, and signed live Binance actions require separate authorization and evidence.

## Rollback boundary

Return `ACCOUNTING_LEDGER_MODE` to `shadow` through the normal reviewed deployment path. Retain journal, epoch, daily baseline, reconciliation, and reset-control rows. Do not delete evidence or mutate protected `accounting.*` metadata to make a historical result appear healthy.
