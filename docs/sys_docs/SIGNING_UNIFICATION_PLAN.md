# Binance Signing Unification — `[3.1.17]` Plan

**Status**: DESIGN — scheduled for `[3.1.17]` post-`[3.1.16]` gate-closure.
**Authored**: 2026-05-04 after the API-key rotation incident exposed two parallel signing paths failing independently for the same root cause.
**Goal**: Retire `strategies/shared/signing.py` and route all Binance HTTP signing through NT-core's `BinanceHttpClient`.

---

## 1. Problem statement

Today the system has **two parallel signing surfaces** that load from the same secret files but execute through separate code paths:

| Path | Code | Used by |
|---|---|---|
| 1 | `nautilus_trader/adapters/binance/http/client.py` (vendored upstream) | Order submit, fill reports, position status, account state, WebSocket user data |
| 2 | `strategies/shared/signing.py` (our helper) | NUI manager REST endpoints, `position_recovery.discover()`, `futures_risk.configure()`, ad-hoc REST helpers |

Both auto-detect HMAC vs RSA vs Ed25519. Both load `/run/secrets/binance_api_key` and `/run/secrets/binance_api_secret` at boot. But they're separate code, so a single root cause manifests as two distinct failure modes.

### The incident that exposed this (2026-05-04)

When the operator placed an Ed25519 **public** key into the secret file slot for the **private** key:

- **Path 1**: `is_ed25519_private_key()` returned True (the public key passes the OID check), so NT-core extracted the last 32 bytes as a "seed" and signed with garbage. Binance returned `-2015 "Invalid API-key, IP, or permissions for action."` because the signature didn't match the registered public key. **Silent miscompare** — no exception, just bad signatures.
- **Path 2**: `signing.py:_ed25519_signature()` called `cryptography.hazmat.primitives.serialization.load_pem_private_key()` which is stricter — it raised `ValueError: "Valid PEM but no BEGIN/END delimiters for a private key found"`. **Local exception** caught upstream, no signed call made.

Same root cause, two different debugging trails. Took multiple iterations to converge on "you uploaded the public key by mistake."

A single signing surface would have produced ONE failure signature, identical across all callers, immediately diagnosable.

---

## 2. Target architecture

```
┌────────────────────────────────────────────────────────────────┐
│                    STRATEGY PROCESS                             │
│                                                                 │
│   run.py main():                                                │
│     1. _read_secrets()  →  api_key, api_secret                  │
│                                                                 │
│     2. http_client = get_cached_binance_http_client(            │
│           clock, account_type, api_key, api_secret, env, ...   │
│        )                                                        │
│        # @lru_cache(1) — returns the SAME instance from any    │
│        # call site with the same args                          │
│                                                                 │
│     3. # Pre-boot Path-2 use of the same client:               │
│        universe = await position_recovery.discover(             │
│            http_client, strategy_id, base_url                   │
│        )                                                        │
│        await futures_risk.configure(                            │
│            http_client, futures_leverages, ...                 │
│        )                                                        │
│                                                                 │
│     4. node = TradingNode(config_with_exec_clients)             │
│        node.build()                                             │
│        # internally calls BinanceLiveExecClientFactory.create() │
│        # which calls get_cached_binance_http_client(...) with   │
│        # the same args → cache hit → SAME instance returned     │
│                                                                 │
│     5. node.run()                                               │
└────────────────────────────────────────────────────────────────┘
```

**Why the cache works**: NT-core's `nautilus_trader.adapters.binance.factories.get_cached_binance_http_client` is decorated `@lru_cache(1)`. The first caller instantiates; subsequent callers (with identical args) get the same object. Since we control the args (one strategy = one set of credentials = one account_type = one environment), we get a singleton automatically.

### Manager process — separate-container boundary

The NUI manager lives in a different container without `nautilus_trader` installed. Two unification options:

| | **Option A: RPC delegation** | **Option B: thin per-process helper** |
|---|---|---|
| Approach | Manager sends signed-request needs to a strategy via the existing pg_notify command bus; strategy uses its NT-core client to sign + send; result returned via pg_notify channel | Keep a small dedicated signer helper in the manager container only — same primitives as NT-core but separate codebase |
| Effort | ~3 days (extend command bus, add new command type, update SDK) | ~1 day (extract minimal `sign_request()` from `signing.py`, drop everything else) |
| Result | True single-signing-surface across the whole system | Two surfaces, but one is tiny + manager-scoped |
| Recommendation | Right end-state | Acceptable interim |

The strategy-process unification (step 1–5 above) is the load-bearing change. Manager unification is independent and can ship later.

---

## 3. Scope of files affected

### To be deleted

| File | LOC | Reason |
|---|---|---|
| `strategies/shared/signing.py` | ~150 | Replaced by NT-core's `BinanceHttpClient.sign_request()` |
| `nui/sdk/venue_binance.py` | ~50 | Only used inside strategies; replaced by NT-core's client |

### To be rewritten (smaller, no signing logic)

| File | Current behavior | Post-`[3.1.17]` behavior |
|---|---|---|
| `strategies/shared/position_recovery.py` | Builds a signed REST URL via `signing.py`, calls Binance directly with `urllib.request` | Accepts `http_client: BinanceHttpClient` parameter; calls `await http_client.sign_request("GET", "/fapi/v2/positionRisk", payload={...})` |
| `strategies/shared/futures_risk.py` | Same pattern with `signing.py` | Same — accept `http_client`, delegate signing |

### To be modified

| File | Change |
|---|---|
| `strategies/run.py` | After `_read_secrets()`, call `get_cached_binance_http_client()` once. Pass the resulting client into `position_recovery.discover()` and `futures_risk.configure()`. `node.build()` reuses the same cached client transparently. |
| `nui/manager/...` | Option A: define new pg_notify command `sign_and_call_binance(method, path, params)`; Option B: small dedicated helper in `nui/manager/signing.py` (manager-scoped). |

---

## 4. Migration plan (4 stages, each independently shippable)

### Stage 1 — Strategy-process: replace `position_recovery.py` (low-risk canary)

- Add `http_client` parameter to `discover_open_futures_symbols()`, default to None
- If `http_client` provided, use it; if None, fall back to current `signing.py` path
- Update `run.py` to pass the cached client when account is futures
- Verify on at-v11-ho first (the only futures strategy with active boot-time discovery)
- Effort: ~4h. Reversible: revert the call-site change, keep both paths.

### Stage 2 — Strategy-process: replace `futures_risk.py`

- Same dual-path pattern: accept `http_client`, fall back if None
- Update at-v11-ho strategy boot to pass the cached client
- Verify dynamic per-symbol leverage adjustment still works (`set_symbol_leverage()` on a live position)
- Effort: ~3h.

### Stage 3 — Strategy-process: delete `signing.py` + `venue_binance.py`

- Remove the fallback paths from Stages 1+2
- Delete `strategies/shared/signing.py`
- Delete `nui/sdk/venue_binance.py`
- Run full test suite + canary deploy (one strategy first, then fleet)
- Effort: ~4h. Reversible: git revert on the deletion commit.

### Stage 4 — Manager-process unification (Option A or B)

- Decide A vs B based on user feedback during 1–3
- A: extend command bus + SDK
- B: minimal `nui/manager/signing.py`
- Effort: A ≈ 3 days; B ≈ 1 day.

---

## 5. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `BinanceHttpClient` rate-limit ledger conflicts when shared between Path-2 helpers and NT-core's order/fill traffic | Low | Low | NT-core's client has built-in token-bucket per endpoint (`ratelimiter_quotas` at factory creation). Path-2 helpers add a few extra requests per boot — well under quota. Verify during Stage 1 canary. |
| Stage-1 fallback path (signing.py kept) keeps the bug-class alive longer | Certain | Low | The fallback is short-lived (Stage 1+2 only). Stage 3 deletes it. The dual-path window is the cost of a reversible canary; acceptable. |
| `get_cached_binance_http_client`'s lru_cache key includes `clock` (a LiveClock instance) — different LiveClock instances produce different cache entries | Low | Medium | Strategy process uses one LiveClock for the whole TradingNode. Verify by adding an assertion that the client returned to `run.py` is `is`-identical to the one inside `node._exec_engine._clients["BINANCE"]._client`. |
| NT-core's `sign_request()` is async but our helpers are sync | Certain | Low | All call sites are async-context (strategy actors, async startup hooks). If a sync caller exists, wrap with `asyncio.run_coroutine_threadsafe()` or hoist it. |
| Manager-process unification (Stage 4) blocks on operator decision A vs B | Certain | Low | Stage 4 is independent — Stages 1–3 ship first and deliver most of the value (strategy-process is where the sensitive trading signing happens). Stage 4 timeline can slip without holding back the rest. |
| Future NT-core upgrades change `BinanceHttpClient` signature | Medium | Medium | Pin the NT-core version we vendor; bump deliberately + run our integration tests on each upgrade. Already standard practice. |

---

## 6. Test strategy

### Unit tests (per file)

- `position_recovery.py`: mock `BinanceHttpClient` with a fake `sign_request()` that records calls. Verify the path, method, and signed-params match Binance's expected REST shape.
- `futures_risk.py`: same — mock client, verify leverage/margin POST calls.
- `run.py`: mock the factory, verify `get_cached_binance_http_client()` is called once with the right args, and the returned client is threaded to all consumers.

### Integration tests (in container)

- Boot ns4dca-ctl with the new code, verify it can sign + call `demo-api.binance.com/api/v3/account` (already verified manually today as the smoke test for the API-key fix).
- Boot at-v11-ho with the new code, verify futures-side flows: `discover_open_futures_symbols()` returns the live universe and `configure()` sets a per-symbol leverage successfully.
- Verify the same `BinanceHttpClient` instance is shared between Path-2 calls and NT-core (via `is` identity check in a debug log line).

### Regression tests

- Existing test suite (NT-V3 188+1 xfail; Strategies 10+2 skipped) must stay green.
- Add a new test: `tests/test_signing_unification.py` that asserts no caller of `strategies/shared/signing.py` exists in the strategies repo (grep-style). Once Stage 3 ships, this test alone proves the unification is complete and prevents regression.

---

## 7. Adversarial audit checklist (before implementation)

Before writing code, run these questions through the audit lens:

1. **What if a strategy needs a signed call BEFORE `get_cached_binance_http_client()` runs?** None do today. If one shows up, the call site must move into `run.py:main()` between steps 1 and 4.
2. **What if two strategies in the same process need DIFFERENT credentials?** Today: not supported. Each strategy process has one credential set. If multi-credential ever ships, the cache is keyed by api_key prefix already, so the cache returns different clients automatically — but the multi-credential flow needs its own design.
3. **What if NT-core's signing changes between vendor versions?** The Path-2 callers use the same primitives via `http_client.sign_request()` — they don't reach into the lower-level `_get_sign()` directly. Vendor bumps are caught by the integration test.
4. **What if the manager process needs to call Binance during a strategy outage?** Option A (RPC delegation) fails closed — manager can't sign without a strategy alive. Option B (manager-side helper) keeps manager independent. Trade-off acknowledged; pick A only if all strategy-routed calls are non-essential during outage windows.
5. **What if rate-limit headers from NT-core's path conflict with Path-2 calls?** Path-2 calls use the same `ratelimiter_keys` mechanism. NT-core respects them. Verify under load in Stage 1 canary.
6. **What about credential rotation?** Currently requires container restart (Docker secrets aren't hot-reloaded). Unification doesn't change that. A separate "hot rotation" feature is out of scope for this work.

---

## 8. Effort + scheduling

| Stage | Description | Effort | Calendar |
|---|---|---|---|
| Audit | This doc + adversarial review with operator | 0.5 days (today, this doc) | done |
| Stage 1 | `position_recovery.py` migration | ~4h | post-`[3.1.16]` (week of 2026-05-12) |
| Stage 2 | `futures_risk.py` migration | ~3h | same week |
| Stage 3 | Delete `signing.py` + `venue_binance.py` | ~4h + canary verification | week of 2026-05-19 |
| Stage 4A | Manager RPC delegation (if chosen) | ~3 days | 2026-05-26 → 2026-06-02 |
| Stage 4B | Manager-side helper (if chosen) | ~1 day | could ship same week as Stage 3 |

**Critical-path total**: ~1.5 days for Stages 1–3 (strategy-process unification, the load-bearing piece). Stage 4 timeline depends on A vs B decision.

---

## 9. Acceptance criteria for `[3.1.17]`

After Stage 3 ships:
- [ ] `strategies/shared/signing.py` does not exist in the repo
- [ ] `nui/sdk/venue_binance.py` does not exist in the repo
- [ ] `position_recovery.py` and `futures_risk.py` are smaller than today (signing logic removed)
- [ ] `run.py` calls `get_cached_binance_http_client()` exactly once before `node.build()`
- [ ] All existing tests pass (no regressions)
- [ ] New test `test_signing_unification.py` passes (asserts no `signing.py` references)
- [ ] Boot smoke on all 4 fleet strategies: zero auth errors, zero signing exceptions
- [ ] One restart cycle observed clean (validates the new code under real Binance traffic)

After Stage 4 ships (whichever variant):
- [ ] Either no manager-side signing code exists (Option A), or the manager-only helper is < 50 LOC and explicitly scoped (Option B)
- [ ] Manager's existing Binance-touching endpoints continue to work end-to-end

---

## 10. Cross-references

- `CHANGELOG.md` `[3.1.16]` DRAFT — auth incident summary that motivated this plan
- `WS3_OPTION_E_PLAN.md` §0.3.1 (item 5) — bridge↔canonical reconciliation, same NT-core-aligned philosophy
- `nautilus_trader/adapters/binance/factories.py:69-110` — `get_cached_binance_http_client` definition
- `nautilus_trader/adapters/binance/http/client.py:165-192` — `_get_sign` + `sign_request`
- `nautilus_trader/adapters/binance/common/credentials.py:28-55` — `is_ed25519_private_key` auto-detect
- `strategies/shared/signing.py` — current Path 2 (to be retired)
