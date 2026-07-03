# OPEN_QUESTIONS — v2 Hardening Engagement (living doc)

**Updated:** 2026-07-03 · Consolidated UNKNOWNs from Phase 0 ([full report](PHASE0_AUDIT_V2_2026_07_03.md), per-section UNKNOWN blocks). Every item here was explicitly *not* guessed at — each needs a runtime check, a live query, or operator input.

## Needs a LIVE check (cannot be answered from source)

| # | Question | Origin | How to resolve |
|---|----------|--------|----------------|
| Q1 | Binance API key scope: trade-only? withdrawals disabled? IP-restricted? (live + demo key sets) | §8 P5 | `GET /sapi/v1/account/apiRestrictions` with each key (Phase 1 acceptance item) |
| Q2 | Per-symbol venue leverage values vs strategy assumptions (S4/S5/S8 never pin leverage) | §3 F7 | `GET /fapi/v2/positionRisk` / symbolConfig per account |
| Q3 | Does the running PG cluster apply `idle_in_transaction_session_timeout` 60s for strategy_user? | §8 P8 | `SHOW` / pg_settings live query (memory open item) |
| Q4 | Do VERSION 3.1.17 images actually exist in GHCR? | §8 P1 | Registry check |
| Q5 | Liquidation/ADL round-trip on a strategy-owned hedge position: does the EXTERNAL-tagged fill flatten cache + write correct PG PnL? | §3 U2 | Demo-account reproduction (anti-drift "done = runtime artifact") |
| Q6 | Does the 60-min periodic instrument reload route through the sidecar-patched provider in prod? | §4 D7 | Container logs |
| Q7 | Deployed-image flag state for I-1b safety lane vs S4/S8 YAML `max_order_submit_rate` stopgap comments | §3 U3 | Inspect running container config/env |
| Q8 | `instruments` table: writer exists but 0 live rows — has the listing-date sync ever run/failed since Re-Arm? | §6 | Data-updater logs / manual run |
| Q9 | Was the Redis-loss rehearsal (`scripts/verify-redis-loss.sh`) ever executed? (treated as never-run) | §7·9 | Ops-log check or just run it (Phase 12) |
| Q10 | Does the 2026-07-02 rate-aware fleet restart satisfy the bridge-PG-fix deploy verification? | §7 U1 | Compare deployed image build date vs NS `40da04b` |
| Q11 | Is `watchdog.sh` in root's crontab? (no /etc/cron.d or systemd timer; user crontab empty) | §8 R2 | `sudo crontab -l` |

## Needs deeper code tracing (bounded, not done in Phase 0)

| # | Question | Origin |
|---|----------|--------|
| Q12 | Rust WS reconnect/backoff parameters in `nautilus_core/crates/network` | §4 |
| Q13 | Exec-client instrument staleness: does the data-client 60-min reload refresh exec-side cached instruments via shared Cache? | §4 |
| Q14 | `_get_datetime_tag` resolution (`common/generators.pyx:43-52`) — restart-window client-order-id collision possibility (low risk) | §2 |
| Q15 | Does any external monitor detect the "zombie node" state (engines up, trader never started)? health-monitor sees the container as healthy | §2·8 |
| Q16 | S4/S5/S6/S11 trailing/peak restart semantics — only S8 deep-verified; others share the pattern | §7 U4 |
| Q17 | `depends_on: postgres: service_healthy` present in ALL strategy overlays? (verified S5 only) | §7 U5 |
| Q18 | Which NOTIFY categories do the `events` triggers forward? | §5 |
| Q19 | `kill_switch_daemon.py` runtime arming semantics vs `metadata`-table kill state | §5 |
| Q20 | health-monitor duplicate-alert burst after its own restart (in-memory baselines) | §7 U6 |
| Q21 | Does any strategy YAML set `max_notional_per_order` at the NT RiskEngine level? (S5/S3 confirmed absent) | §4/§8 R6 |
| Q22 | Frequency of empty `clientOrderId` in Binance reports (liquidation/ADL) triggering the UUID fallback | §2 |

## Needs OPERATOR decision

| # | Question | Origin |
|---|----------|--------|
| Q23 | G0 rollout timing (recompile + `futures_default_margin_type=ISOLATED` + G0-C migration for positioned symbols) — currently flag OFF, CROSS risk live | §3 F6 / §8 R7 |
| Q24 | Approve §6.3 removal list (dead-table cluster, legacy `commands`, `command_log`, `order_book_snapshots`, dead-UI commands, Telegram stale hard-codes)? | §6 |
| Q25 | Is the 12–20% crash-window exposure (venue floor only, tight stops in-process) acceptable by design, or mirror tight stops on-venue? | §3 S2 |
| Q26 | Wire modify_stop/cancel_order/reload_trade handlers (M-CL4) or remove the endpoints? | §6.1 |
| Q27 | Schedule the post-Re-Arm DR restore drill (current backup restore path untested since architecture change) | §7·11 |
| Q28 (U-P2-IDX-1) | `tests/test_pg_indexes_present.EXPECTED_INDEXES` has 5 STALE entries — `strategy_events_pkey`/`signal_events_pkey`/`reconciliation_events_pkey` (tables consolidated into `public.events` by Plan-14 S3) + `candles_pkey`/`funding_rates_pkey` (index names absent from live). Gate is skip-clean-in-CI (no DSN) AND would go red vs live. Prune stale + supply CI DSN (LD-33) in a dedicated P2 ticket, not T-P2-02a. | T-P2-02a impl (2026-07-04) |
