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


_PRESERVED = ("settings", "catalogs", "permissions", "protected_storage_receipt")
_STRATEGY = (
    "package", "version", "parameters", "effective_config", "checkpoint",
    "state", "account", "permissions",
)


@pytest.fixture
def upgrade(evidence):
    source, target = evidence
    saved = {key: digest(key.encode()) for key in _PRESERVED}
    saved["strategies"] = {
        identity: {key: digest((identity + key).encode()) for key in _STRATEGY}
        for identity in source["stops"]
    }
    saved["strategies"][digest(b"A")]["account"] = source["scope"]["account"]
    source["original"] = saved
    source["archived"] = deepcopy(saved)
    target["recovered"] = deepcopy(saved)
    return source, target


def _upgrade(source, target, wrong=None):
    from nui.sdk import restore_delta

    raw, seen = encode(source), encode(target)
    return restore_delta.compare_upgrade_restore(
        raw, digest(raw) if wrong != "source" else digest(b"wrong"),
        seen, digest(seen) if wrong != "target" else digest(b"wrong"),
    )


def test_upgrade_preservation_never_authorizes(upgrade):
    source, target = upgrade
    assert _upgrade(source, target) == {
        "source_sha256": digest(encode(source)), "target_sha256": digest(encode(target)),
        "appended": dict.fromkeys(GROUPS, 2),
        "entry_admission": "DENY", "restore_authorized": False,
        "preservation_checked": True, "upgrade_authorized": False,
    }
    with pytest.raises(ValueError):
        check(source, target)


_INVENTORY_KEYS = (*_PRESERVED, "strategies", *("strategy." + k for k in _STRATEGY))


@pytest.mark.parametrize("key", _INVENTORY_KEYS)
def test_upgrade_rejects_same_omission_at_all_stages(upgrade, key):
    source, target = upgrade
    for data in (source["original"], source["archived"], target["recovered"]):
        if key.startswith("strategy."):
            del data["strategies"][digest(b"B")][key.split(".")[1]]
        else:
            del data[key]
    with pytest.raises(ValueError):
        _upgrade(source, target)


@pytest.mark.parametrize("stage", ["original", "archived", "recovered"])
@pytest.mark.parametrize("key", _INVENTORY_KEYS)
@pytest.mark.parametrize("change", ["missing", "different"])
def test_upgrade_preservation_requires_each_value(upgrade, stage, key, change):
    source, target = upgrade
    data = (target if stage == "recovered" else source)[stage]
    if "." in key:
        data = data["strategies"][digest(b"B")]
        key = key.split(".")[1]
    if change == "missing":
        del data[key]
    else:
        data[key] = digest(b"changed")
    with pytest.raises(ValueError):
        _upgrade(source, target)


@pytest.mark.parametrize("case", [
    "missing-stage", "extra", "extra-field", "missing-strategy", "extra-strategy",
    "duplicate-account", "other-scope", "zero", "malformed", "invalid-version",
    "source", "target", "lost-delta", "stop", "uncertain", "cross-attempt",
])
def test_upgrade_rejects_matching_invalid_inventories_and_failed_replay(upgrade, case):
    source, target = upgrade
    for data in (source["original"], source["archived"], target["recovered"]):
        fleet = data["strategies"]
        a, b = fleet[digest(b"A")], fleet[digest(b"B")]
        if case == "extra":
            data["other"] = digest(b"other")
        elif case == "extra-field":
            b["other"] = digest(b"other")
        elif case == "missing-strategy":
            del fleet[digest(b"B")]
        elif case == "extra-strategy":
            fleet[digest(b"C")] = {**a, "account": digest(b"C account")}
        elif case == "duplicate-account":
            b["account"] = a["account"]
        elif case == "other-scope":
            a["account"] = digest(b"elsewhere")
        elif case == "zero":
            data["settings"] = "0" * 64
        elif case == "malformed":
            data["permissions"] = True
        elif case == "invalid-version":
            b["version"] = None
    if case == "missing-stage":
        del target["recovered"]
    elif case == "lost-delta":
        target["rows"]["fills"].pop()
    elif case == "stop":
        target["stops"][digest(b"B")] = "PAUSED"
    elif case == "uncertain":
        source["uncertain_commands"] = target["uncertain_commands"] = ["pending"]
    elif case == "cross-attempt":
        target["scope"]["attempt"] = digest(b"other")
    with pytest.raises(ValueError):
        _upgrade(source, target, case)


def test_upgrade_requires_more_than_legacy_match(evidence):
    assert check(*evidence)["entry_admission"] == "DENY"
    with pytest.raises(ValueError):
        _upgrade(*evidence)


@pytest.fixture
def fleet_cut(upgrade):
    source, _ = upgrade
    original = source["original"]
    accounts = {}
    pairs = []
    for name in (b"A", b"B"):
        account = original["strategies"][digest(name)]["account"]
        accounts[account] = {"epoch": digest(name + b"epoch"), "source": digest(name + b"source")}
        pair = deepcopy(upgrade)
        for doc in pair:
            doc["scope"].update(account=account, **accounts[account])
        # Include distinct, independently captured economic facts for each account.
        pair[0]["delta"]["fees"][-1] = row(name.decode() + "-fee", 110)
        pair[1]["rows"]["fees"][-1] = deepcopy(pair[0]["delta"]["fees"][-1])
        accounts[account]["source_sha256"] = digest(encode(pair[0]))
        accounts[account]["target_sha256"] = digest(encode(pair[1]))
        pairs.append(pair)
    reference = {
        "scope": {key: source["scope"][key] for key in (
            "attempt", "manifest", "schema", "backup", "quiescence", "active", "target",
            "pre_restore_snapshot",
        )},
        "inventory_sha256": digest(encode(original)),
        "backup_ms": 100, "through_ms": 110, "stops": deepcopy(source["stops"]),
        "accounts": accounts,
    }
    return pairs, reference


def _fleet(pairs, reference):
    from nui.sdk import restore_delta

    check_fleet = getattr(restore_delta, "compare_upgrade_fleet", None)
    assert callable(check_fleet), "missing whole-fleet preservation check"
    inputs = tuple(
        (encode(s), digest(encode(s)), encode(t), digest(encode(t))) for s, t in pairs
    )
    return check_fleet(inputs, expected_sha256=digest(encode(reference)))


def test_upgrade_fleet_exact_coverage_without_authority(fleet_cut):
    pairs, reference = fleet_cut
    assert _fleet(pairs[::-1], reference) == {
        "fleet_sha256": digest(encode(reference)),
        "accounts": {s["scope"]["account"]: _upgrade(s, t) for s, t in pairs},
        "entry_admission": "DENY", "restore_authorized": False, "upgrade_authorized": False,
    }


@pytest.mark.parametrize("failure", [
    "empty", "partial", "duplicate", "extra", "bad-replay", "missing-stop", "different-copy",
])
def test_upgrade_fleet_rejects_incomplete_capture(fleet_cut, failure):
    pairs, ref = fleet_cut
    if failure == "empty":
        pairs.clear()
    elif failure == "partial":
        pairs.pop()
        # Even an independent list with the same omission conflicts with the inventory.
        del ref["accounts"][next(reversed(ref["accounts"]))]
    elif failure == "duplicate":
        pairs[1] = pairs[0]
    elif failure == "extra":
        pairs.append(pairs[1])
    elif failure == "bad-replay":
        pairs[1][1]["rows"]["fees"].pop()
    elif failure == "missing-stop":
        for doc in pairs[1]:
            doc["stops"][digest(b"B")] = "PAUSED"
    else:
        s, t = pairs[1]
        for saved in (s["original"], s["archived"], t["recovered"]):
            saved["settings"] = digest(b"other")
    if failure in ("bad-replay", "missing-stop", "different-copy"):
        # Refresh document pins only. The shared inventory and stops remain
        # independently anchored, and replay must still cover every fee.
        s, t = pairs[1]
        ref["accounts"][s["scope"]["account"]].update(
            source_sha256=digest(encode(s)), target_sha256=digest(encode(t)),
        )
        if failure != "bad-replay":
            assert _upgrade(s, t)["preservation_checked"]
    with pytest.raises(ValueError):
        _fleet(pairs, ref)


@pytest.mark.parametrize("field", [
    "attempt", "manifest", "schema", "backup", "quiescence", "active", "target",
    "pre_restore_snapshot", "backup_ms", "through_ms",
])
def test_upgrade_fleet_rejects_mixed_cut_despite_individual_matches(fleet_cut, field):
    pairs, ref = fleet_cut
    for doc in pairs[1]:
        if field == "through_ms":
            doc[field] += 1
        elif field == "backup_ms":
            doc[field] += 1
            for group, rows in doc.get("delta", {}).items():
                # Both facts at 100 now belong to the backup before 101.
                doc["before"][group].append(rows[1])
                del rows[:2]
        else:
            doc["scope"][field] = digest(b"elsewhere")
    for s, t in pairs:
        assert _upgrade(s, t)["preservation_checked"]
        entry = ref["accounts"][s["scope"]["account"]]
        entry.update(source_sha256=digest(encode(s)), target_sha256=digest(encode(t)))
    with pytest.raises(ValueError):
        _fleet(pairs, ref)


@pytest.mark.parametrize("change", [
    "account", "epoch", "source", "inventory", "quiescence", "attempt", "stop", "cutoff",
])
def test_upgrade_fleet_requires_independent_reference(fleet_cut, change):
    pairs, ref = fleet_cut
    accounts = ref["accounts"]
    if change == "account":
        accounts[digest(b"other")] = accounts.pop(next(iter(accounts)))
    elif change in ("epoch", "source"):
        next(iter(accounts.values()))[change] = digest(b"other")
    elif change == "inventory":
        ref["inventory_sha256"] = digest(b"other")
    elif change == "stop":
        ref["stops"][digest(b"B")] = "PAUSED"
    elif change == "cutoff":
        ref["through_ms"] += 1
    else:
        ref["scope"][change] = digest(b"other")
    with pytest.raises(ValueError):
        _fleet(pairs, ref)


@pytest.mark.parametrize("change", ["omit", "swap", "source_sha256", "target_sha256"])
def test_upgrade_fleet_binds_account_records(fleet_cut, change):
    pairs, ref = fleet_cut
    s, t = pairs[1]
    if change == "omit":
        s["delta"]["fees"].pop()
        t["rows"]["fees"].pop()
    elif change == "swap":
        a, b = pairs[0]
        for left, right in ((s["delta"], a["delta"]), (t["rows"], b["rows"])):
            left["fees"], right["fees"] = right["fees"], left["fees"]
    else:
        ref["accounts"][s["scope"]["account"]][change] = digest(b"wrong")
    for source, target in pairs:
        assert _upgrade(source, target)["preservation_checked"]
    with pytest.raises(ValueError):
        _fleet(pairs, ref)


@pytest.mark.parametrize("bad", ["outer", "inner", "short", "source", "target", "pin"])
def test_upgrade_fleet_rejects_malformed_or_unpinned_inputs(fleet_cut, bad):
    from nui.sdk import restore_delta

    pairs, ref = fleet_cut
    pin = digest(encode(ref))
    records = []
    for s, t in pairs:
        records.append((encode(s), digest(encode(s)), encode(t), digest(encode(t))))
    if bad == "inner":
        records[1] = list(records[1])
    elif bad == "short":
        records[1] = records[1][:3]
    elif bad == "pin":
        pin = None
    elif bad in ("source", "target"):
        changed = list(records[1])
        changed[1 if bad == "source" else 3] = digest(b"wrong")
        records[1] = tuple(changed)
    with pytest.raises(ValueError):
        restore_delta.compare_upgrade_fleet(
            records if bad == "outer" else tuple(records), expected_sha256=pin,
        )
