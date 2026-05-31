"""A4.T2 instrument-provider sidecar — server.

Shared instrument-provider per canonical plan §4.5.2 + §9.6.2 + §9.6.3.

Replaces N×`/exchangeInfo` calls (one per strategy container cold-start)
with 1×shared `/exchangeInfo` per refresh window. Per AUD-046, this
eliminates the -1003 cold-start storm that puts `s4-ralli-v1` into a
zombie state.

Acceptance per canonical §4.5.2:
> Across all 10 strategies in any 24h window, total Binance
> /exchangeInfo requests ≤ 24 (was 10+ per restart).

§9.6.2 mTLS
===========

Per the canonical security control: ``Strategy↔sidecar transport uses
TLS with mutual cert auth. Manager issues per-container certs at
container start; sidecar verifies caller identity against a pinned CA
bundle. No plaintext path admissible.``

mTLS is configured via env vars:
  * ``SIDECAR_SSL_CERTFILE`` — server cert path
  * ``SIDECAR_SSL_KEYFILE``  — server key path
  * ``SIDECAR_SSL_CA_CERTS`` — pinned CA bundle (verifies client cert)

When all three are set, uvicorn boots with ``ssl_cert_reqs=ssl.CERT_REQUIRED``
which rejects any TLS handshake that doesn't present a cert signed by
the pinned CA. When any is unset, the server boots **plaintext** —
intended only for local unit tests, never production.

Endpoints
=========

GET /health
    Liveness probe. Returns 200 OK with cache-stats summary.

GET /instruments
    Query: ?ids=BTCUSDT.BINANCE,ETHUSDT.BINANCE
    Returns: {"instruments": [{...}, ...], "ts": <epoch>, "cache_age_s": <float>}
    The cache refreshes from Binance /exchangeInfo every REFRESH_INTERVAL_S
    (default 3600s = 1h); requests served from in-memory cache.

GET /metrics
    Plaintext exposition of internal counters for log-scan ingestion.
    Format: one line per metric, `metric_name{labels} value`.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any

import requests
from fastapi import FastAPI, HTTPException, Query

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
log = logging.getLogger("instrument_provider")

REFRESH_INTERVAL_S = int(os.environ.get("REFRESH_INTERVAL_S", "3600"))
BINANCE_API_BASE = os.environ.get("BINANCE_API_BASE", "https://fapi.binance.com")
BINANCE_SPOT_API_BASE = os.environ.get("BINANCE_SPOT_API_BASE", "https://api.binance.com")
HTTP_TIMEOUT_S = float(os.environ.get("HTTP_TIMEOUT_S", "10"))

# In-memory cache. Single-writer (refresh thread); read-many (request handlers).
_cache_lock = threading.RLock()
_cache_futures: dict[str, Any] = {"instruments": [], "ts": 0.0, "venue_kind": "futures"}
_cache_spot: dict[str, Any] = {"instruments": [], "ts": 0.0, "venue_kind": "spot"}

# Metrics — structured log lines for log-scan ingestion per A4.T6 substrate
# decision. When a real Prometheus stack lands these graduate to a /metrics
# endpoint with proper exposition format.
_metrics_lock = threading.Lock()
_metrics = {
    "instrument_requests_total": 0,
    "load_latency_seconds_sum": 0.0,
    "load_latency_seconds_count": 0,
    "active_clients_seen": set(),  # not a counter; tracks distinct caller IPs in current window
    "exchangeinfo_calls_total": 0,
    "refresh_failures_total": 0,
}


def _emit_metric(name: str, value: Any, **labels) -> None:
    """Emit a structured log line that the NT-V3 health-monitor's
    log scanner can ingest. Same substrate as A4.T6 supervisor wrapper."""
    label_str = " ".join(f'{k}="{v}"' for k, v in labels.items())
    log.info(f"[sidecar.metric] {name}{{{label_str}}} {value}")


def _fetch_exchange_info(venue_kind: str) -> dict:
    """One-shot Binance /exchangeInfo fetch. Returns the parsed JSON
    dict. Raises on network/HTTP error."""
    base = BINANCE_API_BASE if venue_kind == "futures" else BINANCE_SPOT_API_BASE
    url = f"{base}/fapi/v1/exchangeInfo" if venue_kind == "futures" else f"{base}/api/v3/exchangeInfo"
    t0 = time.time()
    try:
        resp = requests.get(url, timeout=HTTP_TIMEOUT_S)
        resp.raise_for_status()
        with _metrics_lock:
            _metrics["exchangeinfo_calls_total"] += 1
            latency = time.time() - t0
            _metrics["load_latency_seconds_sum"] += latency
            _metrics["load_latency_seconds_count"] += 1
        _emit_metric("sidecar_load_latency_seconds", round(latency, 3), venue=venue_kind)
        return resp.json()
    except Exception as exc:
        with _metrics_lock:
            _metrics["refresh_failures_total"] += 1
        _emit_metric("sidecar_refresh_failures_total", _metrics["refresh_failures_total"], venue=venue_kind)
        raise RuntimeError(f"exchangeInfo fetch failed for {venue_kind}: {exc}") from exc


def _refresh_cache() -> None:
    """Background thread: refresh futures + spot caches every REFRESH_INTERVAL_S."""
    while True:
        for venue_kind, cache in (("futures", _cache_futures), ("spot", _cache_spot)):
            try:
                data = _fetch_exchange_info(venue_kind)
                symbols = data.get("symbols", [])
                with _cache_lock:
                    cache["instruments"] = symbols
                    cache["ts"] = time.time()
                log.info(f"[refresh] {venue_kind} cache refreshed: {len(symbols)} instruments")
            except Exception as exc:
                log.warning(f"[refresh] {venue_kind} failed: {exc}")
        time.sleep(REFRESH_INTERVAL_S)


def _get_cache_for_venue(venue_kind: str) -> dict[str, Any]:
    return _cache_futures if venue_kind == "futures" else _cache_spot


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI app
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(title="instrument-provider sidecar (A4.T2)", version="0.1.0")


@app.get("/health")
def health() -> dict:
    """Liveness probe + cache state summary."""
    with _cache_lock:
        futures_age = time.time() - _cache_futures["ts"] if _cache_futures["ts"] > 0 else None
        spot_age = time.time() - _cache_spot["ts"] if _cache_spot["ts"] > 0 else None
        return {
            "status": "ok" if (_cache_futures["ts"] > 0 or _cache_spot["ts"] > 0) else "starting",
            "ts": time.time(),
            "cache": {
                "futures": {
                    "instrument_count": len(_cache_futures["instruments"]),
                    "age_s": round(futures_age, 1) if futures_age is not None else None,
                },
                "spot": {
                    "instrument_count": len(_cache_spot["instruments"]),
                    "age_s": round(spot_age, 1) if spot_age is not None else None,
                },
            },
            "refresh_interval_s": REFRESH_INTERVAL_S,
        }


@app.get("/instruments")
def get_instruments(
    ids: str = Query(default="", description="Comma-separated instrument IDs (e.g. BTCUSDT.BINANCE)"),
    venue: str = Query(default="futures", description="futures | spot"),
) -> dict:
    """Return instruments matching the requested IDs from the in-memory cache.

    Parameters
    ----------
    ids : str
        Comma-separated list of instrument symbols. Format is the NT
        canonical `<SYMBOL>.<VENUE>` (e.g. `BTCUSDT.BINANCE`) — the
        `.<VENUE>` suffix is stripped before matching.
    venue : str
        `futures` or `spot`. Defaults to futures.

    Returns
    -------
    dict with `instruments` (list), `ts` (server time), `cache_age_s`.
    """
    if venue not in ("futures", "spot"):
        raise HTTPException(status_code=400, detail=f"venue must be 'futures' or 'spot'; got {venue!r}")

    requested = [i.strip().upper() for i in ids.split(",") if i.strip()]
    requested_symbols = [i.split(".", 1)[0] for i in requested]  # strip .BINANCE suffix

    with _cache_lock:
        cache = _get_cache_for_venue(venue)
        if cache["ts"] == 0:
            raise HTTPException(status_code=503, detail=f"cache not yet populated for venue={venue}")
        if not requested_symbols:
            instruments = list(cache["instruments"])
        else:
            instruments = [s for s in cache["instruments"] if s.get("symbol", "").upper() in requested_symbols]
        cache_age = time.time() - cache["ts"]

    with _metrics_lock:
        _metrics["instrument_requests_total"] += 1

    _emit_metric(
        "sidecar_instrument_requests_total",
        _metrics["instrument_requests_total"],
        venue=venue,
        symbol_count=len(instruments),
    )

    return {
        "instruments": instruments,
        "ts": time.time(),
        "cache_age_s": round(cache_age, 1),
        "venue": venue,
    }


@app.get("/metrics")
def get_metrics() -> str:
    """Plaintext metrics for log-scan or future Prometheus scrape.

    Currently emitted as structured log lines (substrate per A4.T6
    decision); this endpoint is the lift-path for the eventual Prometheus
    exporter graduation.
    """
    with _metrics_lock:
        lines = [
            f"sidecar_instrument_requests_total {_metrics['instrument_requests_total']}",
            f"sidecar_exchangeinfo_calls_total {_metrics['exchangeinfo_calls_total']}",
            f"sidecar_refresh_failures_total {_metrics['refresh_failures_total']}",
            f"sidecar_load_latency_seconds_count {_metrics['load_latency_seconds_count']}",
            f"sidecar_load_latency_seconds_sum {_metrics['load_latency_seconds_sum']:.3f}",
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    """Entry point — start refresh thread + uvicorn (TLS-aware).

    §9.6.2 mandates mTLS with no plaintext path admissible. We
    hard-fail when the three SSL env vars are not all set to
    non-empty paths. ``SIDECAR_ALLOW_PLAINTEXT=1`` is the only
    escape hatch — local unit tests only, never production.
    Closes C3 (2026-05-31 audit).
    """
    import ssl
    import uvicorn

    refresh_thread = threading.Thread(target=_refresh_cache, daemon=True, name="instr-refresh")
    refresh_thread.start()

    ssl_certfile = os.environ.get("SIDECAR_SSL_CERTFILE", "").strip()
    ssl_keyfile = os.environ.get("SIDECAR_SSL_KEYFILE", "").strip()
    ssl_ca_certs = os.environ.get("SIDECAR_SSL_CA_CERTS", "").strip()
    allow_plaintext = os.environ.get("SIDECAR_ALLOW_PLAINTEXT", "").strip() == "1"
    tls_enabled = bool(ssl_certfile and ssl_keyfile and ssl_ca_certs)

    if not tls_enabled and not allow_plaintext:
        log.error(
            "[startup] FATAL §9.6.2: SIDECAR_SSL_CERTFILE, "
            "SIDECAR_SSL_KEYFILE, SIDECAR_SSL_CA_CERTS must all be set "
            "to non-empty paths. Set SIDECAR_ALLOW_PLAINTEXT=1 only for "
            "local unit tests. Refusing to start without mTLS."
        )
        raise SystemExit(2)

    if tls_enabled:
        log.info(
            f"[startup] sidecar starting on :8765 (mTLS ON, "
            f"cert={ssl_certfile}, ca={ssl_ca_certs}, refresh={REFRESH_INTERVAL_S}s)"
        )
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=8765,
            log_level="info",
            ssl_certfile=ssl_certfile,
            ssl_keyfile=ssl_keyfile,
            ssl_ca_certs=ssl_ca_certs,
            ssl_cert_reqs=ssl.CERT_REQUIRED,
        )
    else:
        log.warning(
            "[startup] sidecar starting on :8765 in PLAINTEXT mode via "
            "SIDECAR_ALLOW_PLAINTEXT=1 (test/dev only — must NEVER ship "
            "to production per §9.6.2)."
        )
        uvicorn.run(app, host="0.0.0.0", port=8765, log_level="info")


if __name__ == "__main__":
    main()
