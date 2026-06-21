# Kill-switch hardening — daily-loss false-trip + autonomous close-all that never closes (2026-06-21)

## Incident that triggered this

During the universal force_exit redeploy (fleet restart), S8's autonomous daily-loss
kill-switch **falsely tripped** on `daily_loss -5.61% < -5%` and then **re-fired every
~hour** (11:27 / 12:27 / 13:27 …), each time PAUSE_ENTRIES + FORCE_EXIT-ALL fleet-wide.
The "force exit failed" Telegram flood was the close-all commands failing. Real S8 loss
was **−2.77 USDT ≈ −0.055%** of equity — the trip was spurious, and the close-all never
actually flattened anything.

Two pre-existing bugs, both exposed by the restart's reconciliation artifacts:

## Bug 1 — daily-loss metric is wrong + has no data-quality guard (the false trip + loop)

`ops/telegram-relay/pg_live_trades.py::get_pnl_today_all()`:

```python
frac = (pnl_abs / stake) if stake > 0 else 0.0          # per-trade fractional return
result[sid] = round(result.get(sid, 0.0) + frac, 6)     # SUM of per-trade returns
```

- It **sums per-trade fractional returns** (`pnl_usdt / (entry_price*qty)`), NOT a
  portfolio daily loss. The docstring even *claims* "today's realized PnL / initial
  equity" — the code does something else. Verified: `Σ(pnl/stake) = −0.0561` exactly
  matches the −5.61% trip, while `Σ(pnl_usdt) = −2.77 USDT` (−0.055% of equity).
- After a restart, reconciliation closes + many small exits each contribute a fractional
  loss → the sum easily exceeds −5% though the real loss is trivial. Path-dependent on
  trade COUNT and stake sizing — not a real risk metric.
- **No NULL/data-quality guard.** Today 9 of 15 S8 closed rows had NULL `pnl_usdt` (recon
  artifacts). The **consec-loss** sibling (`find_consec_loss_breaches`) already skips a
  strategy when >50% of recent closed rows are NULL — daily-loss does not, so it trips on
  exactly the data its sibling correctly distrusts.
- **Loop:** the spurious value persists in "today's closed trades" all day → re-trips each
  cooldown (~1h) → re-PAUSE + re-fail-FORCE_EXIT → operator alert flood.

### Fix 1
1. **Correct the metric** to the documented contract: `daily_loss_frac = Σ(pnl_usdt over
   today's REAL closed trades) / initial_equity`. Use the strategy's `initial_equity`
   (already queried by the daemon for the drawdown check). This is a true portfolio daily
   loss, count-independent.
2. **Add the data-quality guard** mirroring consec-loss: if >50% of today's closed rows
   for a strategy have NULL `pnl_usdt`, SKIP its daily-loss eval this cycle + emit the same
   operator WARN (don't trip on sparse/recon data). Only count rows with non-NULL
   `pnl_usdt` in the sum.
3. **Exclude reconciliation closes** from the real-loss sum (NULL `pnl_usdt` rows are recon
   artifacts; only genuine closes carry PnL).
4. Preserve the fraction-vs-threshold unit contract (return a fraction like −0.05; the
   2026-06-04 percent-points incident must not regress).

## Bug 2 — autonomous FORCE_EXIT never closes (legacy ingress bypass)

`ops/telegram-relay/kill_switch_daemon.py::_fire_kill_switch` →
`commands_writer.write_command_all_strategies("FORCE_EXIT", {"tradeid": "all"})`.

- This writes legacy `FORCE_EXIT` rows directly, **bypassing the canonical
  `enqueue_durable_command` ingress** (normalize verb → `force_exit`, correlation_id,
  idempotency_key, `lifecycle_state='queued'`, NOTIFY, audit). The Phase-15
  bridge/lifecycle never picks them up → `status=failed`, positions never close. Verified
  live: kill-switch FORCE_EXIT ids 11-16 all `failed`; S8's 6 positions stayed open.
- The M-CL5 fix only routed the **dashboard** Halt+Flat through the Phase-15 lifecycle; the
  **autonomous** daemon path was never migrated (it's the known "legacy bridge kill_switch
  branch cancels-not-closes" follow-up).

### Fix 2
- Route the autonomous close through the **same canonical ingress** the dashboard uses:
  `enqueue_durable_command(sid, "CLOSE_ALL", {...}, ensure_reducible=True)` per strategy
  (or the relay-side equivalent that produces canonical `force_exit` rows: normalized verb
  + correlation_id + NOTIFY). This routes to the **proven** Phase-15 force_exit lifecycle
  (just validated live on S8 BCH: submit → projection-complete → 3G-C/3G-D).
- Decide the trading-state semantics: the autonomous breaker pairs PAUSE_ENTRIES with the
  close. For the close to be accepted it needs a reduce-permitting state (REDUCING), like
  M-CL5's halt_flat. Use `ensure_reducible=True` so a HALTED/paused strategy still accepts
  the reduce-only close (the M-CL5 trusted-kwarg contract), then leave it
  paused/HALTED. Must NOT regress the R2-F1 "regular force_exit must not un-HALT" guard —
  the kwarg is the gate.
- Cross-process note: `kill_switch_daemon` runs in the **telegram-relay** container. Verify
  it can import/call `enqueue_durable_command` (it's a `nui.manager` function) OR give
  `commands_writer` a canonical mode that writes the same normalized `force_exit` +
  correlation_id + NOTIFY contract. Prefer reusing the single canonical ingress over a
  second writer (anti-drift rule 5/10).

## Loop prevention (explicit acceptance criteria)

- After Fix 1, a recon-artifact day (many NULL/small closed rows, trivial real loss) must
  **NOT** trip daily-loss. Behavioural test reproducing today's exact data shape
  (15 closed rows, 9 NULL pnl, real loss −2.77 USDT, equity ~5000) → asserts NO trip.
- After Fix 2, a real trip's FORCE_EXIT must **complete** via the Phase-15 lifecycle
  (positions flat, command `completed`), proven by the same evidence chain as the BCH
  re-prove.
- Add a guard so a single spurious metric can't re-fire indefinitely: the cooldown already
  exists; ensure the corrected metric clears once positions/data normalize.

## Immediate mitigation (before the fix deploys)

- RESUME_ENTRIES already issued fleet-wide (cmds 42-47); holds until the current cooldown
  expires (~1h). Options to guarantee no re-pause in the gap:
  - (a) Deploy the fix (rebuild + restart `nt-v3-telegram-relay`) within the window — the
    corrected metric won't trip. PREFERRED.
  - (b) Temporary env disarm of ONLY the daily-loss check (`KILL_DAILY_LOSS=-10.0` =
    −1000%, can't trip) + relay restart; consec-loss + drawdown stay armed. Reversible
    stop-gap if the proper fix needs longer than the cooldown.

## Discipline

- Safety-critical → full §1 2×2 (delegated R1+R2 adversarial + human checkpoint).
- NT-V3-only (telegram-relay). Behavioural tests for both fixes (reproduce today's data).
- Deploy ceremony (ORDER MATTERS):
  1. Rebuild `nt-v3-telegram-relay` image from the merged code.
  2. **REMOVE the `KILL_DAILY_LOSS: "-0.999"` env stop-gap from `docker-compose.yml`**
     (R1 audit F2) — otherwise the CORRECTED breaker ships DISARMED and a real −5% day
     goes uncaught. This is the single most important deploy step: the stop-gap and the
     fix are mutually exclusive.
  3. Recreate the relay; verify the daemon logs `daily_loss=-5%` (armed, NOT −100%).
  4. Verify no false trip on the current recon-artifact data + that a real −5% still
     trips (covered by tests; confirm live the daemon does not re-fire).
- Cross-repo: Bug 2 needs the NS `strategies/shared/command_lifecycle.py` (reads
  `payload['ensure_reducible']`) deployed alongside — it is bind-mounted into the strategy
  containers from the NS checkout, so it rides the existing live mount (already present).

## Follow-ups (separate)

- Why are 9/15 S8 closed rows NULL `pnl_usdt`? The recon/close path isn't writing PnL on
  reconciliation closes — a data-quality fix in the bridge/close path (the kill-switch
  WARN has been flagging this for the whole incident). Tracked, not in this PR.
