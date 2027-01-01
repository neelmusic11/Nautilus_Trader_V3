"""Exercise PF10.3 alert delivery locally, without any transport or credentials."""

from dataclasses import replace

import pytest

from nui.sdk.release_monitoring import assess_monitoring
from nui.sdk.synthetic_alerts import SyntheticRelay
from tests.v4.test_release_monitoring import NOW, sample  # noqa: F401


@pytest.fixture
def evidence(sample):  # noqa: F811
    return sample


@pytest.fixture
def incident(evidence):
    evidence["capture"]["services"]["health-monitor"]["ready"] = False
    evidence["capture"]["backup_ms"] = NOW
    return assess_monitoring(**evidence)


def outcome(evidence, relay, at):
    receipt = relay.receipt(at)
    report = assess_monitoring(**{**evidence, "now_ms": at}, alert=receipt)
    assert report["health"]["entry_admission"] == "DENY"
    assert report["findings"] and report["release_eligible"] is False
    return report["alert_outcome"]


def test_delivery_ack_and_escalation_must_be_observed(evidence, incident):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 1000)
    assert outcome(evidence, relay, NOW) == "DENY_DELIVERY_UNVERIFIED"
    primary = relay.receive("primary", NOW + 1)
    assert primary.alert_id == incident["alert_id"]
    assert outcome(evidence, relay, NOW + 1) == "DENY_ACKNOWLEDGEMENT_REQUIRED"
    relay.acknowledge(primary, NOW + 2)
    assert outcome(evidence, relay, NOW + 2) == "DENY_ESCALATION_REQUIRED"
    secondary = relay.receive("escalation", NOW + 3)
    assert secondary.alert_id == primary.alert_id
    assert secondary.receipt_id != primary.receipt_id
    assert outcome(evidence, relay, NOW + 3) == "VERIFIED"
    assert relay.receipt(NOW + 4)["delivery_attempts"] == [{
        "channel": "synthetic", "receipt_id": primary.receipt_id, "result": "delivered",
    }]
    assert "services" not in repr(primary)
    assert "health-monitor" not in repr(relay.receipt(NOW + 4))


def test_critical_escalation_is_available_if_primary_does_not_receive(evidence, incident):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 50)
    relay.receive("escalation", NOW)
    assert outcome(evidence, relay, NOW + 100) == "DENY_DELIVERY_UNVERIFIED"


@pytest.mark.parametrize("case", ["wrong_incident", "wrong_receipt", "other_run", "escalation", "late"])
def test_ack_cannot_be_substituted_or_backdated(evidence, incident, case):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 100)
    primary = relay.receive("primary", NOW)
    secondary = relay.receive("escalation", NOW + 1)
    candidate = {
        "wrong_incident": replace(primary, alert_id="f" * 64),
        "wrong_receipt": replace(primary, receipt_id="e" * 64),
        "other_run": SyntheticRelay(incident, deadline_ms=NOW + 100).receive("primary", NOW),
        "escalation": secondary,
        "late": primary,
    }[case]
    with pytest.raises(ValueError):
        relay.acknowledge(candidate, NOW + (101 if case == "late" else 2))
    assert outcome(evidence, relay, NOW + 102) == "DENY_ACKNOWLEDGEMENT_REQUIRED"
    with pytest.raises(ValueError):
        relay.acknowledge(primary, NOW + 1)


def test_one_shot_delivery_and_explicit_ack(evidence, incident):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 100)
    primary = relay.receive("primary", NOW)
    with pytest.raises(ValueError):
        relay.receive("primary", NOW)
    relay.acknowledge(primary, NOW + 100)
    with pytest.raises(ValueError):
        relay.acknowledge(primary, NOW + 100)
    relay.receive("escalation", NOW + 100)
    assert outcome(evidence, relay, NOW + 200) == "VERIFIED"


@pytest.mark.parametrize("deadline", [False, NOW, NOW - 1, NOW + 0.5, 2**53])
def test_monotonic_deadlines(incident, deadline):
    with pytest.raises(ValueError):
        SyntheticRelay(incident, deadline_ms=deadline)


@pytest.mark.parametrize("key,value", [
    ("alert_id", None), ("alert_id", "f" * 63), ("findings", []),
    ("host_verified", True), ("release_eligible", True), ("contract", "other"),
    ("alert_outcome", "VERIFIED"),
])
def test_only_open_synthetic_incidents(incident, key, value):
    incident[key] = value
    with pytest.raises(ValueError):
        SyntheticRelay(incident, deadline_ms=NOW + 20)


def test_no_external_or_duplicate_targets(incident):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 100)
    with pytest.raises(ValueError):
        relay.receive("telegram", NOW)
    with pytest.raises(ValueError):
        relay.receive("primary", NOW - 1)
    relay.receive("escalation", NOW + 10)
    with pytest.raises(ValueError):
        relay.receipt(NOW + 9)
    returned = relay.receipt(NOW + 10)
    returned["escalation"].clear()
    assert relay.receipt(NOW + 10)["escalation"]


def test_duplicate_generated_receipt_denied(monkeypatch, incident):
    from uuid import UUID

    monkeypatch.setattr("nui.sdk.synthetic_alerts.uuid4", lambda: UUID(int=1))
    relay = SyntheticRelay(incident, deadline_ms=NOW + 20)
    primary = relay.receive("primary", NOW)
    relay.acknowledge(primary, NOW)
    with pytest.raises(ValueError):
        relay.receive("escalation", NOW)
    assert relay.receipt(NOW)["escalation"] == []


def test_changed_capture_and_copied_receipt(evidence, incident):
    relay = SyntheticRelay(incident, deadline_ms=NOW + 20)
    primary = relay.receive("primary", NOW)
    relay.receive("escalation", NOW)
    with pytest.raises(ValueError):
        relay.receive("escalation", NOW)
    with pytest.raises(ValueError):
        relay.acknowledge(replace(primary), NOW)
    relay.acknowledge(primary, NOW)
    evidence["capture"]["venue_access"] = True
    assert outcome(evidence, relay, NOW) == "DENY_UNRELATED_ALERT"
