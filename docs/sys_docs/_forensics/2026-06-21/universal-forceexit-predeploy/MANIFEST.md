# Forensic capture — universal force_exit fix predeploy (2026-06-21)

Read-only snapshot taken BEFORE the operator-gated redeploy (manager-image rebuild +
`fleet-restart.sh --recreate`) of the universal cache-authoritative force_exit fix
(NT-V3 #91 / NS #56, merged to main). CLAUDE.md §5 rule 9.

## Why this matters
The fix targets RE-ADOPTED positions: after a restart NT-core rebuilds open positions
under the VENUE PositionId (`<SYM>USDT-PERP.BINANCE-LONG`) while `live_trades.nt_position_id`
keeps the original strategy-namespace id (`S8-ELLIOT-<SYM>USDT-PERP-<n>-LONG`). This snapshot
records the PRE-restart state where stored == cache (in-session opens); the post-restart
re-prove will show stored ≠ cache and that force_exit now closes under the live cache id.

## Files
- `docker_ps.txt`        — fleet container/image/status snapshot.
- `image_ids.txt`        — runner=74e8028eb53b (recon fix; SDK bind-mounted over it),
                           manager=367b35af1461 (26h; predates M-CL5/3G-A → rebuild target).
- `open_live_trades.tsv` — 8 OPEN positions, all S8 hedge-mode LONG, strategy-namespace ids.
                           These become the re-prove targets after re-adoption.
- `recent_nui_commands.tsv` — recent force_exit/command lifecycle rows.

## Deploy facts (confirmed via docker inspect)
- `/home/neelesh/NT-V3/nui/sdk` is BIND-MOUNTED into every strategy container → the SDK fix
  reaches strategies from the live checkout; a strategy restart re-imports it. NO runner rebuild.
- `nui/manager` is BAKED (no mount); the running manager (367b35af1461) lacks the M-CL5 backend
  (`halt_flat`/`ensure_reducible`) → manager image rebuild + recreate required for M-CL5 + 3G-A.

## Live checkouts at capture time
- NT-V3 `b007-s8-elliot-5m-parity` = b13cd69 (0 behind main; SDK fix present).
- NS `phase-15-command-lifecycle` = 1dcfc10 (0 behind main; contract test present).
