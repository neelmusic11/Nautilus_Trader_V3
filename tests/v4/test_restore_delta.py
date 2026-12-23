"""Synthetic restore proof comparisons only. Do not run the restore wrapper."""

from copy import deepcopy
from hashlib import sha256
import json

import pytest

from nui.sdk.restore_delta import compare_restore


GROUPS = ("assets", "cashflows", "fees", "fills", "funding", "orders", "wallets")


def encode(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("ascii")


def digest(raw):
    return sha256(raw).hexdigest()


def row(label, at):
    return {"id": digest(label.encode()), "sha256": digest(encode(label)), "at_ms": at}


@pytest.fixture
def evidence():
    scope = {key: digest(key.encode()) for key in (
        "attempt", "manifest", "source", "account", "epoch", "schema", "backup",
        "quiescence", "active", "target", "pre_restore_snapshot",
    )}
    before = {g: [row(g + "1", 90), row(g + "2", 100)] for g in GROUPS}
    delta = {g: [before[g][-1], row(g + "3", 100), row(g + "4", 110)] for g in GROUPS}
    binding = {
        "scope": scope, "backup_ms": 100, "through_ms": 110,
        "stops": {digest(b"A"): "PAUSED", digest(b"B"): "KILLED"},
        "uncertain_commands": [],
    }
    source = {**binding, "before": before, "delta": delta}
    target = {
        **deepcopy(binding),
        "rows": {g: before[g] + delta[g][1:] for g in GROUPS},
    }
    return source, deepcopy(target)


def check(source, target):
    raw, seen = encode(source), encode(target)
    return compare_restore(raw, digest(raw), seen, digest(seen))


def test_boundary_overlap_and_new_facts_in_same_millisecond(evidence):
    source, target = evidence
    result = check(source, target)
    assert result == {
        "source_sha256": digest(encode(source)), "target_sha256": digest(encode(target)),
        "appended": dict.fromkeys(GROUPS, 2),
        "entry_admission": "DENY", "restore_authorized": False,
    }


def test_explicit_empty_component_allowed(evidence):
    source, target = evidence
    source["before"]["fees"] = source["delta"]["fees"] = target["rows"]["fees"] = []
    assert check(source, target)["appended"]["fees"] == 0


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("change", [
    "missing_before", "missing_delta", "missing_target", "lost_old", "lost_boundary",
    "lost_new", "lost_overlap", "rewritten", "duplicate", "additional", "conflict",
    "reordered", "too_early", "future", "invalid_digest",
])
def test_incomplete_or_changed_facts_denied_after_repin(evidence, group, change):
    source, target = evidence
    rows = target["rows"][group]
    delta = source["delta"][group]
    if change == "missing_before":
        del source["before"][group]
    elif change == "missing_delta":
        del source["delta"][group]
    elif change == "missing_target":
        del target["rows"][group]
    elif change == "lost_old":
        rows.pop(0)
    elif change == "lost_boundary":
        rows.pop(2)
    elif change == "lost_new":
        rows.pop()
    elif change == "lost_overlap":
        delta.pop(0)
    elif change == "rewritten":
        rows[1]["sha256"] = digest(b"rewrite")
    elif change == "duplicate":
        delta.append(delta[-1])
    elif change == "additional":
        rows.append(row("extra", 110))
    elif change == "conflict":
        delta[0] = {**delta[0], "sha256": digest(b"changed")}
    elif change == "reordered":
        rows.reverse()
    elif change == "too_early":
        delta[-1]["at_ms"] = rows[-1]["at_ms"] = 99
    elif change == "future":
        delta[-1]["at_ms"] = rows[-1]["at_ms"] = 111
    elif change == "invalid_digest":
        delta[-1]["sha256"] = rows[-1]["sha256"] = "0" * 64
    with pytest.raises(ValueError):
        check(source, target)


@pytest.mark.parametrize("key", [
    "attempt", "manifest", "source", "account", "epoch", "schema", "backup",
    "quiescence", "active", "target", "pre_restore_snapshot",
])
def test_cross_attempt_mix(evidence, key):
    source, target = evidence
    target["scope"][key] = digest(b"other")
    with pytest.raises(ValueError):
        check(source, target)


@pytest.mark.parametrize("change", [
    "same_database", "cleared_stop", "weakened_stop", "no_stops", "auto_resume",
    "unknown", "commands", "stale", "wrong_window", "no_window", "boolean", "extra",
])
def test_unsafe_or_missing_proof(evidence, change):
    source, target = evidence
    if change == "cleared_stop":
        target["stops"].clear()
    elif change == "weakened_stop":
        target["stops"][digest(b"B")] = "PAUSED"
    elif change == "wrong_window":
        target["backup_ms"] -= 1
    else:
        for doc in evidence:
            if change == "same_database":
                doc["scope"]["target"] = doc["scope"]["active"]
            elif change == "no_stops":
                doc["stops"].clear()
            elif change == "auto_resume":
                doc["stops"][digest(b"B")] = "RUNNING"
            elif change == "unknown":
                del doc["uncertain_commands"]
            elif change == "commands":
                doc["uncertain_commands"] = ["unresolved"]
            elif change == "stale":
                doc["through_ms"] = 90
            elif change == "no_window":
                doc["through_ms"] = doc["backup_ms"]
            elif change == "boolean":
                doc["backup_ms"] = True
            elif change == "extra":
                doc["resume"] = True
    with pytest.raises(ValueError):
        check(source, target)


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("bad", ["pin", "duplicate", "whitespace", "non_object"])
def test_strict_pinned_documents(evidence, side, bad):
    raw = list(map(encode, evidence))
    if bad == "duplicate":
        raw[side] = b'{"backup_ms":1,' + raw[side][1:]
    elif bad == "whitespace":
        raw[side] += b" "
    elif bad == "non_object":
        raw[side] = b"null"
    pins = list(map(digest, raw))
    if bad == "pin":
        pins[side] = digest(b"other")
    with pytest.raises(ValueError):
        compare_restore(raw[0], pins[0], raw[1], pins[1])


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("order", [(1, 0, 2, 3), (0, 2, 1, 3), (2, 0, 1, 3)])
def test_inclusive_delta_preserves_boundary_journal_order(evidence, group, order):
    source, target = evidence
    overlap = row(group + "0", 100)
    source["before"][group].insert(0, overlap)
    target["rows"][group].insert(0, overlap)
    original = [overlap] + source["delta"][group]
    source["delta"][group] = [original[i] for i in order]
    with pytest.raises(ValueError):
        check(source, target)


def test_journal_order_need_not_match_timestamp_order(evidence):
    source, target = evidence
    for group in GROUPS:
        source["before"][group].reverse()
        target["rows"][group][:2] = source["before"][group]
        source["delta"][group][1:] = reversed(source["delta"][group][1:])
        target["rows"][group][2:] = source["delta"][group][1:]
    assert check(source, target)["appended"] == dict.fromkeys(GROUPS, 2)


def test_target_only_pre_boundary_insertion(evidence):
    source, target = evidence
    target["rows"]["fills"].insert(2, row("inserted", 99))
    with pytest.raises(ValueError):
        check(source, target)
