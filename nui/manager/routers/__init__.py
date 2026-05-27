"""APIRouter modules carved out of nui/manager/manager.py.

Per redesign plan §4.4.1 (A3.T1, AUD-002 carve, LD-5).  Routers are
added one at a time, in sequence:

    auth → admin → sse → system → strategies → trades

Each router is a single ≤30-endpoint module.  manager.py shrinks from
5,327 LoC to ≤800 LoC of lifespan + SSE wiring + ``app.include_router()``
calls by the end of the carve sequence.

Module-scope globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`,
`_redis_revoke`) remain in manager.py and are accessed by routers via
late module-attribute lookup (``from nui.manager import manager as _mgr;
_mgr._redis_revoke``).  Direct ``from manager import _redis_revoke``
would freeze the initial ``None`` value at module load (lifespan
reassigns it).  Static helpers (``_require_authed``,
``_write_audit_log_standalone``, ``log``, constants) can be direct-
imported safely.

Routers are registered in manager.py via ``app.include_router()``
called AT THE BOTTOM of manager.py — after all module-level symbols
are defined — so circular import between manager.py and routers/X.py
resolves correctly.
"""
