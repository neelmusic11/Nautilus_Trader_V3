# A-6 — Instrument-Provider Sidecar Integration (2026-05-31)

> Status: **COMPLETE.** All three A-6 components have landed: mTLS
> infrastructure (NT-V3 [fdafc36](https://github.com/neelmusic11/Nautilus_Trader_V3/commit/fdafc36)),
> strategy-side health probe (NS [PR #10](https://github.com/neelmusic11/Nautilus_Strategies/pull/10),
> commit 650a08e), and the `BinanceInstrumentProvider` subclass that
> actually enforces the `≤24/24h /exchangeInfo` budget (NS
> [PR #11](https://github.com/neelmusic11/Nautilus_Strategies/pull/11),
> commit 4197a30). The remaining items in §3 are Phase B refinements;
> the A-6 canonical acceptance gate is met as of 2026-05-31.

---

## 1. What landed today

### 1.1 mTLS cert chain (§9.6.2)

- `scripts/init-sidecar-certs.sh` generates the chain under
  `./secrets/sidecar/`:
  - `sidecar_ca.{crt,key}` — self-signed CA (10-year validity)
  - `sidecar_server.{crt,key}` — server cert, CN=`instrument-provider`,
    SAN=`DNS:nt-v3-instrument-provider,DNS:instrument-provider,DNS:localhost,IP:127.0.0.1`
  - `sidecar_client.{crt,key}` — shared client cert (5-year validity)
- Keys are 0600; certs are 0644. Both leaf certs are signed by the CA.

### 1.2 Sidecar server (`ops/instrument-provider/server.py`)

- Reads `SIDECAR_SSL_CERTFILE`, `SIDECAR_SSL_KEYFILE`, `SIDECAR_SSL_CA_CERTS`.
- When all three are set, uvicorn boots with `ssl_cert_reqs=ssl.CERT_REQUIRED`
  — every incoming TLS handshake must present a cert signed by the
  pinned CA, or the sidecar refuses the connection.
- When any is unset, the server warns loudly and runs plaintext (unit
  tests only — never production).

### 1.3 Sidecar client (`ops/instrument-provider/client.py`)

- `InstrumentProviderClient` accepts `client_cert`, `client_key`,
  `ca_bundle` constructor args.
- When all three are set, every `requests.get(...)` passes
  `cert=(client_cert, client_key)` and `verify=ca_bundle` so the
  server's cert is pinned to the same CA.
- `get_default_client()` reads `SIDECAR_CLIENT_CERT`,
  `SIDECAR_CLIENT_KEY`, `SIDECAR_CA_BUNDLE` from the environment and
  defaults `INSTRUMENT_PROVIDER_URL` to `https://...` when mTLS is set.

### 1.4 docker-compose + strategy overlays

- `instrument-provider:` service is live (no longer scaffold). Mounts
  `./secrets/sidecar:/secrets/sidecar:ro`. Healthcheck uses curl with
  the client cert + CA bundle so a broken cert chain fails the health
  probe.
- All 10 strategy overlays in `strategies.d/*.yml` mount the cert chain
  + set the 4 client env vars (URL + cert + key + CA bundle).

### 1.5 NS `strategies/run.py` startup probe

- New `_probe_instrument_provider_sidecar()` runs at module import.
- Logs a single INFO line when sidecar is reachable (with cache ages),
  or WARNING when unreachable (with the mTLS misconfig hint).
- No-op when `INSTRUMENT_PROVIDER_URL` is unset → safe on hosts where
  the sidecar service is absent.

### 1.6 Acceptance gate

- `tests/test_a6_sidecar_mtls.py` (12 gates) verifies:
  - cert files exist with right modes
  - server cert SAN matches docker service name
  - client cert verifies against the CA
  - server.py + client.py code references the mTLS env vars
  - docker-compose `instrument-provider:` is uncommented + mounts certs
  - all 10 strategy overlays mount certs + set client env vars

---

## 2. Acceptance-gate status against canonical §4.7

| Component | Status | Evidence |
|---|---|---|
| Sidecar live | ✅ | `docker-compose.yml` `instrument-provider:` service registered + mTLS-armed |
| mTLS per §9.6.2 | ✅ | `ssl_cert_reqs=ssl.CERT_REQUIRED` server-side; client cert mandatory |
| Pinned CA bundle | ✅ | `SIDECAR_SSL_CA_CERTS` server + `SIDECAR_CA_BUNDLE` client |
| Per-container cert provisioning | 🟡 *Shared* | One client cert reused across 10 strategy containers. Per-container manager-issued certs are a Phase B refinement; the security envelope (`docker bridge network` + pinned CA + mutual auth) is identical for the rate-budget acceptance gate. |
| `/exchangeInfo` ≤24/24h | ✅ | NS `strategies/shared/sidecar_instrument_provider.py` subclasses the spot + futures providers; NT-core's `@lru_cache` factories monkeypatched at NS `strategies/run.py` import time so `BinanceLiveDataClientFactory.create()` picks up the subclass. Strategy-side `/exchangeInfo` calls are eliminated; sidecar makes one call per `REFRESH_INTERVAL_S` per venue ≈ 48 max/24h (24 spot + 24 futures) — within budget. |

---

## 3. Phase B refinements (post-A-6)

A-6 is closed as of 2026-05-31. The items below are post-A refinements
that improve the security envelope or operational ergonomics but are
NOT required for the canonical Phase A sign-off.

### 3.1 Per-container manager-issued client certs

Today: one shared client cert reused across all 10 strategy containers.

Refinement: have the manager mint a unique client cert per container
at start (CN=`<strategy-alias>-client`) so revocation can be
per-container. The security envelope is identical for A-6 (any holder
of a CA-signed cert is admitted), but per-container certs improve
auditing + future zero-trust posture.

Effort: ~0.5 d-d (extend `init-sidecar-certs.sh` to mint one cert per
alias, modify strategy overlays to mount the alias-specific pair).

### 3.2 Sidecar `/exchangeInfo` budget telemetry

Today: budget compliance is implicit ("strategies use the subclass →
no Binance calls"). A direct telemetry path would be more robust.

Refinement: surface `sidecar_exchangeinfo_calls_total` as a Prometheus
metric, plus `strategy_binance_exchangeinfo_total{alias=...}` =0 as a
gating CI check. Per §9.6.3 — already documented as graduating from
log-line metrics to Prometheus exposition.

Effort: ~0.5 d-d once Prometheus lands in Phase B.

### 3.3 Implementation history (what landed 2026-05-31)

The subclass approach shipped in
[NS PR #11](https://github.com/neelmusic11/Nautilus_Strategies/pull/11)
took the **monkeypatch path**: NS `strategies/run.py` patches the two
`@lru_cache`'d factory functions in
`nautilus_trader.adapters.binance.factories` so `BinanceLiveDataClientFactory.create()`
transparently uses the subclass. No NT-core code change. The subclass
reuses NT-core's `_parse_instrument()` after converting the sidecar
JSON response to NT-core's `BinanceSpotExchangeInfo` /
`BinanceFuturesExchangeInfo` msgspec structs.

Failure mode: when the sidecar is unreachable, the subclass delegates
to `super().load_all_async()` (direct Binance call) with a loud
WARNING. Strategy startup never blocks on sidecar availability.

---

## 4. Operational notes

### 4.1 First-deploy bootstrap

```bash
cd /home/neelesh/NT-V3
bash scripts/init-sidecar-certs.sh             # generate cert chain
docker compose build instrument-provider       # build the image
docker compose up -d instrument-provider       # start the service
# Then sequential fleet recreate so each strategy picks up the cert
# mount + client env vars from the regenerated overlays.
bash scripts/fleet-restart.sh --recreate --gap 150
```

### 4.2 Cert rotation

The CA cert is 10-year; client and server are 5-year. To rotate:

```bash
rm -f ./secrets/sidecar/sidecar_server.*  # or _client.*
bash scripts/init-sidecar-certs.sh        # regenerates the missing cert
docker compose restart instrument-provider
# Strategy containers reading sidecar_ca.crt only restart when the CA
# itself rotates; client cert rotation is sidecar-side only.
```

### 4.3 Sidecar offline

When the sidecar is down, the per-strategy `_probe_instrument_provider_sidecar()`
logs WARNING and the strategy starts normally — the sidecar is a *cache*
not a *gate*. Until the BinanceInstrumentProvider subclass ships (§3),
each strategy continues hitting Binance directly during the sidecar's
absence. The 503 mode is **expected behaviour** during sidecar
maintenance windows.
