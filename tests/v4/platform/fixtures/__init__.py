"""Platform-owned fixtures for native synthetic execution tests."""

from .synthetic_order_actor import (
    QUOTE_STREAM_ID,
    STREAM_ID,
    SyntheticOrderActor,
    synthetic_bar,
    synthetic_instrument,
    synthetic_quote,
)


__all__ = [
    "QUOTE_STREAM_ID",
    "STREAM_ID",
    "SyntheticOrderActor",
    "synthetic_bar",
    "synthetic_instrument",
    "synthetic_quote",
]
