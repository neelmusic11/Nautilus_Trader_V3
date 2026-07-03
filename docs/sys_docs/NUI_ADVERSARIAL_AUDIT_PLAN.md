# Adversarial audit — NUI + NT-V3 system

**Goal:** find the bugs/risks that a single-reviewer pass (NUI_CODE_REVIEW_2026-05-09.md) and a single-operator UAT walk-through (NUI_TABLE_AUDIT_2026-05-09.md) cannot catch, by dispatching multiple specialised agents in parallel, each attacking the codebase from a different lens.

**Why adversarial vs. cooperative:** the prior reviews assumed each layer's contract holds; the adversarial pass *attacks* those contracts — concurrency races, partial-failure modes, malformed payloads, time-skew, secret leakage, kill-switch inversion, audit-trail tampering. The default mindset is "what's the worst that can happen" — not "is this nice code".

This plan is a proposal. **No agents launched until operator approves.**

---

## 1. Scope

### In scope
- `nui/manager/*` — all Python (`auth.py`, `manager.py`, `pg_endpoints.py`, `upnl_stream.py`, `db.py`, `pg_trades.py`, `commands.py`, `notifications.py`, `pnl_decomposition.py`, `regime_timeline.py`, `ui_assets.py`)
- `nui/manager/static/v3/` — all JS/JSX (`v3_app.jsx`, `v3_ext.jsx`, `nt_data.js`, `helpers.js`)
- `postgres/init/` — schema + cluster config + permissions
- `scripts/` — `pg-backup.sh`, `apply_pg_cluster_config.sh`, `rotate_nui_password.sh`, backup/cold-archive shell scripts
- `tests/` — coverage adequacy of the assertions
- `docker-compose.yml` — service isolation, secret mounts, network segmentation, healthchecks
- The 3 NUI commits on `main` (`1e80983`, `93592f7`, `20f82a5`) plus follow-ups (`570fd48`, `fcbe580`)

### Out of scope (explicitly)
- Strategy code (`Nautilus_Strategies/`) — separate repo, separate audit
- NT core (vendored in `nautilus_core/`) — upstream code
- `runner/` Dockerfiles for strategy runtime — different team
- `data-updater`, `cdc-translator`, `health-monitor`, `telegram-relay`, `backup-scheduler` services beyond their interaction with the manager

---

## 2. Lenses (what each agent attacks)

Eight independent lenses. Each lens is a separate sub-agent so findings don't groupthink.

### L-1 · Security
**Question:** can a malicious actor (a) read secrets they shouldn't, (b) place trades they shouldn't, (c) escalate from operator to host root, (d) tamper with the audit trail, (e) impersonate another operator?

Cross-checks:
- Auth: JWT signature scheme, secret strength, refresh-cookie rotation (just landed), CSRF double-submit, cookie SameSite/Secure/HttpOnly, login rate-limit bypass, timing attacks on `compare_digest`.
- Secret handling: Docker secrets, env-var leakage in `ps` output, log redaction, password file mode 600 enforcement.
- SQL injection: every `db.execute` and `cursor.execute` — string concatenation? unparameterised? `%s` vs `?` translation correctness.
- XSS / DOM-based injection: every `dangerouslySetInnerHTML`, every `innerHTML`, log message rendering, audit-detail rendering.
- Container privileges: docker-socket-proxy permissions (`CONTAINERS:1`, etc.), bind-mounts (read-only?), non-root UID, cap drops.
- Path traversal: `/api/v1/admin/container-logs?name=…`, log archive download, backup file naming.
- Command injection: every `subprocess.Popen`, every `os.system`, shell-script argument quoting.
- File permissions: `secrets/*.secret`, `backups/`, `logs/`.
- Audit immutability: can the operator tamper with `nui_audit_log` rows post-hoc?

### L-2 · Concurrency & race conditions
**Question:** what happens at the boundary of two concurrent things?

Cross-checks:
- ThreadedConnectionPool checkouts under simultaneous load; recreate-during-flight; watchdog readings during a recreate.
- `_upnl_force_reconnect: threading.Event` set while subscriber is in `select()`; what if SIGHUP arrives mid-handshake?
- `_refreshTokenOnce` singleton — multi-tab races, post-refresh storage consistency.
- INT-031 localStorage migration with two tabs.
- `_seed_nui_metadata_baseline` vs `pg_migrate` invoked simultaneously.
- SSE connection drop + reconnect: missed events? duplicate events? out-of-order events?
- `_db_change_broadcaster` 2 s poll vs `_broadcast_sse` direct calls — interleaving.
- React state mutations during fetch: `NTStore.strategies.unshift(…)` while a render is reading it.
- Async/sync mixing in FastAPI handlers — sync DB calls inside async endpoints starve the event loop.
- File locks for backups (`pg_try_advisory_lock`) under multi-replica deploys.

### L-3 · Data integrity & financial correctness
**Question:** can the system silently lose money or report a number that disagrees with the venue?

Cross-checks:
- Decimal vs float arithmetic in PnL calculation paths.
- Sign handling: short positions, fee deduction, funding payments, slippage.
- Rounding: every `.toFixed()` call — is the result of a financial calculation rounded for display only, or for storage?
- Aggregations: per-strategy → portfolio sum; does `Σ allocated_equity ≠ venue_total` get reported?
- Reconciliation: what if PG `live_trades` says X and venue says Y? Does the UI honestly show the discrepancy or pick a side?
- Equity-curve sampling: 5-min sampling vs daily aggregation — daily-bucket boundaries, time-zone handling.
- BTC regime computation: long_mult/short_mult applied to which slice (allocated vs free vs venue)?
- Position notional: `qty × LTP` vs `cost basis` vs `mark price` — UI uses LTP; what if LTP is stale?

### L-4 · Failure mode analysis (chaos engineering)
**Question:** what happens when X fails?

Run-through scenarios:
- PG goes down for 30 s → 5 min → 30 min.
- Redis (msgbus) goes down.
- Network partition between manager and Binance.
- Disk fills (`/backups`, `/logs`, postgres data dir).
- OOM in manager / strategy / postgres.
- Clock skew between manager and PG (NTP off).
- `last_price_ts` arrives from the future.
- pg_dump runs during a schema migration.
- Operator triggers backup, then logs out before it finishes.
- Strategy actor PID-files an old `last_heartbeat`, container restarts, dual-heartbeat race.
- Container OOM-kills mid-write to `nui_audit_log`.
- SSE consumer (browser tab) closes mid-broadcast.
- /token/refresh returns 200 OK with malformed JSON.
- Two tabs both 401 simultaneously, both trigger refresh.
- Operator changes `NAUTILUS_UI_ACCESS_TTL_S` while sessions are active.

### L-5 · Trading-specific risks
**Question:** what could cause an unintended trade, a missed kill, or a regulatory issue?

Cross-checks:
- Kill switch: armed in UI vs reflected in strategy actor → what's the e2e latency? Can a strategy place a trade in the gap?
- Force-exit: market vs limit fallback timing; what if Binance rejects the limit?
- Rate-limit headroom: `/risk/rate-utilization` reports current; do we reject locally before sending?
- Pre-trade risk checks: max-notional, max-position, max-orders/min — do they account for in-flight orders?
- Audit-trail completeness: every trade-affecting action (start/stop/pause/forceexit/modify-stop/reduce/reconcile) logged with operator id, timestamp, before/after state?
- Halt-on-drawdown semantics: does drawdown reset across strategy restarts? Per-day vs cumulative?
- Position reconciliation: SPOT vs FUTURES nuances; what if Binance shows a position the strategy doesn't know about?
- Slippage tolerance: market-order during high-vol — is there a max-slippage cap?
- Stale price gate: how stale is too stale before refusing a trade?
- Funding rate handling: paid by who, accounted where, surfaced where?

### L-6 · Frontend state, memory, reactivity
**Question:** does the SPA leak memory, render stale data, or fail under long sessions?

Cross-checks:
- Unbounded buffers: `_logBuffer`, `_componentAlerts`, `_reconAlerts`, `_signalEvents`, `_externalOrders`, `_heartbeatStale` — capped? grown forever?
- Event listener cleanup: SSE handlers on unmount, ResizeObservers, intervals from `setInterval`.
- Stale closures: `useMemo` deps that miss a dependency; `useState` reads inside callbacks.
- forceUpdate cadence: how often does the React tree re-render under SSE flood? 60 fps cap? batching?
- `NTStore` mutations from async paths racing with React reads.
- Browser tab discarded then resumed (1+ hour later): SSE reconnect, refresh-token replay, stale audit.
- localStorage growth — anything we keep adding to without bounding?
- React error-boundary recursion: if `NTStore.alerts.unshift` itself throws inside `componentDidCatch`.

### L-7 · API contract correctness
**Question:** does what the SPA expects match what the manager returns, in EVERY failure path?

Cross-checks:
- Every endpoint's contract: are all 36 documented in `nt_data.js` consistent with the manager's actual response shape?
- Idempotency: POST endpoints — can the operator hit the button twice?
- Pagination: which endpoints have `limit` but no `offset`? what happens when there's data beyond `limit`?
- Error code consistency: HTTPException vs raise → 500 by default. Is the SPA's `apiFetch` 401-handling complete?
- Streaming endpoints: SSE `/events` — heartbeat, retry, last-event-id?
- Versioning: `API_VER = "1.0"` — what if a future version breaks compat?
- CSRF on every state-changing endpoint: any GET that mutates? any POST without `Depends(require_csrf_token)`?

### L-8 · Operational resilience
**Question:** can a single operator with a normal workstation recover from any outage in <30 min, with the docs we have?

Cross-checks:
- Disaster recovery: pgBackRest restore + Parquet replay end-to-end test (already a runbook — verify code matches docs).
- Backup integrity: pg_dump + restore round-trip; SHA-256 verify; partial restore.
- Migration rollback: every `postgres/init/*.sql` has a rollback in `postgres/rollback/` — verify mappings + idempotency.
- Password rotation: `rotate_nui_password.sh` — what if PG is down? what if the smoke-test step fails midway?
- JWT secret rotation: how to do it cleanly (the doc claims it, audit the procedure).
- Manager restart: how long until SSE clients reconnect; do they miss events during the gap?
- Container upgrade: rolling vs cold-cut; backward compat between manager and strategy actors during the gap.
- Operator-facing docs: README + operator guide cover every common task? Anything implicit / tribal-knowledge?

---

## 3. Agent allocation

| Lens | Sub-agent | Type | Skills invoked |
|---|---|---|---|
| L-1 Security | `audit-security` | general-purpose | `VibeSec-Skill` keywords |
| L-2 Concurrency | `audit-concurrency` | general-purpose | `systematic-debugging` |
| L-3 Data integrity | `audit-financial` | general-purpose | `quant-finance` |
| L-4 Failure modes | `audit-chaos` | general-purpose | `systematic-debugging` |
| L-5 Trading risks | `audit-trading` | general-purpose | `nautilus-audit` (project-specific) |
| L-6 Frontend state | `audit-frontend` | frontend-developer | (built-in expertise) |
| L-7 API contracts | `audit-api` | general-purpose | — |
| L-8 Operational | `audit-ops` | general-purpose | — |

8 agents, dispatched **in parallel** so they don't see each other's findings (preserves independence). Each agent's prompt is self-contained — it gets the file paths, the lens-specific questions, the deliverable format, and a 1500-line cap. Total wallclock: ~10–15 min for the slowest agent to complete.

Each agent writes to its own findings file:
- `docs/sys_docs/_audit/L-1-security.md`
- `docs/sys_docs/_audit/L-2-concurrency.md`
- … through L-8.

After all 8 complete, **I aggregate** into `docs/sys_docs/NUI_ADVERSARIAL_AUDIT_2026-05-09.md` with:
- Cross-lens themes (a finding flagged by 2+ lenses gets escalated)
- Severity ranking (Critical / Important / Minor)
- Risk register with likelihood × impact
- Suggested follow-ups grouped into actionable INT-NNN items

---

## 4. Deliverable structure

```
docs/sys_docs/
├── NUI_ADVERSARIAL_AUDIT_PLAN.md        ← this file
├── NUI_ADVERSARIAL_AUDIT_2026-05-09.md  ← final aggregated report
└── _audit/
    ├── L-1-security.md                  (one per lens)
    ├── L-2-concurrency.md
    ├── L-3-financial.md
    ├── L-4-chaos.md
    ├── L-5-trading.md
    ├── L-6-frontend.md
    ├── L-7-api.md
    └── L-8-ops.md
```

Final report sections:
1. **Executive summary** — go/no-go for live trading; top 5 risks; estimated time-to-fix
2. **Cross-lens findings** — items where ≥2 agents independently flagged the same root cause (highest signal)
3. **Per-lens findings** — folded under each lens (preserves the agent's reasoning)
4. **Risk register** — table of `id | lens | what could break | likelihood | impact | mitigation | status`
5. **Suggested follow-up INT items** — actionable, ranked, with file:line references
6. **Architecture observations** — patterns that warrant refactoring rather than point fixes

---

## 5. Cost / time estimate

- Dispatching 8 agents in parallel; each does ~80–120 tool calls (read files + grep), cap 1500 lines markdown out
- Wallclock: ~12–18 min for the slowest agent
- Tokens: ~1.5–2.5 M total across all 8 agents (each gets the same file context, then explores from there)
- My aggregation: ~5–10 min to read 8 files + write the unified report
- Total: ~25–35 min from approval to final report

This is significantly cheaper than `/ultrareview` (which runs in the cloud and is billed separately). It's also tighter-scoped — the 8 lenses are deliberately disjoint to avoid duplicate work.

---

## 6. What this audit will NOT catch

Honest about limits, so we don't over-trust the result:

- **Live-load bugs** that only manifest under real Binance order flow. A static review can't reproduce these.
- **Browser-engine quirks** beyond Chrome 148 / Firefox 150 (the operator's stack).
- **Integration bugs across the 4 strategy containers** — strategy code is out-of-scope.
- **Bugs in NT core** (vendored, upstream).
- **Performance regressions vs a benchmark** — no baseline to compare against.
- **Code-style nits** unless they have correctness implications.
- **UI/UX taste** — out of scope; the audit is for correctness, not design.
- **External attack surface** beyond the manager API (e.g. Binance's REST endpoint).

If any of these matter, the operator should plan a separate exercise (load test, browser matrix, strategy audit, etc.).

---

## 7. Approval gates

Before I dispatch:
- [ ] Operator confirms the 8 lenses are the right cut.
- [ ] Operator confirms the 25–35 min wallclock + token cost is acceptable.
- [ ] Operator decides if any lens should be **dropped** (e.g. "skip L-3 financial, I trust those calcs") or **deepened** (e.g. "L-1 security must include a separate JWT-spec deep-read").

After dispatch but before final aggregation:
- [ ] If any agent reports a Critical finding, I **stop and surface it immediately** rather than waiting for all 8 to finish — operator may want to act before more time burns.

After aggregation:
- [ ] Operator reviews the executive summary and decides which findings convert to INT items.
- [ ] We agree which (if any) of the Criticals warrant fixes BEFORE the next operator-initiated trade or backup cycle.

---

## 8. Next step

When approved, I:

1. Create `docs/sys_docs/_audit/` directory.
2. Dispatch all 8 sub-agents in a single message (concurrent execution).
3. Watch for completion notifications; on each one, do NOT yet read the file (preserves my context).
4. After all 8 land, batch-read the 8 files into a single response window for aggregation.
5. Write `NUI_ADVERSARIAL_AUDIT_2026-05-09.md` and present the executive summary.

If you want me to drop any lens or add another, say so before the dispatch.
