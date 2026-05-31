"""ops/ — out-of-tree operational services for NT-V3.

Containers built from subdirectories here:
  * ``instrument_provider/`` — shared Binance /exchangeInfo cache (A4.T2,
    A-6 §9.6.2 mTLS).
  * ``health-monitor/``      — log + container scanner.
  * ``cdc-translator/``      — Redis MsgBus → PG canonical projection.
  * ``telegram-relay/``      — PG NOTIFY → Telegram bot.

The Python-importable subpackages (currently only ``instrument_provider``)
are subdirectories with valid Python identifiers + their own
``__init__.py``. Hyphenated names like ``health-monitor`` are
operator-facing only and cannot be imported as Python packages.
"""
