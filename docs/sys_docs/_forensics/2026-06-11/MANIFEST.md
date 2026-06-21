# Milestone 0 — Forensic Capture Manifest (2026-06-11)

> Captured under **LD-RD-1 FULL BLACKOUT**, anti-drift rule 9 (forensic capture before any destructive/irreversible runtime change). All capture below is **read-only**. Step 0.5 (sequential strategy shutdown) is NOT executed — it is **held for explicit operator go**.
>
> **Operator note (2026-06-11): the Binance demo account will be reset; currently-open positions need not be reconciled/closed.** This is precisely why the divergence evidence (S4 HUSDT 578 open row, the `-1003` storm, the `-1109` cap) is captured here first — it becomes unreproducible once the account is reset at Re-Arm (§A3).

## Fleet state at capture time
- 11 strategy/platform-strategy containers + platform services up. `health/fleet_ps_snapshot.txt`.
- **Healthy (heartbeat fresh):** S5-elliot-30m, AT-V11-HO, S1-VD-V12-bidir, NS4DCA-CTL. Each holds a `/tmp/*_health` file written within minutes of capture.
- **Unhealthy (NO heartbeat file at all):** S2-zvwap, S3-machete-v8b, S4-ralli-v1, S7-visiondonchand, S8-elliot-5m. Heartbeat absent ⇒ ExecEngine disconnected ⇒ Docker health failing. instrument-provider unhealthy (RC-001 false-unhealthy, failingstreak=30190).

## Step 0.1 — S4 RalliV1 recon (RC-004 repro source) → `s4/`
- `s4_full_log.txt` (20,232 lines / 2.9 MB; this boot 2026-06-07 19:17 → 2026-06-10 20:59).
- `s4_recon_evidence_grep.txt` (2,274 lines), `s4_external_ghost_grep.txt` (1,486 lines), `s4_docker_inspect.json`, `s4_health_file_state.txt` (confirms `/tmp/ralliv1_5m_health` **absent**).
- `live_trades_schema.txt`, `live_trades_per_strategy.txt`, `live_trades_s4_rows.txt`, `s4_open_husdt_row.txt`.
- **Key findings:**
  - **One open S4 position pinned: row id=61 `HUSDT` qty=578 LONG, open since 2026-06-09 12:24, `pnl_usdt` NULL, `nt_position_id=S4-RALLI-HUSDT-PERP-8-LONG`, `venue_order_id`/`trade_id` NULL.** This is the audit's `venue_qty=578` divergence, now bound to a concrete DB row. 80 reconciled_closed rows have non-null PnL.
  - **`-EXTERNAL` ghost mechanism captured live:** `Generated inferred OrderFilled ... position_id=...-EXTERNAL` followed by `WARN ExecEngine: Incorrect position ID assigned to fill: cached=S4-RALLI-... assigned=...-EXTERNAL; re-assigning from cache`. Root = P7-J dynamic-universe (`self.config.external_order_claims=None`, boot WARN "strategy.universe is empty (dynamic) — venue-reconciled positions will not carry strategy_id").
  - **`cached_qty=0 / venue_qty=578 / malformed JSON` payload is NOT in this boot's log window** (boot is 06-07; the audited malformed-JSON event predates it / was rotated). RC-004 repro must be reconstructed from the 2026-06-10 audit doc + the captured DB row + cache state, not from this log. **Flagged for RC-004.**
  - **F-004b confirmed against live DB:** `live_trades` columns are `entry_ts/exit_ts/created_ts` — **no `opened_at`** column exists. `reports.py` ORDER BY `opened_at` ⇒ 500.

## Step 0.2 — `-1003` IP rate-limit (E-003 source) → `rate1003/`
- Per-container `*_1003.txt` + `instrument_provider_rate.txt`.
- **Only the exec-connected pollers generate `-1003`:** S4 (1,370 lines), S5 (1,387 lines). **S2/S3/S7/S8 = 0 lines** (they never reached steady-state polling — see Step 0.3).
- Two distinct source IPs observed (`92.96.40.138`, `94.59.129.153`) ⇒ residential IP rotation; confirms IP-scoped 6000-req/min cap, *not* per-key. Message text instructs "use the websocket" — directly motivates Phase G (§E4).

## Step 0.3 — `-1109` userDataStream cap (§E3 source) → `uds_cap/`
- Per-container `*_uds.txt` + `disconnected_set_exec_tail.txt`.
- **Definitive cap evidence:** S2/S3/S7/S8 all batch-restarted 2026-06-09 01:39–02:00; each successfully `Binance API key authenticated` / `trading permissions` / `Account registered in cache`, then all failed identically: `Error on '_connect' RuntimeError(Request userDataStream.start failed: Invalid account.)` and later `Failed to re-authenticate after reconnect: ... User data stream is NOT active, disconnecting`.
- No literal `-1109` code string in current logs (it surfaces as "Invalid account" from `userDataStream.start`); the cap is the operative cause. Earlier-started strategies (S4/S5/AT-V11/S1-VD/NS4DCA) hold the ~8 concurrent stream slots; the 06-09 batch restart of 4 more exceeded the cap → permanent exec-disconnect with no retry recovery.
- **This gates the Re-Arm Milestone (§A3): sequential restart must respect ≤~8 concurrent futures userDataStreams, or apply the dedicated-IP/subaccount fix.**

## Step 0.4 — fleet health baseline (RC-005 "before") → `health/`
- `fleet_ps_snapshot.txt`, `inspect_health_<container>.json` (×10), `healthfiles_all.txt`.
- Baseline: 5 unhealthy strategies have **no** `/tmp/*health*` file; failingstreak S2/S3/S7=173, S8=172, S4=100, instrument-provider=30190. 4 healthy strategies heartbeat fresh. This is the "before" snapshot RC-005's structured-health work must improve on.

## NOT done (held for operator)
- **Step 0.5 — sequential strategy shutdown + freeze declaration.** Needs explicit operator go (the one irreversible step). Platform services (PG, manager, data-updater, instrument-provider, redis, cdc, backups) stay up. Per kill criterion: if any live-only state were uncapturable we would NOT shut down — but all four capture steps succeeded, so shutdown is unblocked pending operator confirmation.
