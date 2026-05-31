# instrument-provider sidecar (A4.T2)

Shared instrument-metadata cache for the strategy fleet.

Per [canonical plan §4.5.2](../../docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) — replaces N×`/exchangeInfo` calls (one per strategy container cold-start) with 1×shared `/exchangeInfo` per refresh window.

## Acceptance criterion

> Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests ≤ 24 (was 10+ per restart). `nt-v3-s4-ralli-v1` exits zombie state.

## Scaffold scope (this PR)

This PR ships the foundation:

- `server.py` — FastAPI app with `/health`, `/instruments`, `/metrics`
- `client.py` — Python client library with loose-coupled fallback
- `Dockerfile` — runtime image
- `tests/test_a4_t2_instrument_provider_sidecar.py` — contract + integration tests

**Not yet wired into production.** The `docker-compose.yml` entry is added but the strategy runner does not yet consume the sidecar. NS integration ships as a follow-up atomic NT-V3 + NS PR pair.

## Deferred to follow-up PRs

| Item | Reason | Owner |
|---|---|---|
| TLS + mutual cert auth (§9.6.2) | Per-container cert provisioning by manager + sidecar CA bundle verification. Substantial new security surface | platform team |
| NS `strategies/run.py` integration | Swap `InstrumentProviderConfig(load_all=True)` for `load_ids=[<universe>]` against the sidecar; atomic NT-V3 + NS PR pair | strategies team |
| Prometheus exposition (§9.6.3) | Currently emitted as structured log lines that health-monitor scans (same substrate as A4.T6 per A8 spec re-interpretation memo) | platform team |
| Backfill `load_all=True` fallback wiring inside the strategy runner | Required so fleet survives sidecar outages; depends on NS integration | strategies team |

## Local development

```bash
# Build the image
docker build -t nt-v3-instrument-provider -f ops/instrument-provider/Dockerfile ops/instrument-provider/

# Run it (plaintext; no TLS yet)
docker run --rm -p 8765:8765 nt-v3-instrument-provider

# Hit it
curl -s http://localhost:8765/health | jq
curl -s "http://localhost:8765/instruments?ids=BTCUSDT.BINANCE,ETHUSDT.BINANCE&venue=futures" | jq '.instruments | length'
```

## Production rollout (post-PR)

1. Merge this PR (scaffold).
2. Land TLS + mutual cert PR (per-container cert provisioning).
3. Land NS integration PR (atomic NT-V3 + NS pair; updates `strategies/run.py`).
4. Enable the `nt-v3-instrument-provider` service in `docker-compose.yml` (currently commented).
5. Sequential fleet recreate per `scripts/fleet-restart.sh --recreate --gap 150` (fleet-startup-throttle rule).
6. Monitor 24h `/exchangeInfo` count via the existing telegram-relay / health-monitor — target ≤ 24/24h.

## On-call runbook

See [`docs/OPS_RUNBOOK_v2.md`](../../docs/OPS_RUNBOOK_v2.md) §"sidecar SPOF fallback" for the emergency switch (`NTV3_INSTRUMENT_LOAD_ALL=1` per-container override).

## Substrate note

Per the [A8 spec re-interpretation memo](../../docs/A8_SPEC_REINTERPRETATION_2026_05_30.md), the canonical plan §9.6.3 specified Prometheus counters. This scaffold uses log-line emission instead until a Prometheus stack lands. The metric vocabulary matches the canonical (`sidecar_instrument_requests_total`, `sidecar_load_latency_seconds`, etc.) so the lift-path to a real exporter is straightforward.
