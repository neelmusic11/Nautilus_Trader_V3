# DEPLOY-B (dashboard I-3/I-4/I-5) — executed + verified 2026-07-02

## Deployed
- PR #103 MERGED to main `c4b0f3d`; b007 live checkout reconciled (0-behind).
- Manager image REBUILT (Dockerfile Stage-1 frontend-builder recompiled dist from the reconciled
  jsx) → `nt-v3-manager:latest` (`cff6288`); rollback `nt-v3-manager:pre-i345-deploy-rollback`
  (`4a3c06e1b115`). Container recreated → healthy.

## Playwright visual verification (screens in /home/neelesh/tmp/screenshots/deploy-b-i345/dashboard-verify/)
- 001_login.png — v3 console login (note "Session · 15 min / 30 d" = the TTL I-5 addresses).
- 002_dashboard_post_login.png — full Portfolio renders CLEAN on the new dist: ALL SYSTEMS 10/10,
  all 6 strategies Running, S8 reconnected + trading (2 fresh positions LA/ZRO). No regression.
- 003_logs_reports.png — Logs & Reports (Live logs) renders. The "Failed entries" safety-order
  panel only populates when denied entries/safety orders exist; the freshly-recovered fleet has
  none, so the split is not visually populated right now.
- Console: only the benign PRE-login 401s (/strategies → /token/refresh before auth). Post-login clean.

## Code-level end-to-end confirmation (deployed backend + frontend)
- **I-3** forceExit neutral-404 toast: `static/v3/data/nt_data.js:1140-1167` — 404-after-close →
  NEUTRAL "verify in Positions" prompt (fixes the GRASS false-failure), "makes no false
  success/failure claim".
- **I-4** safety-order split: `routers/reports.py:362-372` — `is_safety = order_type.upper()
  .startswith("STOP")` (H1 gap documented: a denied MARKET reduce-only isn't caught — follow-up);
  dist carries the "⚠ SAFETY ORDER" badge + is_safety render (grep: SAFETY ORDER x1, is_safety x6).
- **I-5** CSRF-403 refresh+replay: `nt_data.js:411-430` — a CSRF 403 is treated like a 401
  (refresh re-mints the cookie + replay ONCE; refresh-fail → login overlay, R1/M2).

## Note
The three UX behaviors are data/error-state-triggered (I-3 needs a force_exit 404; I-4 needs a
denied safety order; I-5 needs a stale 15-min session), so full VISUAL triggering wasn't staged
(would need destructive/timed setup). Verified: dashboard renders clean on the new build + all
three fixes present in the deployed backend and frontend.
