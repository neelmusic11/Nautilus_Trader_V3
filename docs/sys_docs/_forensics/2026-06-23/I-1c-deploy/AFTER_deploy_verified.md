# I-1c deploy — AFTER evidence (2026-06-23)

**Change:** `max_order_submit_rate` `5/00:00:01 → 30/00:00:01` on all 6 live strategy configs (S3/S4/S5/S6/S8/S11). Immediate burst relief so protective hard_floor stops + exits stop being throttle-dropped (SAHARA naked-position incident). Stopgap pending I-1b's never-drop safety lane.

**Deploy:** `scripts/fleet-restart.sh --rate-aware` (sequential, rate-aware). Took ~40 min — each restart waited for Binance request-weight to clear (spiked to ~3300, cleared <1000 before each). **All 6 reached healthy, imports OK.**

## Verification

1. **New rate active (today's boot, all 6):**
   ```
   nt-v3-s8-elliotv5ho-5m   → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   nt-v3-s3-machete-v8b     → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   nt-v3-s4-ralli-v1        → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   nt-v3-s5-elliot-v5ho-30m → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   nt-v3-at-v11-ho          → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   nt-v3-ns4dca-ctl         → Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
   ```
   In-container config confirms `/app/strategies/S8/.../strategy_config.yaml:31 = "30/00:00:01"` (bind-mount delivered).

2. **All 6 healthy** post-restart; S8 live-processing signals (`[SL-04] LA ENTRY …` 12:45).

## Corroborating evidence found during verification

- **2026-06-21 10:30:06** — a mass `MARKET_EXIT` event had its exit orders **DENIED: Exceeded MAX_ORDER_SUBMIT_RATE** across multiple symbols (BTR/C98/LAB…, `tags=['MARKET_EXIT']`). Confirms the throttle drops EXITS, not just stops → strengthens I-1 severity and links to I-2 (kill-switch flatten). (NT-core's own close_all uses `tags=['MARKET_EXIT']`; the SDK force_exit path uses `cmd:<id>` — the I-1 discriminator must cover both → unified `tags=['safety']`.)

## Watch-items (NOT regressions from this deploy)

- **S8 `venue_synced=False` + empty NT-core cache** post-restart is the expected `reconciliation_lookback_mins: 0` behavior (startup execution-recon disabled to avoid `-1003`; cache re-adopts from the live event stream). The cold-start guard correctly SKIPS orphan-closing the 8 open PG rows while venue is unsynced — positions are NOT being falsely closed; hard_floor stops are GTC on Binance and persist. This is the I-6 / Phase-G recon tension, separately tracked.
- **SAHARA `live_trades` id 50 still `status=open`** though venue is flat (you exited via the Binance app at 07:25:57; external SELL 3165 → `net_position=0`, but NT-core booked the close under the venue-namespace id `SAHARAUSDT-PERP.BINANCE-LONG` as a phantom SHORT). Live = I-6/Part-B-E.5 namespace commingling. Will reconcile as the event stream/bridge recon flips `venue_synced=True`, or needs an operator `reconcile_now` / manual PG close if it persists. **Monitor.**

## Pre-evidence
- `open_positions_before.txt`, `containers_before.txt`, `fleet_restart.log` (this dir).
