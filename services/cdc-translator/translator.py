"""
nt-v3-cdc-translator — out-of-process consumer for NT-core's Redis
MessageBus stream.

Subscribes to every running strategy's stream as an XREADGROUP consumer
group, decodes each event, dispatches to a handler that writes the
canonical NT-core PG schema. Fully idempotent (handlers use ON CONFLICT
DO NOTHING / UPDATE), at-least-once delivery via consumer-group acks.

See docs/WS3_OPTION_E_PLAN.md for the full architecture.
"""
from __future__ import annotations

import logging
import os
import pathlib
import signal
import sys
import time
from typing import Iterable

import redis

from encoding import decode
from handlers import dispatch
import pg

# ─── Configuration (env-driven) ─────────────────────────────────────────────

REDIS_HOST = os.environ.get("REDIS_HOST", "nt-v3-redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
GROUP = os.environ.get("CDC_CONSUMER_GROUP", "cdc-translator")
CONSUMER = os.environ.get("CDC_CONSUMER_NAME", "translator-1")
LAG_ALERT_SECS = int(os.environ.get("CDC_LAG_ALERT_SECS", "60"))
STREAM_PATTERN = os.environ.get(
    "CDC_STREAM_PATTERN", "nautilus_msgbus:*:msgbus:stream"
)
HEARTBEAT_PATH = pathlib.Path("/tmp/cdc_translator_alive")
DISCOVERY_INTERVAL_SECS = 30  # rediscover streams when a new strategy boots

log = logging.getLogger("cdc.translator")


# ─── Redis + PG setup ───────────────────────────────────────────────────────

def make_redis():
    return redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        decode_responses=False,
        socket_keepalive=True,
        socket_timeout=10,
        health_check_interval=30,
    )


def discover_streams(r: redis.Redis) -> list[bytes]:
    """SCAN for NT-core msgbus stream keys (one per running strategy)."""
    return list(r.scan_iter(match=STREAM_PATTERN.encode(), _type="STREAM", count=100))


def ensure_consumer_groups(r: redis.Redis, streams: Iterable[bytes]) -> None:
    """Create the consumer group on each stream if it doesn't exist.

    Idempotent — re-creating an existing group raises BUSYGROUP which we
    swallow.
    """
    for s in streams:
        try:
            r.xgroup_create(s, GROUP, id="0", mkstream=True)
            log.info("[cdc] created consumer group=%s on stream=%s", GROUP, s.decode())
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise


def heartbeat() -> None:
    HEARTBEAT_PATH.write_text(str(time.time()))


# ─── Main consume loop ──────────────────────────────────────────────────────

def consume_once(r: redis.Redis, conn, streams_arg: dict[bytes, bytes]) -> int:
    """Consume one batch of messages. Returns the number of acked messages."""
    entries = r.xreadgroup(
        GROUP, CONSUMER, streams_arg,
        block=5000, count=100,
    )
    if not entries:
        return 0

    acked = 0
    ack_ids: dict[bytes, list[bytes]] = {}
    with pg.cursor(conn) as cur:
        for stream, msgs in entries:
            for msg_id, fields in msgs:
                topic_bytes = fields.get(b"topic")
                payload_bytes = fields.get(b"payload")
                if topic_bytes is None or payload_bytes is None:
                    log.warning(
                        "[cdc] malformed message stream=%s id=%s fields=%s",
                        stream, msg_id, list(fields.keys()),
                    )
                    # Ack and skip — don't get stuck on a bad message.
                    ack_ids.setdefault(stream, []).append(msg_id)
                    continue
                try:
                    topic = topic_bytes.decode()
                    payload = decode(payload_bytes)
                    dispatch(topic, payload, cur)
                    ack_ids.setdefault(stream, []).append(msg_id)
                    acked += 1
                except Exception:
                    log.exception(
                        "[cdc] handler failed for topic=%s msg_id=%s — "
                        "halting batch (will redeliver)",
                        topic_bytes, msg_id,
                    )
                    # Don't ack — the next loop will redeliver this and
                    # any later messages in the batch via XPENDING.
                    conn.rollback()
                    return 0
        conn.commit()

    # Ack only after successful PG commit.
    for stream, ids in ack_ids.items():
        if ids:
            r.xack(stream, GROUP, *ids)
    return acked


def main_loop():
    r = make_redis()
    conn = pg.connect()
    streams: list[bytes] = []
    streams_arg: dict[bytes, bytes] = {}
    last_discovery = 0.0

    log.info("[cdc] starting (group=%s consumer=%s pattern=%s)",
             GROUP, CONSUMER, STREAM_PATTERN)

    while True:
        try:
            # Periodic stream rediscovery (new strategy may have come online).
            now = time.monotonic()
            if now - last_discovery > DISCOVERY_INTERVAL_SECS or not streams:
                new_streams = discover_streams(r)
                if set(new_streams) != set(streams):
                    log.info("[cdc] discovered %d streams: %s",
                             len(new_streams),
                             [s.decode() for s in new_streams])
                    ensure_consumer_groups(r, new_streams)
                    streams = new_streams
                    streams_arg = {s: b">" for s in streams}
                last_discovery = now

            heartbeat()

            if not streams:
                log.debug("[cdc] no streams yet; idling")
                time.sleep(2)
                continue

            acked = consume_once(r, conn, streams_arg)
            if acked > 0:
                log.debug("[cdc] acked %d messages", acked)
        except redis.ConnectionError:
            log.exception("[cdc] redis connection error; reconnecting in 5s")
            try:
                conn.rollback()
            except Exception:
                pass
            time.sleep(5)
            r = make_redis()
        except Exception as exc:  # noqa: BLE001
            log.exception("[cdc] unexpected error; pausing 5s: %s", exc)
            try:
                conn.rollback()
            except Exception:
                pass
            time.sleep(5)


def main():
    logging.basicConfig(
        level=os.environ.get("CDC_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    def shutdown(signum, _frame):
        log.info("[cdc] received signal=%s, exiting", signum)
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    main_loop()


if __name__ == "__main__":
    main()
