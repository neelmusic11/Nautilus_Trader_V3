"""A4.T2 instrument-provider sidecar — client library.

Used by strategy containers (NS `strategies/run.py`) to fetch instrument
metadata from the shared sidecar instead of each strategy hitting
Binance `/exchangeInfo` directly.

Loose-coupling per canonical §4.5.2: when sidecar unreachable, callers
fall back to direct Binance + emit a log warning. The strategy keeps
running; only the cold-start API budget gets hit instead of the shared
cache.

Usage in strategies/run.py
==========================

    from ops.instrument_provider.client import InstrumentProviderClient

    sidecar = InstrumentProviderClient(
        base_url=os.environ.get("INSTRUMENT_PROVIDER_URL", "http://nt-v3-instrument-provider:8765"),
        timeout_s=5.0,
        fallback_on_error=True,  # log + return None, let NT-core fall back to load_all=True
    )

    instruments = sidecar.get_instruments(
        ids=["BTCUSDT.BINANCE", "ETHUSDT.BINANCE"],
        venue="futures",
    )
    if instruments is None:
        # sidecar unreachable; let NT-core's InstrumentProviderConfig
        # fall back to load_all=True (one-time -1003 risk, logged)
        log.warning("instrument-provider sidecar unreachable; using direct Binance")
    else:
        # build NT-core instruments from the cached metadata
        ...

Scaffold note (this PR)
=======================

Plaintext HTTP only. TLS + mutual cert auth per §9.6.2 is a follow-up
PR (manager issues per-container cert; sidecar verifies caller identity).
Until then this client should only be used on the docker bridge network.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Iterable, Optional

import requests

log = logging.getLogger("instrument_provider.client")


class InstrumentProviderClient:
    """HTTP client for the instrument-provider sidecar.

    Loose-coupled: when sidecar is unreachable, `get_instruments` returns
    None (or raises depending on `fallback_on_error`). Callers decide
    whether to fall back to direct Binance.
    """

    def __init__(
        self,
        base_url: str = "http://nt-v3-instrument-provider:8765",
        timeout_s: float = 5.0,
        fallback_on_error: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.fallback_on_error = fallback_on_error
        # Tracks consecutive failures so a flapping sidecar is loud
        self._consecutive_failures = 0

    def health(self) -> Optional[dict]:
        """Return sidecar `/health` response or None on error."""
        try:
            resp = requests.get(f"{self.base_url}/health", timeout=self.timeout_s)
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

        Parameters
        ----------
        ids : Iterable[str]
            Instrument IDs in NT canonical form (`<SYMBOL>.<VENUE>` or
            bare `<SYMBOL>`).
        venue : str
            `futures` or `spot`. Default futures.

        Returns
        -------
        list of instrument dicts on success.

        On error: if `fallback_on_error=True`, returns None and logs at
        WARNING (caller falls back to direct Binance). If False, raises
        the underlying requests exception.
        """
        ids_csv = ",".join(ids)
        url = f"{self.base_url}/instruments"
        params = {"ids": ids_csv, "venue": venue}
        t0 = time.time()
        try:
            resp = requests.get(url, params=params, timeout=self.timeout_s)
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
                f"[instr-client] get_instruments failed (#{self._consecutive_failures} consecutive): {exc}"
            )
            if not self.fallback_on_error:
                raise
            return None


# ─────────────────────────────────────────────────────────────────────────────
# Convenience module-level helpers (for run.py-style imports)
# ─────────────────────────────────────────────────────────────────────────────

_default_client: Optional[InstrumentProviderClient] = None


def get_default_client() -> InstrumentProviderClient:
    """Return a singleton client using INSTRUMENT_PROVIDER_URL env var."""
    global _default_client
    if _default_client is None:
        import os
        _default_client = InstrumentProviderClient(
            base_url=os.environ.get("INSTRUMENT_PROVIDER_URL", "http://nt-v3-instrument-provider:8765"),
        )
    return _default_client


def get_instruments(ids: Iterable[str], venue: str = "futures") -> Optional[list[dict]]:
    """Module-level convenience wrapper around the default client."""
    return get_default_client().get_instruments(ids, venue=venue)
