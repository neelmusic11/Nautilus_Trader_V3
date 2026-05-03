"""
Topic → handler dispatch for NT-core MessageBus events.

Each handler is a `(topic: str, payload: dict, cur) -> None` callable.
Topics use NT-core's natural namespacing (`events.order.filled`,
`events.position.opened`, etc.). The dispatch table here matches the
LONGEST prefix first — order of insertion matters because Python dict
order is insertion order in 3.7+.

Add a new handler:
    1. Create handlers/<name>.py with `def handle(topic, payload, cur)`
    2. Import it here and add a (prefix, handle) entry to ROUTES
    3. Restart the translator container

Unknown topics are logged at DEBUG and silently skipped — they do NOT
ack-fail (so the translator doesn't get stuck on an unknown event class).
"""
from __future__ import annotations

import logging

from . import account_events, order_events, position_events, trade_events

log = logging.getLogger("cdc.dispatch")

# Longest prefix wins. Order matters: more specific prefixes go first.
ROUTES: list[tuple[str, callable]] = [
    ("events.order.", order_events.handle),
    ("events.position.", position_events.handle),
    ("events.account.", account_events.handle),
    ("data.trade.", trade_events.handle),
]


def dispatch(topic: str, payload: dict, cur) -> None:
    for prefix, handler in ROUTES:
        if topic.startswith(prefix):
            handler(topic, payload, cur)
            return
    log.debug("[cdc.dispatch] unknown topic=%s (skipping)", topic)
