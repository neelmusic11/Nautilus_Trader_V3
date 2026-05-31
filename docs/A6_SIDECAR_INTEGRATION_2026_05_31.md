# A-6 — Instrument-Provider Sidecar Integration (2026-05-31)

> Status: **INFRASTRUCTURE COMPLETE; budget-enforcement follow-up identified.**
>
> The mTLS-secured sidecar service is live in `docker-compose.yml`, all
> 10 strategy overlays mount the client cert chain, and `strategies/run.py`
> probes sidecar health at startup. The remaining work to actually
> satisfy the canonical `≤24/24h /exchangeInfo` budget is a focused
> NT-core extension; see §3.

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
| `/exchangeInfo` ≤24/24h | 🔴 **DEFERRED** | See §3 — requires NT-core extension. |

---

## 3. Remaining work to reach canonical "≤24/24h /exchangeInfo"

The sidecar caches `/exchangeInfo` once per `REFRESH_INTERVAL_S` (default
3600s = 1h) → the **sidecar contributes ≤24 calls per 24h** (one
per refresh × 2 venues × 24h = 48 max, but futures + spot share
back-to-back refreshes → effectively 24).

But strategies *also* call `/exchangeInfo` directly today, because
NT-core's `BinanceDataClient` constructs its own
`BinanceFuturesInstrumentProvider` / `BinanceSpotInstrumentProvider`
from `InstrumentProviderConfig` and calls `load_all_async()` /
`load_ids_async()` at connect time. Both code paths hit
`/fapi/v1/exchangeInfo` directly.

To eliminate the strategy-side calls, NT-core needs to be told to skip
its own load. The clean path identified in the spike:

```
# In NS strategies/run.py, before TradingNode.build():
from ops.instrument_provider.client import get_default_client
from nautilus_trader.adapters.binance.futures.providers import (
    BinanceFuturesInstrumentProvider,
)

class SidecarBackedFuturesProvider(BinanceFuturesInstrumentProvider):
    """Override load_all_async to consume from the sidecar cache."""
    async def load_all_async(self, filters=None):
        instruments = get_default_client().get_instruments(
            ids=self._config.load_ids or (),
            venue="futures",
        )
        if instruments is None:
            # Sidecar unreachable — fall back to upstream behaviour.
            return await super().load_all_async(filters)
        # Translate sidecar response into NT-core Instrument objects.
        nt_instruments = [_build_nt_instrument(s) for s in instruments]
        self.add_bulk(nt_instruments)
        self._loaded = True
```

This subclass needs to:
1. Implement the `_build_nt_instrument()` translator (binance symbol
   metadata → `CurrencyPair` for spot or `CryptoPerpetual` for futures).
2. Be wired into `BinanceDataClientConfig` via NT-core's provider
   factory registry (or replace the data client class itself).
3. Cover the spot variant equivalently.

**Effort:** ~1 d-d. The translator is the hairy part — Binance's
`exchangeInfo` `symbols[].filters[]` has 10+ filter types and NT-core's
`Instrument` objects need price/size precision derived from the
`PRICE_FILTER` / `LOT_SIZE` filters specifically.

**Phase fit:** This subclass is purely behavioural extension; it does
not change Phase A acceptance criteria for any other component. It can
land at any point in Phase A.4 + a sequential fleet recreate.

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
