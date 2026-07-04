# FIX_LOG_P1 — Phase 1: Security & Secrets (append-only)

One entry per change, appended at implementation time, never edited retroactively. A fix that lands in code without an entry here is a process violation → `git checkout -- .` and redo through the loop (plan → failing test → NT Core validation → fix → this entry → commit).

**Entry template:**

```
## [P1-NN.x] <title>                                    (commit <sha>)
- WHAT: <one-sentence change>
- WHERE: <file:line BEFORE> → <file:line AFTER>
- REASON: <defect resolved + why this approach>
- NT CORE: <mapped nautilus_core method/config file:line, or "custom-justified: <gap>">
- TEST: <test id that was failing and now passes> (<N>/<N> passing)
- RESTART: <how restart behavior was verified>
- UNKNOWNs raised: <ids or "none">
```

---

## [T-P1-04] phantom NS dsn.py mirror — document no-mirror-by-design + guard  (commit: pending)

- WHAT: closed Discovery UNKNOWN U1 (NS DSN resolution path) with a live artifact, rewrote the misleading `sync_dsn_resolver.sh` comment, and added an NS gate asserting no `dsn.py` mirror can be introduced.
- WHERE: NT-V3 `scripts/sync_dsn_resolver.sh:17-19` — old comment claimed an NS-side mirror `strategies/shared/dsn.py` "synced manually at NS commit time" → rewritten to state NS has NO mirror by design (single canonical copy via bind-mounted `/app/sdk/dsn.py`). NEW NS `tests/test_no_dsn_mirror.py` (2 tests: documented-mirror-path absent + no `dsn.py` anywhere in NS).
- REASON: the stale comment misleads a maintainer into hand-creating an unsynced copy that would shadow `/app/sdk` on the container PYTHONPATH (un-CI'd credential-drift surface). Verified: no `dsn.py` exists anywhere in NS; NS imports `from sdk.dsn import ...` (`_binance_error_classifier.py:189`, `circuit_breaker.py:276`).
- NT CORE: custom-justified (platform DSN resolver + container bind-mount topology; not an NT-core concern).
- TEST: NS `test_no_dsn_mirror.py` 2/2; NT-V3 `test_dsn_resolver_drift.py` still 6/6 (comment edit is outside the SHA256-gated dsn.py set).
- RESTART: n/a (no runtime code change; NS is `.py` test only, NT-V3 is a shell comment).
- U1 EVIDENCE: `docker exec nt-v3-s8-elliotv5ho-5m python -c "import sdk.dsn, inspect; print(inspect.getsourcefile(sdk.dsn))"` → `/app/sdk/dsn.py`; `strategies/shared/dsn.py` absent in-container. Captured: `docs/sys_docs/_forensics/2026-07-04/t-p1-04-dsn-mirror/u1_runtime_confirm.txt`.
- UNKNOWNs raised: none (U1 CLOSED).

## [T-P1-02] composed-system threat model + compose-invariant tests  (commit: pending)

- WHAT: authored `docs/sys_docs/THREAT_MODEL_v2.md` (4 sections) and added `tests/test_p1_trust_boundaries.py` freezing 5 compose trust-boundary invariants, each fail-first against a mutated fixture copy.
- WHERE: NEW `docs/sys_docs/THREAT_MODEL_v2.md` (trust matrix / key scope / rate-limit abuse / fund-movement). NEW `tests/test_p1_trust_boundaries.py` — invariants: `docker-socket-proxy EXEC=0`; `backup-net internal:true`; backup-net members == {backup-socket-proxy, backup-scheduler}; no `binance*` secret on manager/telegram-relay/health-monitor (closes U3); instrument-provider `restart: unless-stopped`.
- REASON: mission requires a composed threat model (none existed) and nothing prevented a future compose edit from silently widening a proxy scope / mounting a Binance key on a non-trading service. Each checker returns a violation string; a paired `test_checker_catches_mutation` proves it's load-bearing (per feedback_test_gates_must_be_behavioral). NOTE: `docker-socket-proxy` EXEC=0 (general proxy) but `backup-socket-proxy` EXEC=1 by design (pg_dump) — the invariant targets the general proxy only. Instrument-provider restart already present (FINAL amendment) → verify-and-freeze, NO compose edit.
- NT CORE: custom-justified (deployment topology). Quota cite verified live: `nautilus_core/.../binance/factories.py:130-146` (spot 6000/min, futures 2400/min).
- TEST: `test_p1_trust_boundaries.py` 12/12 (5 real-holds + 5 mutation-caught + 1 completeness guard + 1 shrink-direction fail-first).
- RESTART: n/a (test + doc only; no compose change).
- AUDIT: R1 delegated → 0 CRIT / 0 HIGH / 3 LOW, all applied (EXEC deny-set normalization; shrink-direction membership fail-first; doc cite tightened to server.py:67,121-134). Merge-ready per §1 (zero CRIT/HIGH).
- UNKNOWNs raised: none (U3 CLOSED — no Binance secret on the 3 non-trading services).
