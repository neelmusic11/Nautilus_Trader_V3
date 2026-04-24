"""Deprecated — use pg_trade_writer.PgTradeWriter.

W2-004: PgDualWriter renamed to PgTradeWriter. This shim preserves
backward compatibility for any import site not yet updated.
"""
from .pg_trade_writer import PgTradeWriter as PgDualWriter  # noqa: F401
from .pg_trade_writer import _read_dsn, _ns_to_timestamptz  # noqa: F401
