"""Symbol normalization helpers — A3.T1.7+ helper extraction (post-chunk-5).

Pure functions that convert venue-specific instrument IDs (e.g.
``1000PEPEUSDT-PERP.BINANCE``) into the canonical strategy logical
symbol (``PEPE``). Used by the failed-entries retry endpoint and any
other call site that surfaces a venue instrument ID to the operator.

Re-exported from manager.py so routers using
``_mgr._normalize_operator_retry_symbol`` keep working.
"""

from __future__ import annotations


def _fallback_normalize_logical_symbol(value: str) -> str:
    """Manager-local fallback when strategies.shared.symbol_normalization
    is not importable. Strips venue suffixes, USDT pair suffix, and the
    common Binance futures 1000-multipliers, returning the bare asset.
    """
    raw = str(value or "").upper().strip()
    if "." in raw:
        raw = raw.split(".", 1)[0]
    if "-" in raw:
        raw = raw.split("-", 1)[0]
    if raw.endswith("USDT"):
        raw = raw[:-4]
    futures_map = {
        "1000PEPE": "PEPE",
        "1000SHIB": "SHIB",
        "1000BONK": "BONK",
        "1000FLOKI": "FLOKI",
        "1000XEC": "XEC",
        "1000LUNC": "LUNC",
        "1000SATS": "SATS",
        "1000RATS": "RATS",
        "1000CAT": "CAT",
        "1000CHEEMS": "CHEEMS",
        "1000000MOG": "MOG",
    }
    raw = futures_map.get(raw, raw)
    if raw.startswith("1000000"):
        return raw[7:]
    if raw.startswith("1000"):
        return raw[4:]
    if raw.startswith("1M"):
        return raw[2:]
    return raw


def _normalize_operator_retry_symbol(value: str) -> str:
    """Normalize failed-entry instrument IDs to strategy logical symbols.

    Prefers the canonical NS helper at
    ``strategies.shared.symbol_normalization.normalize_logical_symbol``.
    If that import fails (e.g. NS not on sys.path inside the manager
    container) we fall back to the local map above. A2.T1.2 (2026-05-24)
    removed the obsolete ``strategy_actor.shared`` fallback.
    """
    try:
        from strategies.shared.symbol_normalization import normalize_logical_symbol
    except ImportError:
        normalize_logical_symbol = _fallback_normalize_logical_symbol
    return normalize_logical_symbol(value)
