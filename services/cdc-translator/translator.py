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
from collections import OrderedDict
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
BATCH_COUNT = int(os.environ.get("CDC_BATCH_COUNT", "100"))
STREAM_PATTERN = os.environ.get(
    "CDC_STREAM_PATTERN", "trader-*:nautilus_msgbus"
)
HEARTBEAT_PATH = pathlib.Path("/tmp/cdc_translator_alive")
DISCOVERY_INTERVAL_SECS = 30  # rediscover streams when a new strategy boots
# Force-XACK threshold for messages that fail handler dispatch repeatedly.
# Without this, a poison message (persistent FK violation, schema mismatch)
# loops forever in the pending drain — failed > 0 keeps `continue` firing,
# new ">" messages never get read, but the heartbeat stays fresh so Docker
# reports the container healthy.
POISON_RETRY_LIMIT = int(os.environ.get("CDC_POISON_RETRY_LIMIT", "5"))
# Hard cap on the in-memory poison-counter. A pathological producer or a
# bug that loses the success-eviction path could otherwise grow the dict
# without bound across the translator's lifetime. Oldest entries are
# evicted FIFO when the cap is reached — they re-enter at retry=1 if they
# fail again, which is the same behaviour as a translator restart.
POISON_COUNTER_MAX = int(os.environ.get("CDC_POISON_COUNTER_MAX", "10000"))

# Module-level per-msg_id failure counter. Survives the lifetime of the
# translator process; a restart resets it (and the message will get fresh
# retries — that's fine, the limit is small relative to typical PEL size).
# Single-threaded access only — the consume loop is the sole writer.
import re as _re
_VALID_MSG_ID = _re.compile(rb"^\d+-\d+$")
_pending_fail_counts: "OrderedDict[bytes, int]" = OrderedDict()


def _bump_pending_fail(msg_id: bytes) -> int:
    """Increment and return the failure counter for `msg_id`, bounded by
    POISON_COUNTER_MAX. FIFO-evicts the oldest entry on overflow."""
    retries = _pending_fail_counts.get(msg_id, 0) + 1
    _pending_fail_counts[msg_id] = retries
    _pending_fail_counts.move_to_end(msg_id)
    while len(_pending_fail_counts) > POISON_COUNTER_MAX:
        _pending_fail_counts.popitem(last=False)
    return retries

# Topic prefixes published by NT-core that are NOT msgpack-encoded domain
# events. These get drained from the stream (XACK) without attempting to
# decode the payload — calling msgspec.msgpack.decode on a plain ASCII
# string would raise DecodeError every cycle and fire false-positive
# handler-failure alerts.
#
#   health:heartbeat  — NT-core MessageBus liveness signal. Payload is a
#                       plain ISO-8601 timestamp string. Published every
#                       nt.message_bus.heartbeat_interval_secs (AL-P2-DENG-004
#                       on s1-vd / s1-vd-v12-bidir).
SKIP_TOPIC_PREFIXES: tuple[str, ...] = (
    "health:",
)


def is_skip_topic(topic: str) -> bool:
    """Return True if a topic should be acked without decoding."""
    return topic.startswith(SKIP_TOPIC_PREFIXES)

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


def pg_connection_closed(conn) -> bool:
    return conn is None or getattr(conn, "closed", 1) != 0


def rollback_quietly(conn) -> None:
    if conn is None:
        return
    try:
        conn.rollback()
    except Exception:
        pass


def close_quietly(conn) -> None:
    if conn is None:
        return
    try:
        conn.close()
    except Exception:
        pass


def ensure_pg_connection(conn):
    if not pg_connection_closed(conn):
        return conn
    close_quietly(conn)
    log.warning("[cdc] PG connection closed; reconnecting")
    return pg.connect()


def stream_read_args(streams: Iterable[bytes], stream_id: bytes) -> dict[bytes, bytes]:
    return {s: stream_id for s in streams}


# ─── Main consume loop ──────────────────────────────────────────────────────

def consume_once(
    r: redis.Redis,
    conn,
    streams_arg: dict[bytes, bytes],
    *,
    block_ms: int = 5000,
    count: int = BATCH_COUNT,
) -> tuple[int, int]:
    """Consume one batch of messages. Returns (acked, failed)."""
    entries = r.xreadgroup(
        GROUP, CONSUMER, streams_arg,
        block=block_ms, count=count,
    )
    if not entries:
        return 0, 0

    acked = 0
    failed = 0
    ack_ids: dict[bytes, list[bytes]] = {}

    # Process each message in its own savepoint so a single bad event
    # doesn't poison the whole batch. We commit the batch at the end;
    # on per-message failure we rollback to the savepoint, log, and ack
    # the message anyway (it's broken on payload shape — redelivering
    # would just reproduce the same error every loop).
    for stream, msgs in entries:
        for msg_id, fields in msgs:
            topic_bytes = fields.get(b"topic")
            payload_bytes = fields.get(b"payload")
            if topic_bytes is None or payload_bytes is None:
                if fields:
                    log.warning(
                        "[cdc] malformed message stream=%s id=%s fields=%s",
                        stream, msg_id, list(fields.keys()),
                    )
                else:
                    log.debug(
                        "[cdc] acking tombstoned pending message stream=%s id=%s",
                        stream, msg_id,
                    )
                ack_ids.setdefault(stream, []).append(msg_id)
                acked += 1
                continue
            topic = topic_bytes.decode()
            if is_skip_topic(topic):
                # Non-domain MsgBus topic (e.g. health:heartbeat).
                # Drain from stream without decode/dispatch.
                ack_ids.setdefault(stream, []).append(msg_id)
                acked += 1
                continue
            # Defense-in-depth: Redis stream IDs are normally <ms>-<seq>, but
            # a malicious or malformed XADD could ship an id with characters
            # that break SAVEPOINT identifier syntax. Validate before use.
            if not _VALID_MSG_ID.match(msg_id):
                log.error(
                    "[cdc] rejecting malformed msg_id=%s on stream=%s — ack'd to skip",
                    msg_id, stream,
                )
                ack_ids.setdefault(stream, []).append(msg_id)
                failed += 1
                continue
            sp = f"sp_{msg_id.decode().replace('-', '_')}"
            try:
                with pg.cursor(conn) as cur:
                    cur.execute(f"SAVEPOINT {sp}")
                    # Decode first — malformed bytes are non-retriable; ACK to skip.
                    try:
                        payload = decode(payload_bytes)
                    except Exception:
                        cur.execute(f"RELEASE SAVEPOINT {sp}")
                        log.exception(
                            "[cdc] decode failed for topic=%s msg_id=%s — "
                            "malformed payload, ack'd to skip",
                            topic_bytes, msg_id,
                        )
                        ack_ids.setdefault(stream, []).append(msg_id)
                        failed += 1
                        continue
                    # Dispatch — DB/handler failures are retriable; do NOT ACK.
                    # …unless we've hit POISON_RETRY_LIMIT consecutive failures
                    # on this exact msg_id, in which case we force-ACK and emit
                    # an ERROR. Without this, a single message that always fails
                    # its handler (persistent FK violation, schema mismatch)
                    # would loop forever in the pending drain — heartbeat stays
                    # fresh, Docker reports healthy, but the fleet's new events
                    # accumulate behind it with zero forward progress.
                    try:
                        dispatch(topic, payload, cur)
                        cur.execute(f"RELEASE SAVEPOINT {sp}")
                        ack_ids.setdefault(stream, []).append(msg_id)
                        acked += 1
                        _pending_fail_counts.pop(msg_id, None)
                    except Exception:
                        cur.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                        cur.execute(f"RELEASE SAVEPOINT {sp}")
                        retries = _bump_pending_fail(msg_id)
                        if retries >= POISON_RETRY_LIMIT:
                            log.error(
                                "[cdc] poison message msg_id=%s topic=%s on "
                                "stream=%s failed %d times — force-acking; "
                                "payload=%r",
                                msg_id, topic_bytes, stream, retries, payload,
                            )
                            ack_ids.setdefault(stream, []).append(msg_id)
                            _pending_fail_counts.pop(msg_id, None)
                            failed += 1
                        else:
                            log.exception(
                                "[cdc] handler failed for topic=%s msg_id=%s "
                                "(retry %d/%d) — rolled back, leaving pending",
                                topic_bytes, msg_id, retries, POISON_RETRY_LIMIT,
                            )
                            failed += 1
            except Exception:
                # Savepoint manipulation itself failed — likely a connection
                # error. Bail out, reset, retry the whole batch.
                log.exception("[cdc] savepoint plumbing failed; rolling back batch")
                rollback_quietly(conn)
                return 0, failed

    try:
        conn.commit()
    except Exception:
        log.exception("[cdc] commit failed; rolling back batch (will redeliver)")
        rollback_quietly(conn)
        return 0, failed

    for stream, ids in ack_ids.items():
        if ids:
            r.xack(stream, GROUP, *ids)
    return acked, failed


def main_loop():
    r = make_redis()
    conn = None
    streams: list[bytes] = []
    new_streams_arg: dict[bytes, bytes] = {}
    pending_streams_arg: dict[bytes, bytes] = {}
    last_discovery = 0.0

    log.info("[cdc] starting (group=%s consumer=%s pattern=%s)",
             GROUP, CONSUMER, STREAM_PATTERN)

    while True:
        try:
            conn = ensure_pg_connection(conn)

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
                    new_streams_arg = stream_read_args(streams, b">")
                    pending_streams_arg = stream_read_args(streams, b"0")
                last_discovery = now

            heartbeat()

            if not streams:
                log.debug("[cdc] no streams yet; idling")
                time.sleep(2)
                continue

            # Drain this consumer's pending entries first. A PG disconnect
            # after XREADGROUP but before XACK leaves events in Redis' PEL;
            # reading only ">" would skip those indefinitely.
            acked, failed = consume_once(
                r, conn, pending_streams_arg, block_ms=1, count=BATCH_COUNT
            )
            if acked > 0 or failed > 0:
                log.info("[cdc] pending batch acked=%d failed=%d", acked, failed)
                continue

            acked, failed = consume_once(r, conn, new_streams_arg)
            if acked > 0 or failed > 0:
                log.info("[cdc] batch acked=%d failed=%d", acked, failed)
        except redis.ConnectionError:
            log.exception("[cdc] redis connection error; reconnecting in 5s")
            rollback_quietly(conn)
            time.sleep(5)
            r = make_redis()
        except Exception as exc:  # noqa: BLE001
            log.exception("[cdc] unexpected error; pausing 5s: %s", exc)
            if pg_connection_closed(conn):
                conn = None
            else:
                rollback_quietly(conn)
            time.sleep(5)


def main():
    logging.basicConfig(
        level=os.environ.get("CDC_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # Fail fast on misconfiguration. A missing POSTGRES_* var would
    # otherwise surface as a KeyError inside the retry loop, where the
    # heartbeat keeps refreshing and Docker reports healthy.
    try:
        pg.validate_env()
    except RuntimeError as exc:
        log.error("%s", exc)
        sys.exit(1)

    def shutdown(signum, _frame):
        log.info("[cdc] received signal=%s, exiting", signum)
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    main_loop()


if __name__ == "__main__":
    main()
