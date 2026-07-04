# T-P1-05 — Least-privilege audit evidence (PG role grants + secret-mount matrix)

**Date:** 2026-07-04 · **Scope:** AUDIT LIMB ONLY (Q3-approved read-only capture).
**Access:** `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading` (read-only SELECTs; no ALTER/GRANT/REVOKE). Container up 47h, healthy.
**Machine snapshot:** [`captured_grants.yaml`](captured_grants.yaml) (regenerate: `scripts/dump-pg-grants.sh`). **Sanctioned baseline / drift gate:** [`expected_grants.yaml`](expected_grants.yaml). **Test:** `tests/test_p1_least_privilege.py`.

> **Remediation is NOT in this ticket.** The role-separation fix (below) is a Wave 5 live item on its own drain-checked, coordinated-restart window (service DSN secrets change per service; must not collide with the concurrent G0-canary DB activity). This ticket captures evidence + installs a drift gate only.

## Headline finding (HIGH) — TP105-F1

`nt_trading_ops`, **the role every platform service's DSN connects as, is a SUPERUSER**:

```
rolname        | super | createrole | createdb | replication | bypassrls | login
nt_trading_ops |   t   |     t      |    t     |      t      |     t     |   t
```

Grant tweaks are meaningless against a superuser — a compromised manager / telegram-relay / health-monitor process holds full-cluster authority (read/write/DDL/replication/RLS-bypass over every table). This is the real least-privilege gap; the per-table grant matrix below is moot until the service role is de-privileged.

## The 7 non-system roles (live)

| Role | Super | Login | public grants (count) | role timeouts |
|---|---|---|---|---|
| `nt_trading_ops` | **YES** | yes | SELECT/INSERT 39, UPDATE/DELETE/TRUNCATE/TRIGGER/REFERENCES 38 | statement 60s, lock 5s |
| `postgres` | yes | yes | 2 tables (7 privs) | — |
| `strategy_user` | no | yes | SELECT/INSERT 39, UPDATE 37 | **none (see TP105-F2)** |
| `trading_ops_writer` | no | **no-login** | SELECT 17, INSERT 16, UPDATE 15 | — |
| `marketdata_reader` | no | no-login | SELECT 39 | — |
| `marketdata_writer` | no | no-login | SELECT/INSERT 5 | — |
| `backup_user` | no | yes | SELECT 1 (+ `pg_read_all_data` role) | statement 30min, lock 120s |

**TP105-F3 (LOW):** the scoped no-login writer roles (`trading_ops_writer`, `marketdata_reader/writer`) already exist with sensible narrow grants but are **UNUSED** — no service DSN resolves to them; everything connects as the superuser. The least-privilege scaffolding is present; only the repoint is missing. Role memberships: `backup_user → pg_read_all_data` only (no service role inherits superuser via membership — it's a direct attribute).

## Q3 closed (MEDIUM) — TP105-F2: `strategy_user` idle-in-transaction timeout

`strategy_user` has **no per-role settings at all** (`pg_db_role_setting` empty for it) → it inherits the cluster default `idle_in_transaction_session_timeout = 5min`. Init `00_cluster_config.sql:57-63` intends `60s`, but the `ALTER ROLE strategy_user SET …` is `IF EXISTS`-guarded and `strategy_user` is created **out-of-band after** init runs (`00_cluster_config.sql:72` note), so the ALTER is silently skipped. Net: strategy connections can idle-in-transaction 5× longer than intended before PG reaps them.

## Secret-mount matrix (compose-parse, no daemon)

Verified by `tests/test_p1_least_privilege.py` (shares the `test_p1_trust_boundaries.py` fixture): no `binance_*` secret is mounted on any platform (non-trading) service — `binance_*` secrets appear only in `strategies.d/*` overlays; the `scheduler` service mounts exactly its 2 declared secrets. This backstops the "a Binance key on a non-trading service is pure attack surface" invariant (P1-02 U3) from the credential-scope angle.

## Reproduction (read-only)

```
scripts/dump-pg-grants.sh > docs/sys_docs/_evidence/2026-07/captured_grants.yaml
```
The capture records the actual `{table -> [privileges]}` set per role (not aggregate counts), so a same-count table swap (REVOKE SELECT on tableA, GRANT SELECT on secret tableB) cannot evade the gate. Role names are bound as psql variables (`:'r'`), not string-interpolated.

**This is a RECONCILIATION gate, not an automatic live-drift detector.** Nothing re-runs the capture in CI; `test_p1_least_privilege.py` compares the two committed files (`captured_grants.yaml` vs `expected_grants.yaml`) and catches a human editing one without the other. To catch LIVE drift you must re-run the script above and commit the result — do so after any grant change; the reconciliation then flips the test red until `expected_grants.yaml` is updated on purpose.
