# ✅ RESOLVED 2026-06-11 — manager rebuilds + boots healthy; S2 deployed

> Fix applied: the 4 genuinely-bare `from dsn import` sites in `nui/manager/`
> (`pg_endpoints.py` ×2, `pg_trades.py`, `upnl_stream.py`) now use the codebase's
> tolerant pattern `try: from nui.manager.dsn import … except ImportError: from dsn
> import …` (matching `db.py`; the 3 `nui/sdk/` sites were already tolerant).
> `docker compose build manager` now boots HEALTHY (`Application startup complete`,
> head-check `DB head matches expected: 002_drop_dead_tables`). Plan-14 S2 applied
> to live: 87→79 tables, alembic `002`. Re-Arm §A3 image-rebuild axis unblocked.

---

# FINDING (CRITICAL) — the manager image cannot currently be rebuilt from the repo

> Surfaced 2026-06-11 during Plan 14 / S2 (drop-dead-tables). Exposed by rebuilding
> `nt-v3-manager` to bake Alembic migration 002. The drop itself worked; the
> **rebuilt manager image crash-loops on a pre-existing import bug**, so S2's live
> apply was rolled back. This is **not** caused by 002 — it blocks ANY manager
> redeploy, including **Re-Arm §A3 ("rebuild images from pinned bases")**.

## Symptom
Recreating the manager from a fresh `docker compose build manager`:
```
File "/app/nui/manager/pg_endpoints.py", line 300, in _init_pg_conn
    from dsn import resolve_dsn_or_none  # AUD-025 canonical resolver
ModuleNotFoundError: No module named 'dsn'
→ Application startup failed. Exiting.   (container: restarting/unhealthy loop)
```
The Alembic head-check itself PASSED (`[alembic] DB head matches expected:
002_drop_dead_tables`) — so the migration/deploy mechanics are sound; the failure
is an unrelated app-import regression.

## Root cause
`nui/manager/pg_endpoints.py:300` does a **bare** `from dsn import
resolve_dsn_or_none`. That only resolves if the directory containing `dsn.py`
(i.e. `nui/sdk/`) is on `sys.path` as a top-level location. The current
`nui/manager/Dockerfile` sets `ENV PYTHONPATH=/app` and `COPY nui /app/nui`, so the
module is importable only as `nui.sdk.dsn` — bare `dsn` is NOT found. The
**currently-running** manager image (built weeks ago) predates this mismatch (older
Dockerfile/layout had the sdk dir on path), so it runs fine — but it **cannot be
reproduced** from today's repo. The repo is in an un-rebuildable state for the
manager.

## Impact
- **Blocks Plan-14 S2 live apply:** deploying Alembic 002 requires the manager to
  know revision 002, which requires a rebuild — currently impossible.
- **Blocks Re-Arm (M6):** §A3 rebuilds all images from pinned bases. The manager
  would fail to boot exactly as above. **This is a Re-Arm prerequisite**, on par
  with the Plan-13 init-replay finding.
- Latent: any manager security-patch / dependency bump that forces a rebuild is
  currently a self-inflicted outage.

## What was proven (so it's not lost)
Migration `002_drop_dead_tables` is **correct and proven on BOTH staging and live**:
- staging: upgrade dropped all 8, downgrade recreated all 8 + the FK.
- live: `alembic upgrade head` dropped 8 (87→79, stamped 002, head-check passed);
  `alembic downgrade 001_baseline` recreated all 8 (back to 87, stamped 001).
So the table-drop work is done and reversible — it is held in the repo, pending a
rebuildable manager.

## Fix (next work item, its own small PR + audit)
Make `dsn` importable consistently. Options (pick one, audit for ALL bare-`dsn`
import sites — grep `from dsn import` / `import dsn`):
1. Change `pg_endpoints.py:300` (and any siblings) to `from nui.sdk.dsn import …`
   (canonical package path). Lowest-risk; matches `PYTHONPATH=/app`.
2. OR add `/app/nui/sdk` to `PYTHONPATH` in the Dockerfile (keeps bare imports
   working but perpetuates the flat-layout anti-pattern).
**Acceptance:** a fresh `docker compose build manager` + force-recreate boots
healthy AND a grep proves no remaining bare `dsn` import. THEN Plan-14 S2 (apply
002) can proceed, and Re-Arm is unblocked on this axis.

## Current state (post-rollback, verified)
Platform fully restored: 12/12 services healthy, manager on the pre-S2 working
image, live DB = 87 tables, alembic `001_baseline`, `schema_migrations` = 38 (the
S0 truthful ledger fix is preserved). No data lost. Rollback image kept:
`nt-v3-manager:pre-s2-rollback` == `:latest`.
