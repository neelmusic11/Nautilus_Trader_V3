# FIX_LOG_P2 — Phase 2: Database Integrity & Schema (append-only)

One entry per change, appended at implementation time, never edited retroactively. A fix/DDL that lands without an entry here is a process violation → `git checkout -- .` (and, for live DDL, the documented rollback) and redo through the loop (plan → failing test → NT Core validation → fix → this entry → commit).

**LIVE-apply entries must additionally record:** the drain-check output (`pg_stat_activity`), the before/after `\d` evidence file path, and the ledger row inserted.

**Entry template:**

```
## [P2-NN.x] <title>                                    (commit <sha>)
- WHAT: <one-sentence change>
- WHERE: <file:line BEFORE> → <file:line AFTER>   (or DDL: <init/alembic file> applied to live at <ts UTC>)
- REASON: <defect resolved + why this approach>
- NT CORE: <mapped nautilus_core method/config file:line, or "custom-justified: <gap>">
- TEST: <test id that was failing and now passes> (<N>/<N> passing)
- RESTART: <how restart behavior was verified>
- DRAIN/EVIDENCE: <pg_stat_activity result + evidence path, or "n/a (CODE)">
- UNKNOWNs raised: <ids or "none">
```

---

*(no entries yet — implementation not started; plan is `PLAN_P2_DB_INTEGRITY.md`)*
