"""A4.T2 instrument-provider sidecar — shared Binance /exchangeInfo cache.

Importable from strategy containers as ``ops.instrument_provider.client``
when ``./ops:/app/ops:ro`` is bind-mounted into the container (see the
strategy overlay templates in ``strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example``).

The package directory uses an underscore so the import path is a valid
Python identifier (the operator-facing service name + docker container
name keep the hyphenated ``instrument-provider`` for readability).
"""
