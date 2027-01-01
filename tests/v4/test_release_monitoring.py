"""PF10.3 checks redacted evidence, never Docker, DB or alert transports."""

import hashlib
from pathlib import Path

import pytest
import yaml

from ntv4.validation.canonical import canonical_json_bytes
from nui.sdk.release_monitoring import assess_monitoring

TEMPLATE = Path(__file__).resolve().parents[2] / "deploy/v4/compose.release.yml"
SERVICES = yaml.safe_load(TEMPLATE.read_bytes())["services"]
NOW = 1_800_000_000_000
# Derive the oracle from Compose, not the evaluator's inventory.
LINKS = {
    (consumer, target)
    for consumer, config in SERVICES.items() if consumer != "migrate"
    for target, gate in config.get("depends_on", {}).items()
    if gate["condition"] == "service_healthy"
} | {
    (consumer, "postgres") for consumer, config in SERVICES.items()
    if "migrate" in config.get("depends_on", {})
}


def pin(data):
    return hashlib.sha256(canonical_json_bytes(data)).hexdigest()


@pytest.fixture
def sample():
    manifest = {
        "schema": "nt-v4-core-integrity/1", "scope": "synthetic-core",
        "strategies": [], "images": {},
    }
    rows = {}
    observed = {}
    for name, service in SERVICES.items():
        repo = service["image"].split("@")[0]
        role = repo.split("/nt-v4-")[1]
        digest = "sha256:" + pin(role)
        manifest["images"][role] = {"repository": repo, "digest": digest}
        rows[name] = {
            "id": pin(name), "image": repo + "@" + digest, "image_id": "sha256:" + pin(repo),
            "writer": name in {
                "manager", "supervisor", "ingestion", "strategy", "backup-scheduler",
                "recovery-worker", "accounting-coordinator", "spot-accounting-coordinator",
            },
        }
        observed[name] = {
            **rows[name], "observed_ms": NOW, "log_ms": NOW, "restart": "no",
            "restarts": 0, "state": "running", "ready": True, "exit_code": None,
        }
    observed["migrate"].update(state="exited", ready=False, exit_code=0)
    baseline = {"project": "synthetic", "manifest_sha256": pin(manifest), "services": rows}
    links = {
        f"{source}:{target}": {
            "source_id": rows[source]["id"], "target_id": rows[target]["id"],
            "observed_ms": NOW, "reachable": True,
        }
        for source, target in LINKS
    }
    capture = {
        "dependencies": links,
        "baseline_sha256": pin(baseline), "at_ms": NOW, "services": observed,
        "authority": "DISABLED", "strategies": [], "venue_access": False,
        "auto_remediation": False, "backup_ms": NOW - 300_000,
        "freshness_ms": dict.fromkeys(["command", "recovery", "accounting", "market_data"], NOW),
        "free_percent": dict.fromkeys(["logs", "pgdata", "catalog", "backups"], 40),
        "rate_remaining_percent": 50,
    }
    return dict(
        manifest=manifest, baseline=baseline, baseline_sha256=pin(baseline),
        capture=capture, now_ms=NOW,
    )


def test_dependency_inventory_required_even_when_every_service_is_ready(sample):
    assert len(LINKS) == 16
    del sample["capture"]["dependencies"]
    report = assess_monitoring(**sample)
    assert "dependencies" in report["findings"]
    assert report["health"]["probes"]["liveness"] == "healthy"
    assert report["health"]["probes"]["readiness"] == "not_ready"


@pytest.mark.parametrize("link", [f"{src}:{dst}" for src, dst in sorted(LINKS)])
@pytest.mark.parametrize("change", [
    None, {"reachable": False}, {"reachable": 1},
    {"observed_ms": NOW - 10_000}, {"observed_ms": NOW + 1},
    {"source_id": pin("unrelated")}, {"target_id": pin("unrelated")},
    {"detail": "sensitive"},
])
def test_dependency_failure_blocks_readiness_not_liveness(sample, link, change):
    paths = sample["capture"]["dependencies"]
    if change is None:
        del paths[link]
    else:
        paths[link].update(change)
    report = assess_monitoring(**sample)
    assert "dependency:" + link in report["findings"]
    assert report["health"]["probes"] == {
        "liveness": "healthy", "readiness": "not_ready", "trading_readiness": "not_ready",
    }
    assert report["health"]["entry_admission"] == "DENY"
    assert report["alert_outcome"] == "MISSING" and report["alert_id"]
    assert "sensitive" not in str(report)


@pytest.mark.parametrize("lag,ready", [(4999, True), (5000, False), (-1, False)])
def test_dependency_fresh_at_capture_and_evaluation(sample, lag, ready):
    sample["now_ms"] += 5000
    sample["capture"]["backup_ms"] = NOW
    sample["capture"]["dependencies"]["strategy:postgres"]["observed_ms"] = NOW - lag
    report = assess_monitoring(**sample)
    assert (report["health"]["probes"]["readiness"] == "ready") is ready
    assert ("dependency:strategy:postgres" in report["findings"]) is not ready


def test_dependency_rejects_extra_link_without_echoing_it(sample):
    sample["capture"]["dependencies"]["sensitive"] = {}
    report = assess_monitoring(**sample)
    assert "dependencies" in report["findings"]
    assert "sensitive" not in str(report)
    assert report["health"]["probes"]["readiness"] == "not_ready"


def test_dependency_alert_cannot_be_reused_for_a_different_outage(sample):
    alert = alert_for(sample)
    sample["capture"]["dependencies"]["strategy:ingestion"]["reachable"] = False
    report = assess_monitoring(**sample, alert=alert)
    assert "dependency:strategy:ingestion" in report["findings"]
    assert report["alert_id"] != alert["alert_id"]
    assert report["alert_outcome"] == "DENY_UNRELATED_ALERT"


def test_matches_compose_without_enabling_trading(sample):
    receipt = assess_monitoring(**sample)
    assert len(SERVICES) == 15
    assert set(receipt["health"]["observed_services"]) == set(SERVICES)
    assert receipt["health"]["probes"] == {
        "liveness": "healthy", "readiness": "ready", "trading_readiness": "not_ready",
    }
    assert receipt["health"]["entry_admission"] == receipt["health"]["trading_readiness"] == "DENY"
    assert receipt["health"]["auto_remediation"] is receipt["health"]["venue_mutation"] is False
    assert receipt["findings"] == []
    assert receipt["alert_outcome"] == "NOT_REQUIRED"
    assert receipt["host_verified"] is receipt["release_eligible"] is False


@pytest.mark.parametrize("name", SERVICES)
def test_no_omitted_service_including_monitor(sample, name):
    del sample["capture"]["services"][name]
    receipt = assess_monitoring(**sample)
    assert f"missing:{name}" in receipt["findings"]
    assert receipt["health"]["probes"]["liveness"] == "failed"
    assert receipt["health"]["probes"]["readiness"] == "not_ready"
    assert receipt["alert_outcome"] == "MISSING"


@pytest.mark.parametrize("name", SERVICES)
@pytest.mark.parametrize("field,value", [
    ("id", "1" * 64), ("image_id", "sha256:" + "1" * 64), ("image", "latest"),
    ("restart", "always"), ("restarts", 1), ("restarts", False), ("state", "restarting"),
    ("observed_ms", NOW - 10_000), ("log_ms", NOW + 1), ("log_ms", NOW - 10_000),
])
def test_service_drift(sample, name, field, value):
    sample["capture"]["services"][name][field] = value
    report = assess_monitoring(**sample)
    assert any(reason.endswith(":" + name) for reason in report["findings"])
    assert report["health"]["probes"]["readiness"] == "not_ready"


@pytest.mark.parametrize("field,value", [
    ("ready", True), ("exit_code", False), ("exit_code", 1), ("state", "running"),
])
def test_migration_must_have_cleanly_completed(sample, field, value):
    sample["capture"]["services"]["migrate"][field] = value
    assert "completion:migrate" in assess_monitoring(**sample)["findings"]


@pytest.mark.parametrize("field,value", [
    ("baseline_sha256", "2" * 64), ("venue_access", True), ("strategies", ["S11"]),
    ("authority", "ACTIVE"), ("auto_remediation", True), ("at_ms", NOW - 10_000),
    ("at_ms", NOW + 1), ("backup_ms", NOW - 300_001), ("backup_ms", NOW + 1),
    ("rate_remaining_percent", 0), ("rate_remaining_percent", 101),
    ("rate_remaining_percent", True), ("unexpected", "sensitive"),
])
def test_contradictions_never_ready(sample, field, value):
    sample["capture"][field] = value
    receipt = assess_monitoring(**sample)
    assert receipt["findings"] and receipt["health"]["probes"]["readiness"] == "not_ready"
    assert "sensitive" not in str(receipt)


@pytest.mark.parametrize("field", ["logs", "pgdata", "catalog", "backups"])
def test_each_storage_source(sample, field):
    sample["capture"]["free_percent"][field] = 1
    assert f"disk:{field}" in assess_monitoring(**sample)["findings"]


@pytest.mark.parametrize("field", ["command", "recovery", "accounting", "market_data"])
def test_freshness_bound(sample, field):
    sample["capture"]["freshness_ms"][field] -= 10_000
    assert f"stale:{field}" in assess_monitoring(**sample)["findings"]


def test_unexpected_proxy_is_drift_not_a_valid_dependency(sample):
    sample["capture"]["services"]["docker-socket-proxy"] = {}
    assert "inventory" in assess_monitoring(**sample)["findings"]


@pytest.mark.parametrize("mutation", ["alias", "duplicate", "omitted", "writer", "scope", "pin"])
def test_bad_baseline_even_if_consistent_observation(sample, mutation):
    base = sample["baseline"]
    rows = base["services"]
    if mutation == "alias":
        rows["supervisor"]["image_id"] = rows["redis"]["image_id"]
    elif mutation == "duplicate":
        rows["strategy"]["id"] = rows["health-monitor"]["id"]
    elif mutation == "omitted":
        del rows["telegram-relay"]
    elif mutation == "writer":
        rows["manager"]["writer"] = False
    elif mutation == "scope":
        sample["manifest"]["scope"] = "live"
    base["manifest_sha256"] = pin(sample["manifest"])
    sample["baseline_sha256"] = "0" * 64 if mutation == "pin" else pin(base)
    sample["capture"]["baseline_sha256"] = sample["baseline_sha256"]
    with pytest.raises(ValueError):
        assess_monitoring(**sample)


def alert_for(sample):
    sample["capture"]["services"]["ingestion"]["ready"] = False
    receipt = assess_monitoring(**sample)
    assert receipt["health"]["probes"]["liveness"] == "healthy"
    assert receipt["health"]["probes"]["readiness"] == "not_ready"
    return {
        "alert_id": receipt["alert_id"], "severity": "critical", "raised_at_ms": NOW,
        "as_of_ms": NOW, "delivery_required": True, "handler_auto_remediation": False,
        "delivery_attempts": [
            {"channel": "synthetic", "receipt_id": pin("test"), "result": "delivered"},
        ],
        "acknowledgement": {"status": "acknowledged", "deadline_ms": NOW + 10_000},
        "escalation": [{"recipient": "synthetic-escalation", "result": "delivered"}],
    }


def test_synthetic_ack_does_not_erase_incident(sample):
    receipt = assess_monitoring(**sample, alert=alert_for(sample))
    assert receipt["alert_outcome"] == "VERIFIED"
    assert receipt["findings"] == ["readiness:ingestion"]
    assert receipt["health"]["entry_admission"] == "DENY"


@pytest.mark.parametrize("field,value", [
    ("delivery_attempts", []), ("escalation", []), ("alert_id", "other"),
    ("severity", "low"), ("handler_auto_remediation", True),
    ("acknowledgement", {"status": "pending", "deadline_ms": NOW + 1}),
    ("raised_at_ms", NOW + 1), ("as_of_ms", NOW - 1),
])
def test_no_unrelated_or_unverified_alert(sample, field, value):
    alert = alert_for(sample)
    alert[field] = value
    assert assess_monitoring(**sample, alert=alert)["alert_outcome"].startswith("DENY")


def test_alert_cannot_cover_another_outage(sample):
    alert = alert_for(sample)
    sample["capture"]["rate_remaining_percent"] = 0
    assert assess_monitoring(**sample, alert=alert)["alert_outcome"].startswith("DENY")


def test_source_free_sdk_import(tmp_path):
    import subprocess
    import sys

    dest = tmp_path / "sdk"
    dest.mkdir()
    for name in ("operational_controls_contract.py", "release_monitoring.py"):
        (dest / name).write_bytes((TEMPLATE.parents[2] / "nui/sdk" / name).read_bytes())
    subprocess.run(
        [sys.executable, "-IBS", "-c",
         "import sys;sys.path.insert(0,sys.argv[1]);import sdk.release_monitoring", str(tmp_path)],
        check=True,
    )


@pytest.mark.parametrize("field", ["observed_ms", "log_ms", "market_data"])
def test_observations_age_from_evaluation_not_envelope(sample, field):
    sample["now_ms"] += 5000
    capture = sample["capture"]
    capture["backup_ms"] = NOW
    if field == "market_data":
        capture["freshness_ms"][field] -= 5000
    else:
        capture["services"]["manager"][field] -= 5000
    assert assess_monitoring(**sample)["findings"]


def test_distinct_facts_in_same_fault_category_need_new_receipt(sample):
    alert = alert_for(sample)
    sample["capture"]["venue_access"] = True
    alert["alert_id"] = assess_monitoring(**sample)["alert_id"]
    sample["capture"]["auto_remediation"] = True
    assert assess_monitoring(**sample, alert=alert)["alert_outcome"].startswith("DENY")


@pytest.mark.parametrize("field", ["acknowledgement", "delivery_attempts", "escalation"])
def test_conflicting_nested_incident(sample, field):
    alert = alert_for(sample)
    item = alert[field] if field == "acknowledgement" else alert[field][0]
    item["alert_id"] = "unrelated"
    assert assess_monitoring(**sample, alert=alert)["alert_outcome"].startswith("DENY")


@pytest.mark.parametrize("field,value", [("deadline_ms", 2**53), ("at_ms", NOW + 1)])
def test_ack_timestamps(sample, field, value):
    alert = alert_for(sample)
    alert["acknowledgement"][field] = value
    assert assess_monitoring(**sample, alert=alert)["alert_outcome"].startswith("DENY")


@pytest.fixture(scope="module")
def _platform_material(tmp_path_factory):
    import json
    import runpy

    from tests.v4.test_release_manifest import SCRIPT, digest, metadata_sample

    root = tmp_path_factory.mktemp("platform-inventory")
    raw, pairs = metadata_sample(root)
    binding = runpy.run_path(str(SCRIPT))["check_image_binding"](
        raw, root, expected_sha256=digest(raw), metadata=pairs,
    )
    # Baseline oracle: hash config bytes, not the comparison result.
    configs = {k: "sha256:" + digest(pair[1]) for k, pair in pairs.items()}
    return json.loads(raw), binding, configs


def _platform_case(sample, material, target="linux/amd64"):
    from copy import deepcopy

    manifest, binding, configs = deepcopy(material)
    sample.update(manifest=manifest, target_platform=target, image_binding=binding)
    sample["baseline"]["manifest_sha256"] = pin(manifest)
    for name, service in SERVICES.items():
        repo = service["image"].split("@")[0]
        role = repo.split("/nt-v4-")[1]
        row = sample["baseline"]["services"][name]
        row.update(image=repo + "@" + manifest["images"][role]["digest"],
                   image_id=configs[role, target])
    _repin_inventory(sample)
    return sample


def _repin_inventory(case):
    for name, row in case["baseline"]["services"].items():
        case["capture"]["services"][name].update(row)
    case["capture"]["baseline_sha256"] = case["baseline_sha256"] = pin(case["baseline"])


@pytest.mark.parametrize("target", ["linux/amd64", "linux/arm64"])
def test_platform_inventory_keeps_profile_and_findings(sample, _platform_material, target):
    from nui.sdk.release_monitoring import assess_platform_monitoring

    case = _platform_case(sample, _platform_material, target)
    result = assess_platform_monitoring(**case)
    assert result["health"]["probes"]["readiness"] == "ready"
    assert result["health"]["trading_readiness"] == "DENY"
    assert result["host_verified"] is result["release_eligible"] is False
    case["capture"]["services"]["strategy"]["image_id"] = "sha256:" + "4" * 64
    fault = assess_platform_monitoring(**case)
    assert fault["findings"] == ["identity:strategy"]
    assert fault["health"]["probes"]["readiness"] == "not_ready"
    assert fault["alert_id"] and fault["alert_outcome"] == "MISSING"


@pytest.mark.parametrize("role", sorted({
    service["image"].split("@")[0].split("/nt-v4-")[1] for service in SERVICES.values()
}))
@pytest.mark.parametrize("wrong", ["architecture", "index", "child", "other-role"])
def test_platform_inventory_coherent_substitutions(sample, _platform_material, role, wrong):
    from nui.sdk.release_monitoring import assess_platform_monitoring

    case = _platform_case(sample, _platform_material)
    image = case["manifest"]["images"][role]
    configs = _platform_material[2]
    replacement = {
        "architecture": configs[role, "linux/arm64"],
        "index": image["digest"],
        "child": image["platforms"]["linux/amd64"],
        "other-role": configs["runner" if role == "manager" else "manager", "linux/amd64"],
    }[wrong]
    for row in case["baseline"]["services"].values():
        if row["image"].split("@")[0] == image["repository"]:
            row["image_id"] = replacement
    _repin_inventory(case)
    ordinary = {k: v for k, v in case.items() if k not in {"image_binding", "target_platform"}}
    if wrong == "other-role":
        with pytest.raises(ValueError, match="conflicting role images"):
            assess_monitoring(**ordinary)
        with pytest.raises(ValueError, match="conflicting role images"):
            assess_platform_monitoring(**case)
    else:
        # Recognizing an otherwise unique wrong digest still needs platform evidence.
        assert assess_monitoring(**ordinary)["findings"] == []
        with pytest.raises(ValueError, match="platform"):
            assess_platform_monitoring(**case)


@pytest.mark.parametrize("fault", [
    "missing", "target", "target-type", "manifest", "role", "extra", "partial",
    "platform", "invalid", "alias", "index", "child", "baseline", "unsigned",
    "integrity_checked", "signature_verified", "runtime_verified", "release_eligible",
])
def test_platform_inventory_requires_full_binding(sample, _platform_material, fault):
    from nui.sdk.release_monitoring import assess_platform_monitoring

    case = _platform_case(sample, _platform_material)
    binding = case["image_binding"]
    rows = binding["config_digests"]
    unused = "linux/arm64"
    manager = case["manifest"]["images"]["manager"]
    if fault == "missing":
        case["image_binding"] = None
    elif fault in {"target", "target-type"}:
        case["target_platform"] = "amd64" if fault == "target" else []
    elif fault == "manifest":
        binding["manifest_sha256"] = "a" * 64
    elif fault == "role":
        del rows["runner"]
    elif fault == "extra":
        rows["unexpected"] = rows["runner"]
    elif fault == "partial":
        del rows["runner"][unused]
    elif fault == "platform":
        rows["runner"]["darwin/arm64"] = rows["runner"][unused]
    elif fault == "invalid":
        rows["runner"][unused] = "sha256:" + "0" * 64
    elif fault == "alias":
        rows["runner"][unused] = rows["manager"][unused]
    elif fault == "index":
        rows["runner"][unused] = manager["digest"]
    elif fault == "child":
        rows["runner"][unused] = manager["platforms"][unused]
    elif fault == "baseline":
        case["baseline_sha256"] = "a" * 64
    elif fault == "unsigned":
        del binding["signature_verified"]
    else:
        binding[fault] = int(binding[fault])
    with pytest.raises(ValueError):
        assess_platform_monitoring(**case)


def test_platform_inventory_retains_correlated_alert(sample, _platform_material):
    from nui.sdk.release_monitoring import assess_platform_monitoring

    case = _platform_case(sample, _platform_material)
    ordinary = {k: v for k, v in case.items() if k not in {"image_binding", "target_platform"}}
    alert = alert_for(ordinary)
    expected = assess_monitoring(**ordinary, alert=alert)
    assert expected["alert_outcome"] == "VERIFIED"
    assert assess_platform_monitoring(**case, alert=alert) == expected


@pytest.mark.parametrize("target,observed", [
    ("linux/amd64", "linux/arm64"), ("linux/arm64", "linux/amd64"),
])
def test_platform_inventory_never_infers_target_from_whole_project(
    sample, _platform_material, target, observed,
):
    from nui.sdk.release_monitoring import assess_platform_monitoring

    case = _platform_case(sample, _platform_material, observed)
    assert assess_platform_monitoring(**case)["findings"] == []
    case["target_platform"] = target
    with pytest.raises(ValueError, match="service platform mismatch"):
        assess_platform_monitoring(**case)

@pytest.mark.parametrize("invalid", ["primary", "escalation", "deadline"])
def test_synthetic_relay_profile_rejects_impossible_receipts(sample, invalid):
    from nui.sdk.operational_controls_contract import build_alert_receipt

    alert = alert_for(sample)
    if invalid == "primary":
        alert["delivery_attempts"].append(
            dict(alert["delivery_attempts"][0], receipt_id=pin("second"))
        )
    elif invalid == "escalation":
        alert["escalation"].append(dict(alert["escalation"][0]))
    else:
        alert["acknowledgement"]["deadline_ms"] = alert["raised_at_ms"]

    # PF7.3 permits general delivery histories; this local relay does not.
    assert build_alert_receipt(alert)["outcome"] == "VERIFIED"
    result = assess_monitoring(**sample, alert=alert)
    assert result["alert_outcome"] == "DENY_INVALID_ALERT"
    assert result["findings"] == ["readiness:ingestion"]
    assert result["health"]["entry_admission"] == "DENY"
    assert result["health"]["auto_remediation"] is False


def _role_evidence(sample, role):
    capture = sample["capture"]
    return {
        "baseline_sha256": sample["baseline_sha256"], "role": role,
        "source_id": capture["services"][role]["id"], "at_ms": NOW, "ready": True,
        "dependencies": {link: dict(row) for link, row in capture["dependencies"].items()
                         if link.startswith(role + ":")},
    }


def _role_probe(sample, role, observe, clock=lambda: NOW):
    from nui.sdk import release_monitoring

    factory = getattr(release_monitoring, "make_role_probe", None)
    assert callable(factory), "missing role-local dependency probe"
    return factory(
        role=role, manifest=sample["manifest"], baseline=sample["baseline"],
        baseline_sha256=sample["baseline_sha256"], observe=observe, clock_ms=clock,
    )


@pytest.mark.parametrize("role", ["redis", "manager", "accounting-coordinator"])
def test_role_probe_requires_distinct_role_images(sample, role):
    rows = sample["baseline"]["services"]
    for row in rows.values():
        if row["image"] == rows[role]["image"]:
            row["image_id"] = rows["postgres"]["image_id"]
    _repin_inventory(sample)
    with pytest.raises(ValueError, match="conflicting role images"):
        _role_probe(sample, role, lambda: pytest.fail("unexpected observation"))


@pytest.mark.parametrize("role", sorted(SERVICES.keys() - {"migrate"}))
def test_role_probe_responds_to_current_role_only(sample, role):
    import socket
    from ntv4.runtime.health import respond

    evidence = _role_evidence(sample, role)
    answers = iter([evidence, dict(evidence, ready=False), evidence])
    probe = _role_probe(sample, role, lambda: next(answers))
    prefix = b"NTV4/1 " + role.encode("ascii")
    for index, verdict in enumerate([b"READY", b"DENY", b"READY", b"DENY"]):
        client, server = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with client, server:
            client.settimeout(1)
            nonce = f"{index:032x}".encode()
            client.send(prefix + b" readiness " + nonce)
            respond(server, role, probe)
            assert client.recv(128) == b" ".join([prefix, verdict, nonce])


@pytest.mark.parametrize("role", ["migrate", "runner", "Manager", "manager\n", None, []])
def test_role_probe_rejects_unknown_or_one_shot_roles(sample, role):
    with pytest.raises(ValueError):
        _role_probe(sample, role, lambda: pytest.fail("unexpected observation"))


@pytest.mark.parametrize("link", sorted(f"{src}:{dst}" for src, dst in LINKS))
@pytest.mark.parametrize("fault", [
    "missing", "wrong_source", "wrong_target", "down", "integer", "old", "future", "extra",
])
def test_role_probe_requires_each_pinned_dependency(sample, link, fault):
    role, target = link.split(":")
    snapshot = _role_evidence(sample, role)
    probe = _role_probe(sample, role, lambda: snapshot)
    assert probe() is True
    row = snapshot["dependencies"].pop(link)
    if fault != "missing":
        row.update({
            "wrong_source": {"source_id": pin("foreign")},
            "wrong_target": {"target_id": pin("replacement")},
            "down": {"reachable": False}, "integer": {"reachable": 1},
            "old": {"observed_ms": NOW - 1}, "future": {"observed_ms": NOW + 1},
            "extra": {"unexpected": True},
        }[fault])
        snapshot["dependencies"][link] = row
    if fault == "wrong_target":
        # A later rewrite of the caller's inventory must not move the expected ID.
        sample["baseline"]["services"][target]["id"] = row["target_id"]
    assert probe() is False


@pytest.mark.parametrize("fault", [
    {"at_ms": NOW - 1}, {"at_ms": NOW + 1}, {"at_ms": float(NOW)},
    {"ready": 1}, {"source_id": pin("other")}, {"baseline_sha256": pin("other")},
    {"role": "manager"}, {"extra": True}, {"dependencies": None},
    {"dependencies": {"manager:redis": {}}}, {"dependencies": []},
])
def test_role_probe_no_dependency_is_not_permission_to_skip_identity(sample, fault):
    row = _role_evidence(sample, "redis")
    probe = _role_probe(sample, "redis", lambda: row)
    assert probe() is True
    row.update(fault)
    assert probe() is False


@pytest.mark.parametrize("start,end,expected", [
    (NOW, NOW, True), (NOW - 1, NOW + 1, True),
    (NOW, NOW - 1, False), (NOW, NOW + 10_000, False),
    (True, NOW, False), (NOW, float(NOW), False), (0, NOW, False),
    (NOW, 2**53, False),
])
def test_role_probe_bounds_collection_with_trusted_clock(sample, start, end, expected):
    times = iter([start, end])
    row = _role_evidence(sample, "manager")
    assert _role_probe(sample, "manager", lambda: row, lambda: next(times))() is expected


def test_role_probe_rechecks_inventory_pin_on_setup(sample):
    sample["baseline"]["services"]["manager"]["id"] = pin("other")
    with pytest.raises(ValueError, match="baseline"):
        _role_probe(sample, "manager", lambda: None)


def test_role_probe_does_not_reuse_a_previous_answer_on_error(sample):
    row = _role_evidence(sample, "manager")
    answers = iter([row, None, row])
    probe = _role_probe(sample, "manager", lambda: next(answers))
    assert [probe() for _ in range(4)] == [True, False, True, False]


@pytest.mark.parametrize("offset,allowed", [(-4, False), (-3, True), (-1, True), (0, True), (1, False)])
def test_role_probe_link_window_ends_at_capture(sample, offset, allowed):
    snapshot = _role_evidence(sample, "manager")
    snapshot["dependencies"]["manager:redis"]["observed_ms"] = NOW + offset
    times = iter([NOW - 3, NOW + 2])
    probe = _role_probe(sample, "manager", lambda: snapshot, lambda: next(times))
    assert probe() is allowed


@pytest.mark.parametrize("delay,allowed", [(499, True), (500, False), (9_999, False), (10_000, False)])
def test_role_probe_rejects_late_collection_even_with_recent_links(sample, delay, allowed):
    snapshot = _role_evidence(sample, "strategy")
    link = snapshot["dependencies"]["strategy:ingestion"]
    link["observed_ms"] = NOW - delay
    times = iter([link["observed_ms"], NOW])
    probe = _role_probe(sample, "strategy", lambda: snapshot, lambda: next(times))
    assert probe() is allowed


@pytest.mark.parametrize("role", ["manager", "health-monitor"])
def test_role_probe_denies_clock_fault_before_or_after_collection(sample, role):
    row = _role_evidence(sample, role)
    observations = iter([row])
    times = iter([NOW])
    probe = _role_probe(sample, role, lambda: next(observations), lambda: next(times))
    assert probe() is False
    assert next(observations, None) is None
    assert probe() is False


def test_role_probe_even_fresh_evidence_cannot_extend_reply_deadline(sample):
    from ntv4.runtime import health

    snapshot = _role_evidence(sample, "redis")
    times = iter([NOW - int(health._TIMEOUT * 1000), NOW])
    probe = _role_probe(sample, "redis", lambda: snapshot, lambda: next(times))
    assert probe() is False


@pytest.mark.parametrize("start,duration,allowed", [
    (NOW, 499, True), (NOW, 500, False),
    (2**53 - 2, 1, True), (2**53 - 1, 1, False),
])
def test_role_probe_clock_brackets_actual_collection(sample, start, duration, allowed):
    current = start
    events = []

    def clock():
        events.append("clock")
        return current

    def observe():
        nonlocal current
        events.append("observe")
        current += duration
        return dict(_role_evidence(sample, "redis"), at_ms=current)

    probe = _role_probe(sample, "redis", observe, clock)
    assert probe() is allowed
    assert events == ["clock", "observe", "clock"]


def _recording_role_probe(sample, bound):
    events = []

    def clock():
        events.append("clock")
        return NOW

    def observe():
        events.append("observe")
        return _role_evidence(sample, bound)

    return _role_probe(sample, bound, observe, clock), events


@pytest.mark.parametrize("bound", sorted(SERVICES.keys() - {"migrate"}))
def test_role_probe_binding_cannot_report_another_service_ready(sample, bound):
    import socket
    from ntv4.runtime.health import respond

    probe, events = _recording_role_probe(sample, bound)
    for role in sorted(SERVICES.keys() - {"migrate"}):
        events.clear()
        prefix = b"NTV4/1 " + role.encode("ascii")
        nonce = b"a" * 32
        client, server = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with client, server:
            client.settimeout(1)
            client.send(prefix + b" readiness " + nonce)
            respond(server, role, probe)
            verdict = b"READY" if role == bound else b"DENY"
            assert client.recv(128) == b" ".join([prefix, verdict, nonce]), (role, bound)
        assert events == (["clock", "observe", "clock"] if role == bound else [])


@pytest.mark.parametrize("bound", sorted(SERVICES.keys() - {"migrate"}))
def test_role_probe_binding_explicit_bad_labels_are_not_standalone(sample, bound):
    class Label(str):
        pass

    probe, events = _recording_role_probe(sample, bound)
    for label in (None, "", False, 0, [], {}, Label(bound), bound.upper(), bound + " ", "migrate"):
        assert probe(label) is False
        assert not events
    assert probe() is True
    assert events == ["clock", "observe", "clock"]
