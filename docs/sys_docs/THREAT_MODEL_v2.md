# THREAT_MODEL_v2 — composed-system trust boundaries (NT-V3)

**Scope:** the docker-compose platform services (`docker-compose.yml`) plus the
bind-mounted strategy containers attached via overlays. **Enforcement:** the
invariants this model depends on are frozen by
`tests/test_p1_trust_boundaries.py` (each fails-first against a mutated compose
copy). **Standing fact:** the fleet is 100% `--demo` today; the fund-movement
sections arm on the first `--live` flip (see P1-01).

Verified against `docker-compose.yml` @ 2026-07-04. Line cites are indicative;
the test is the authority.

---

## (a) Inter-container trust matrix

Three networks (`docker-compose.yml:31-46`):

| Network | `internal` | Members | Purpose |
|---|---|---|---|
| `nautilus-net` | no | postgres, redis, manager, telegram-relay, health-monitor, binance-data-updater, instrument-provider, docker-socket-proxy, backup-scheduler | main service zone |
| `strategy-net` | no (external) | manager only | manager ↔ live strategy containers (attached via overlays) |
| `backup-net` | **yes** | backup-socket-proxy, backup-scheduler | isolates the `EXEC=1` backup proxy from all egress |

Reachability consequences:
- **postgres / redis** sit on `nautilus-net` only — never on `strategy-net`, so a
  compromised strategy container cannot reach PG/Redis directly; it transits the
  manager API. (Strategies get their own PG DSN via bind-mounted secret, a
  separate surface — see §(d).)
- **manager** is the only service bridging to `strategy-net` — the single control
  plane to the fleet. Its blast radius is the subject of §(d).
- **backup-socket-proxy** is on `backup-net` **only** (internal) — it has the
  dangerous `EXEC=1` capability but no route to the internet or to
  `nautilus-net`. Only `backup-scheduler` (which bridges both nets) can invoke it.
- **Invariant frozen:** `backup-net internal: true`; membership is exactly
  {backup-socket-proxy, backup-scheduler}. Widening either (e.g. attaching the
  manager to `backup-net`) is caught by the test.

### Socket proxies — asymmetric by design

| Proxy | net | `EXEC` | `POST` | lifecycle | rationale |
|---|---|---|---|---|---|
| `docker-socket-proxy` | nautilus-net | **0** | 1 | `ALLOW_RESTARTS/START/STOP=1` | health-monitor / manager restart-stop containers; **never exec** |
| `backup-socket-proxy` | backup-net (internal) | **1** | 1 | — | `pg-backup.sh` runs `docker exec … pg_dump`; contained on the internal net |

**Invariant frozen:** `docker-socket-proxy EXEC=0`. A compose edit flipping it to
1 would grant the general proxy shell-exec into any container — caught by the test.

---

## (b) Key scope (imports P1-01 evidence)

- **No `binance_*` secret is mounted on `manager`, `telegram-relay`, or
  `health-monitor`** — verified and frozen by the invariant test (closes
  discovery UNKNOWN U3). These services hold operator/notification duties and
  never place orders; a Binance key on them would be pure attack surface.
- Binance keys (`binance_demo_*` / `binance_live_*`, defined top-level in
  `docker-compose.yml`) are mounted only on the trading strategy containers
  (via overlays), not on any platform service in the base compose.
- **Key capability** (withdraw-enabled? IP-restricted?) is the subject of P1-01
  (gate Q1) — until that gate closes, the withdraw path in §(d) is treated as
  *unknown-open* on `--live`. On `--demo` it is inert.

---

## (c) Rate-limit abuse & availability SPOFs

- **Instrument-provider sidecar SPOF** (`ops/instrument_provider/server.py:67,121-134`):
  a single container serves the fleet's instrument metadata from an in-memory
  cache refreshed from Binance `/exchangeInfo` every `REFRESH_INTERVAL_S`
  (3600s). It froze the fleet twice historically (Phase 0 §8 R8). Mitigation
  frozen here: **`instrument-provider restart: unless-stopped`** (invariant
  test) so a crash self-heals; the cache-age field lets consumers detect
  staleness. (Multi-instance/HA is out of scope for this ticket.)
- **Adapter rate quotas** (`nautilus_core/.../adapters/binance/factories.py:130-146`):
  spot global 6000/min (order 3000, allOrders 150, klines 600); futures global
  2400/min (order 1200, allOrders 60, commissionRate 120, klines 600). These
  bound a single node's request weight but are per-process — the fleet shares
  one egress IP, so aggregate weight can still trip Binance `-1003`.
- **Fleet-restart weight gate** (`scripts/fleet-restart.sh:22-25`): the
  `--rate-aware` mode waits for IP weight to clear before each restart to avoid
  a `-1003` cascade. Operational control, not a code invariant.

---

## (d) Fund-movement paths

- **Order submission** is the primary fund-at-risk surface, exercised only by
  strategy containers holding a Binance key. A compromised strategy container
  can place orders within that key's scope; blast radius is bounded by the
  per-strategy sub-account/key (Phase G direction) and by NT-side risk gates.
- **Manager lifecycle abuse:** a compromised manager can `restart / start / stop`
  fleet containers via `docker-socket-proxy` (`POST=1, ALLOW_RESTARTS/START/STOP=1`)
  but **cannot `exec`** into them (`EXEC=0`) — so it cannot read secrets out of a
  running container or run arbitrary code. Stopping a strategy is a
  denial-of-trading, not a fund-movement, event.
- **Withdrawal** is possible ONLY if P1-01 finds a withdraw-enabled key. The
  platform never calls a withdraw endpoint; the risk is entirely a key-scope
  question (gate Q1). On `--demo` there is no real-fund withdraw path.

---

## Invariants → test mapping

| Invariant | Test |
|---|---|
| `docker-socket-proxy EXEC=0` | `test_p1_trust_boundaries::[docker_socket_proxy_no_exec]` |
| `backup-net internal: true` | `…::[backup_net_internal]` |
| backup-net members = {backup-socket-proxy, backup-scheduler} | `…::[backup_net_membership]` |
| no Binance secret on manager/relay/health-monitor | `…::[no_binance_secret_on_non_trading]` |
| instrument-provider restart: unless-stopped | `…::[instrument_provider_restarts]` |

Each row has a paired `test_checker_catches_mutation` proving the checker is
load-bearing.
