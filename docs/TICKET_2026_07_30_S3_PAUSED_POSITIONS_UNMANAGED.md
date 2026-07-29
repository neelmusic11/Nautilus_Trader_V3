# TICKET 2026-07-30: S3 Paused Positions Shown Unmanaged

## Strategy

S3 MacheteV8b (`s3_machete_v8b_binance_nt`)

## Status

Fixed in manager projection. Runtime stop-loss behavior verified from logs and
reconciliation evidence.

## Symptom

S3 was auto-paused by the loss guard, and the NUI portfolio endpoint displayed
its open positions as `unmanaged`.

## Root Cause

The manager helper that decorates open trades for non-running strategies treated
`paused` the same as `offline`, `stopped`, `error`, `halted`, and `faulted`.
That overwrote live trade reconciliation status with `unmanaged` even though a
paused strategy is designed to block new entries only.

## Runtime Evidence

- S3 remained alive and continued timer-based native execution reconciliation.
- Open S3 rows in `live_trades` had `recon_status='cache_verified'`.
- Reconciliation logged active reduce-only `STOP_MARKET` hard-floor orders for
  the open S3 positions.
- S3 processed an exit after the pause command: MANA exited at 2026-07-29
  21:15:00 UTC after the pause was applied at 2026-07-29 20:00:48 UTC.

## Fix

Removed `paused` from manager-side states that cause open trades to be marked
unmanaged. Paused positions now preserve their live reconciliation status in the
NUI/API; fully stopped/offline/error/halted/faulted strategies still surface
open positions as unmanaged.

## Validation

`pytest -q tests/test_manager_paused_positions_managed.py`
