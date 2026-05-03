"""
Decoder for NT-core MessageBus stream payloads.

NT-core's RedisMessageBusDatabase (crates/infrastructure/src/redis/msgbus.rs)
serialises every message before XADD. The encoding is set by
MessageBusConfig.encoding ('msgpack' default | 'json'). At v1.224.0 the
publisher writes one Redis stream entry per message with these fields:

    topic    : ustr  (e.g. "events.order.filled")
    payload  : bytes (msgpack or json blob, encoded NautilusEvent)

This module hides the encoding choice behind a single decode() function
so handlers don't care which format was used. Default to msgpack since
that's the upstream default; switch to json when MessageBusConfig.encoding
is set to "json" via env var on the translator container.
"""
from __future__ import annotations

import os

import msgspec

_ENCODING = os.environ.get("CDC_MSGBUS_ENCODING", "msgpack").lower()

if _ENCODING == "json":
    _decoder = msgspec.json.Decoder()
elif _ENCODING == "msgpack":
    _decoder = msgspec.msgpack.Decoder()
else:
    raise RuntimeError(
        f"CDC_MSGBUS_ENCODING={_ENCODING!r} is not supported "
        f"(want 'msgpack' or 'json')"
    )


def decode(payload: bytes) -> dict:
    """Decode a NT-core MessageBus payload to a dict.

    Returns a Python dict with whatever fields the upstream event carries
    (event_type, instrument_id, position_id, quantity, ts_event, ...).
    Handlers index into this dict with `.get(...)` for tolerance to
    missing/optional fields across NT-core versions.
    """
    if payload is None:
        return {}
    return _decoder.decode(payload)
