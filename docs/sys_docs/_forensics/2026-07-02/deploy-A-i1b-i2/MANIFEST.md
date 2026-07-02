# Forensic capture — Phase I DEPLOY-A (I-1b never-drop safety lane + I-2 case-insensitive commands)

**Date:** 2026-07-02 (UTC ~08:5x)
**Trigger:** §9 forensic capture before the destructive fleet restart that activates I-1b + I-2 +
the discriminator. Doubly relevant: the fleet is currently **frozen** from a reboot-race connect
failure (see below) — that live-only state is unreproducible once restarted.

## Deploy summary
- **Merged to main:** NTV3 #101 (I-1b) `93641fd`, #102 (I-2) `1f77deb`; NS #62 (I-1b) `8cb4c97`,
  #63 (I-2) `2c6aeb9`. Discriminator #100/#61 already on main. (#103 = DEPLOY-B, deferred.)
- **Live checkouts reconciled to main:** NT-V3 `b007-s8-elliot-5m-parity` (0 behind), NS
  `phase-15-command-lifecycle` (0 behind). NS S4 `RalliV1_NT.py` discriminator `SAFETY_ORDER_TAG`
  composed cleanly with phase-15's local S4 (verified x2 on all 6 strategies; 13/13 Phase I NS
  tests green). I-1c 30/s configs committed (`ce76312`).
- **Images:** runner `:latest` re-tagged from `:i1b` = `d3d6cdad8f0b` (safety lane verified live:
  `max_order_submit_safety_rate=50/00:00:01`, `throttle_exempt_reduce_only=True`, nt 1.224.0).
  Relay `:latest` rebuilt = `85f465764b7a` (ORDER_SUBMIT_RATE_DROPPED formatter present).
  Rollback tags: runner `:pre-i1b-deploy-rollback` = `74e8028eb53b`; relay
  `:pre-i-deploy-rollback` = `90dc1bee79ee`.

## Pre-restart live incident (root-caused this session)
5/6 strategies (S8, S3, S4, S5, S6/at-v11-ho) were **frozen** — Binance DataEngine + ExecEngine
failed to connect on the ~06-30/07-02 workstation-reboot restart:
`Error running '_connect' → TypeError(exception() takes exactly 2 positional arguments (1 given))`
→ `Timed out (120s) waiting for engines` → degraded RUNNING, no auto-reconnect. **Transient
reboot dependency-race** (co-occurring `_RedisError('LOADING …')`, instrument-provider
`Connection refused`, `DBV3 DECISION=BLOCK_START` stale candles). The TypeError is a rendering
bug masking the real connect failure. **Binance DEMO/testnet — no real capital.** Only
`ns4dca-ctl` (S11) stayed connected. See `logs/*.tail.log`.

**New follow-up (not in these PRs):** NT node stays in degraded RUNNING with no reconnect after a
failed initial connect; the `_connect` TypeError hides the cause. Robustness gap in Phase I's
operator-control theme.

## Captured artifacts
- `docker_ps.txt`, `container_inspect.txt`, `image_ids.txt` — runtime + image state.
- `logs/<container>.tail.log` — per-strategy connect-failure evidence.
- `open_positions.csv` — **6 open S8 positions** unmanaged during the freeze (BCH/BEAT/C98/ONT/RED/XVG,
  all LONG, `S8-ELLIOT-*`).
- `nui_commands_baseline.txt` — **I-2 evidence:** 18 `FORCE_EXIT` (uppercase) **failed** vs working
  lowercase `force_exit` — the exact case-sensitivity "no handler" bug I-2 fixes.
- `git_reconcile_state.txt` — both checkouts at 0-behind-main.

## Re-prove targets (post-restart → this dir)
1. Each strategy boots the safety lane (`Set MAX_ORDER_SUBMIT_SAFETY_RATE …: 50/…`) AND connects
   (DataEngine/ExecEngine connected — recovers the freeze).
2. A safety order survives a saturated standard lane.
3. Halt+Flat + autonomous kill-switch fan-out CLOSE on every strategy (I-2 live re-prove).

## ⚠ UPDATE — connect bug is PERSISTENT (re-prove BLOCKED)
On the fresh i1b restart, at-v11-ho **re-hit the identical `_connect` TypeError with healthy
infra** → the reboot-race diagnosis was WRONG; this is a persistent client-side connect bug in the
runner image (present in BOTH `:pre-i1b-deploy-rollback` and `:i1b` — NOT introduced by I-1b).
- Binance testnet endpoints REACHABLE (demo-fapi HTTP 200/0.57s; stream. + testnet.binancefuture.com TLS ok).
- Fails ~2.6s after "Connecting...", on BOTH DataClient (no-auth market stream) AND ExecClient → common
  early code path in `_connect`, not auth/network.
- I-1b safety lane VERIFIED live on at-v11-ho: `Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop
  lane): 50/00:00:01`. I-1c `30/00:00:01` confirmed. DEPLOY-A code/image deployed correctly.
- Fleet-restart STOPPED after [1/6] (at-v11-ho only) to protect S11 (ns4dca-ctl, the sole connected
  strategy, up 5h). s3/s4/s5/s8 remain on the old frozen containers.
- Re-prove (safety-order-survives-lane + Halt+Flat/kill-switch close) BLOCKED: needs connected strategies.
- Evidence: logs/at-v11-ho_FRESH-i1b-restart_connect-fail.log.
