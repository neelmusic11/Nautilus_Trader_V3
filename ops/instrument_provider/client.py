"""A4.T2 instrument-provider sidecar — client library.

Used by strategy containers (NS `strategies/run.py`) to fetch instrument
metadata from the shared sidecar instead of each strategy hitting
Binance `/exchangeInfo` directly.

Loose-coupling per canonical §4.5.2: when sidecar unreachable, callers
fall back to direct Binance + emit a log warning. The strategy keeps
running; only the cold-start API budget gets hit instead of the shared
cache.

§9.6.2 mTLS
===========

When the env var ``SIDECAR_CLIENT_CERT`` is set, the client uses mTLS
against the sidecar. Three env vars control the transport:

  * ``INSTRUMENT_PROVIDER_URL`` — sidecar base URL (https:// for mTLS,
    http:// for plaintext test mode).
  * ``SIDECAR_CLIENT_CERT`` + ``SIDECAR_CLIENT_KEY`` — client cert + key
    presented to the sidecar.
  * ``SIDECAR_CA_BUNDLE`` — pinned CA bundle used to verify the sidecar
    server cert.

When ``SIDECAR_CLIENT_CERT`` is empty, the client uses plaintext HTTP
(unit tests / local dev).

Usage in strategies/run.py
==========================

    from ops.instrument_provider.client import get_default_client

    sidecar = get_default_client()
    instruments = sidecar.get_instruments(
        ids=["BTCUSDT.BINANCE", "ETHUSDT.BINANCE"],
        venue="futures",
    )
    if instruments is None:
        # sidecar unreachable; let NT-core's InstrumentProviderConfig
        # fall back to load_all=True (one-time -1003 risk, logged)
        log.warning("instrument-provider sidecar unreachable; using direct Binance")
"""

from __future__ import annotations

import logging
import time
from typing import Any, Iterable, Optional

import requests

log = logging.getLogger("instrument_provider.client")


class InstrumentProviderClient:
    """HTTP(S) client for the instrument-provider sidecar.

    mTLS-capable when ``client_cert`` + ``client_key`` + ``ca_bundle``
    are supplied; otherwise plaintext (test mode).

    Loose-coupled: when sidecar is unreachable, ``get_instruments``
    returns None and logs WARNING. Callers can fall back to direct
    Binance ``/exchangeInfo`` (NT-core ``InstrumentProviderConfig(load_all=True)``).
    """

    def __init__(
        self,
        base_url: str = "http://nt-v3-instrument-provider:8765",
        timeout_s: float = 15.0,
        fallback_on_error: bool = True,
        client_cert: Optional[str] = None,
        client_key: Optional[str] = None,
        ca_bundle: Optional[str] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.fallback_on_error = fallback_on_error
        self.client_cert = client_cert
        self.client_key = client_key
        self.ca_bundle = ca_bundle
        self._consecutive_failures = 0
        self._fallback_total = 0  # H4: counter for fallback events
        # H1 (2026-05-31 audit): refuse to talk to a https:// sidecar
        # without an explicit pinned CA bundle. Without `verify=`,
        # `requests` defaults to the system trust store, which lets a
        # MITM with any CA-signed cert intercept. Fail loud at boot.
        if self.base_url.startswith("https://") and not self._tls_enabled():
            raise RuntimeError(
                f"[instr-client] FATAL §9.6.2: base_url is {self.base_url} "
                "but mTLS credentials are not configured. Set "
                "SIDECAR_CLIENT_CERT + SIDECAR_CLIENT_KEY + SIDECAR_CA_BUNDLE "
                "or switch INSTRUMENT_PROVIDER_URL to http:// for tests."
            )
        if self._tls_enabled() and not self.base_url.startswith("https://"):
            log.warning(
                f"[instr-client] mTLS configured but base_url is {self.base_url} "
                "(expected https://) — TLS verify will fail."
            )

    def _tls_enabled(self) -> bool:
        return bool(self.client_cert and self.client_key and self.ca_bundle)

    def _request_kwargs(self) -> dict:
        kwargs: dict = {"timeout": self.timeout_s}
        if self._tls_enabled():
            kwargs["cert"] = (self.client_cert, self.client_key)
            kwargs["verify"] = self.ca_bundle
        # H1: when neither TLS is configured nor https:// requested,
        # we fall through to plaintext http:// without TLS — the only
        # valid use case is local unit tests (constructor enforces this).
        return kwargs

    def _record_fallback(self, reason: str) -> None:
        """H4 (2026-05-31 audit): track every fallback event so an
        operator can see when strategies degrade off the mTLS sidecar
        path. Emits a SECURITY log line + bumps an internal counter
        exposed via the sidecar metrics scan substrate."""
        self._fallback_total += 1
        log.warning(
            f"[instr-client] SECURITY: sidecar fallback #{self._fallback_total} "
            f"(reason={reason}); A-6 ≤24/24h budget violated for this call. "
            "Investigate sidecar health immediately."
        )

    def health(self) -> Optional[dict]:
        """Return sidecar `/health` response or None on error."""
        try:
            resp = requests.get(f"{self.base_url}/health", **self._request_kwargs())
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            log.warning(f"[instr-client] health probe failed: {exc}")
            return None

    def get_instruments(
        self,
        ids: Iterable[str],
        venue: str = "futures",
    ) -> Optional[list[dict]]:
        """Fetch instrument metadata for the given IDs.

        Returns the instrument list on success. On error returns None when
        ``fallback_on_error=True`` (default) — paired with an H4 SECURITY
        log line so the fallback is visible. Raises when False.
        """
        ids_csv = ",".join(ids)
        url = f"{self.base_url}/instruments"
        params = {"ids": ids_csv, "venue": venue}
        t0 = time.time()
        try:
            resp = requests.get(url, params=params, **self._request_kwargs())
            resp.raise_for_status()
            body = resp.json()
            self._consecutive_failures = 0
            instruments = body.get("instruments", [])
            cache_age = body.get("cache_age_s", 0)
            log.info(
                f"[instr-client] resolved {len(instruments)} instruments "
                f"in {time.time() - t0:.3f}s (cache_age={cache_age}s, venue={venue})"
            )
            return instruments
        except Exception as exc:
            self._consecutive_failures += 1
            log.warning(
                f"[instr-client] get_instruments failed "
                f"(#{self._consecutive_failures} consecutive): {exc}"
            )
            if not self.fallback_on_error:
                raise
            self._record_fallback(reason=f"{type(exc).__name__}: {exc}")
            return None

    def fallback_count(self) -> int:
        """Return the number of fallback events since construction.
        H4: exposed for the sidecar metrics scan substrate."""
        return self._fallback_total


# ─────────────────────────────────────────────────────────────────────────────
# Convenience module-level helpers (for run.py-style imports)
# ─────────────────────────────────────────────────────────────────────────────

_default_client: Optional[InstrumentProviderClient] = None


def get_default_client() -> InstrumentProviderClient:
    """Return a singleton client using env-var-driven config.

    Reads:
      * ``INSTRUMENT_PROVIDER_URL``      — sidecar base URL
        (default ``https://nt-v3-instrument-provider:8765`` when
        ``SIDECAR_CLIENT_CERT`` is set, else ``http://...``).
      * ``SIDECAR_CLIENT_CERT`` + ``SIDECAR_CLIENT_KEY`` — client cert paths
      * ``SIDECAR_CA_BUNDLE``            — pinned CA bundle to verify server
    """
    global _default_client
    if _default_client is None:
        import os
        client_cert = os.environ.get("SIDECAR_CLIENT_CERT", "").strip() or None
        client_key = os.environ.get("SIDECAR_CLIENT_KEY", "").strip() or None
        ca_bundle = os.environ.get("SIDECAR_CA_BUNDLE", "").strip() or None
        tls_on = bool(client_cert and client_key and ca_bundle)
        default_url = (
            "https://nt-v3-instrument-provider:8765"
            if tls_on else
            "http://nt-v3-instrument-provider:8765"
        )
        _default_client = InstrumentProviderClient(
            base_url=os.environ.get("INSTRUMENT_PROVIDER_URL", default_url),
            client_cert=client_cert,
            client_key=client_key,
            ca_bundle=ca_bundle,
        )
    return _default_client


def get_instruments(ids: Iterable[str], venue: str = "futures") -> Optional[list[dict]]:
    """Module-level convenience wrapper around the default client."""
    return get_default_client().get_instruments(ids, venue=venue)
