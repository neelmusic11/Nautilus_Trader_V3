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

*(no entries yet — implementation not started; plan is `PLAN_P1_SECURITY_SECRETS.md`)*
