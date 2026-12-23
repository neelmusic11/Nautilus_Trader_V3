"""Compare pinned, redacted PF6.4 inventories; never authorize a restore.

The caller supplies trusted pins from independent evidence collectors. Row IDs
are stable per category and the row digest binds the whole normalized fact,
including its economic postings. Ordered deltas cover the *inclusive* backup
millisecond through the independently verified capture boundary.
"""

import hashlib
import json
import re


_GROUPS = ("assets", "cashflows", "fees", "fills", "funding", "orders", "wallets")
_SCOPE = {
    "attempt", "manifest", "source", "account", "epoch", "schema", "backup",
    "quiescence", "active", "target", "pre_restore_snapshot",
}
_BINDING = {"scope", "backup_ms", "through_ms", "stops", "uncertain_commands"}


def _require(ok):
    if not ok:
        raise ValueError("restore evidence incomplete or contradictory")


def _digest(value):
    return (type(value) is str and value != "0" * 64
            and re.fullmatch("[0-9a-f]{64}", value) is not None)


def _document(raw, pin, inventories):
    _require(type(raw) is bytes and 0 < len(raw) <= 16 * 1024 * 1024)
    _require(_digest(pin) and hashlib.sha256(raw).hexdigest() == pin)
    try:
        doc = json.loads(raw.decode("ascii"))
        canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, RecursionError):
        raise ValueError("invalid restore document") from None
    _require(canonical.encode("ascii") == raw)
    _require(type(doc) is dict and doc.keys() == _BINDING | inventories)
    scope = doc["scope"]
    _require(type(scope) is dict and scope.keys() == _SCOPE)
    _require(all(map(_digest, scope.values())) and scope["active"] != scope["target"])
    start, end = doc["backup_ms"], doc["through_ms"]
    _require(type(start) is int and type(end) is int and 0 < start < end < 2**53)
    stops = doc["stops"]
    _require(type(stops) is dict and stops and doc["uncertain_commands"] == [])
    _require(all(_digest(k) and v in ("PAUSED", "KILLED") for k, v in stops.items()))
    for key in inventories:
        _require(type(doc[key]) is dict and doc[key].keys() == set(_GROUPS))
    return doc


def _index(rows, start, end):
    _require(type(rows) is list)
    index = {}
    for row in rows:
        _require(type(row) is dict and row.keys() == {"id", "sha256", "at_ms"})
        _require(_digest(row["id"]) and _digest(row["sha256"]))
        _require(type(row["at_ms"]) is int and start <= row["at_ms"] <= end)
        _require(row["id"] not in index)
        index[row["id"]] = row
    return index


def compare_restore(source_raw: bytes, source_pin: str, target_raw: bytes, target_pin: str) -> dict:
    """Check source prefix and exact append order, rejecting ambiguous evidence."""
    source = _document(source_raw, source_pin, {"before", "delta"})
    target = _document(target_raw, target_pin, {"rows"})
    _require(all(source[key] == target[key] for key in _BINDING))
    boundary, end = source["backup_ms"], source["through_ms"]
    appended = {}
    for group in _GROUPS:
        before = _index(source["before"][group], 1, boundary)
        delta = _index(source["delta"][group], boundary, end)
        rows = target["rows"][group]
        _index(rows, 1, end)
        # The two ordered views must agree, including the *relative*
        # position of every overlap. Journal order is not timestamp order.
        _require(rows[:len(before)] == list(before.values()))
        _require(all(row["at_ms"] >= boundary for row in rows[len(before):]))
        _require([row for row in rows if row["at_ms"] >= boundary] == list(delta.values()))
        appended[group] = len(rows) - len(before)
    return {
        "source_sha256": source_pin, "target_sha256": target_pin, "appended": appended,
        "entry_admission": "DENY", "restore_authorized": False,
    }
