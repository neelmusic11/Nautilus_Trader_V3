"""Secret-free PF10.2 offline quiescence checks. No real host inspection."""

from copy import deepcopy
import hashlib
import os
from pathlib import Path
import runpy
import subprocess

import pytest

from ntv4.validation.canonical import canonical_json_bytes as encode

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/v4/check-quiescence.sh"
COMPOSE = runpy.run_path(str(ROOT / "tests/v4/test_release_compose.py"))
PROJECT = "ntv4-synthetic"
ATTEMPT = "a" * 64


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def manifest(tmp_path_factory):
    fixture = runpy.run_path(str(ROOT / "tests/v4/test_release_manifest.py"))
    return fixture["sample"](tmp_path_factory.mktemp("synthetic"))


def inventory(manifest, purpose):
    baseline = {
        "project": PROJECT,
        "manifest_sha256": sha(encode(manifest)),
        "services": {},
    }
    for name, image in COMPOSE["REPOSITORIES"].items():
        ref = manifest["images"][image]
        baseline["services"][name] = {
            "id": sha(name.encode()),
            "image": ref["repository"] + "@" + ref["digest"],
            "image_id": "sha256:" + sha(image.encode()),
            "writer": name in COMPOSE["WRITERS"],
        }
    observed = deepcopy(baseline)
    observed.update(
        attempt=ATTEMPT, purpose=purpose, baseline_sha256=sha(encode(baseline))
    )
    for name, service in observed["services"].items():
        database = purpose == "backup" and name == "postgres"
        service.update(
            restart="no",
            state="running" if database else "exited",
            health="healthy" if database else "none",
            exit_code=0,
        )
    return baseline, observed


def check(root, purpose, documents, wrong_pin=None, *, attempt=ATTEMPT):
    assert SCRIPT.is_file(), "missing offline stop evidence verifier"
    args = ["bash", "-p", str(SCRIPT), "--check-only", purpose, PROJECT, attempt]
    for index, document in enumerate(documents):
        path = root / str(index)
        raw = document if isinstance(document, bytes) else encode(document)
        path.write_bytes(raw)
        args.extend((str(path), "0" * 64 if wrong_pin == index else sha(raw)))
    return subprocess.run(
        args, capture_output=True, text=True, timeout=8, env={"PATH": os.defpath}
    )


@pytest.mark.parametrize("purpose", ["backup", "shutdown"])
def test_matching_preflight_is_not_authority(tmp_path, manifest, purpose):
    result = check(tmp_path, purpose, [manifest, *inventory(manifest, purpose)])
    assert result.returncode == 0
    assert result.stdout == "EVIDENCE_MATCH host_verified=false authorized=false\n"
    assert not result.stderr


def denied(result):
    assert result.returncode == 2
    assert result.stderr == "EVIDENCE_DENIED\n" and not result.stdout


@pytest.mark.parametrize("purpose", ["backup", "shutdown"])
@pytest.mark.parametrize("field", ["attempt", "manager", "postgres"])
@pytest.mark.parametrize("value", ["0" * 64, "0" * 63 + "1"])
def test_stop_evidence_identity(tmp_path, manifest, purpose, field, value):
    # Recompute all pins and service aliases: a missing identity can agree everywhere.
    candidate = deepcopy(manifest)
    attempt = value if field == "attempt" else ATTEMPT
    if field != "attempt":
        candidate["images"][field]["digest"] = "sha256:" + value
    before, after = inventory(candidate, purpose)
    after["attempt"] = attempt
    result = check(tmp_path, purpose, [candidate, before, after], attempt=attempt)
    if value == "0" * 64:
        denied(result)
    else:
        assert result.returncode == 0
        assert result.stdout == "EVIDENCE_MATCH host_verified=false authorized=false\n"
        assert not result.stderr


@pytest.mark.parametrize("name", sorted(COMPOSE["REPOSITORIES"]))
def test_any_running_service_denies_shutdown(tmp_path, manifest, name):
    before, after = inventory(manifest, "shutdown")
    after["services"][name]["state"] = "running"
    denied(check(tmp_path, "shutdown", [manifest, before, after]))


@pytest.mark.parametrize(
    "case",
    [
        "restart",
        "restarting",
        "identity",
        "image",
        "image_id",
        "missing",
        "other",
        "health",
        "exit",
        "writer",
        "mixed-project",
        "attempt",
        "purpose",
        "manifest",
        "baseline",
        "duplicate",
        "trailing",
        "wrong-label",
        "duplicate-id",
        "alias-drift",
        "null-id",
        "bad-id",
        "wrong-repository",
        "omitted-consumer",
        "wrong-purpose",
        "extra",
        "bad-state",
    ],
)
def test_rehashed_contradictions(tmp_path, manifest, case):
    before, after = inventory(manifest, "backup")
    services = after["services"]
    item = services["strategy"]
    if case == "restart":
        item["restart"] = "always"
    elif case == "restarting":
        item["state"] = "restarting"
    elif case == "identity":
        item["id"] = "1" * 64
    elif case == "image":
        item["image"] = "latest"
    elif case == "image_id":
        item["image_id"] = "sha256:" + "2" * 64
    elif case == "missing":
        del services["manager"]
    elif case == "other":
        services["other"] = item
    elif case == "health":
        services["postgres"]["health"] = "unhealthy"
    elif case == "exit":
        item["exit_code"] = 137
    elif case == "writer":
        item["writer"] = False
    elif case == "mixed-project":
        after["project"] = "different"
    elif case == "attempt":
        after["attempt"] = "c" * 64
    elif case == "purpose":
        after["purpose"] = "shutdown"
    elif case == "manifest":
        after["manifest_sha256"] = "1" * 64
    elif case == "baseline":
        after["baseline_sha256"] = "2" * 64
    elif case == "duplicate":
        after = b'{"project":"wrong",' + encode(after)[1:]
    elif case == "trailing":
        after = encode(after) + b"{}"
    elif case == "extra":
        item["unexpected"] = "ignored"
    elif case == "bad-state":
        services["redis"]["state"] = "paused"
    elif case == "wrong-purpose":
        after["purpose"] = "restore"
    else:
        for rows in (before["services"], services):
            if case == "duplicate-id":
                rows["strategy"]["id"] = rows["postgres"]["id"]
            elif case == "alias-drift":
                rows["supervisor"]["image_id"] = "sha256:" + "3" * 64
            elif case == "null-id":
                rows["manager"]["id"] = "0" * 64
            elif case == "bad-id":
                rows["strategy"]["id"] = "short"
            elif case == "wrong-repository":
                rows["strategy"]["image"] = rows["redis"]["image"]
            elif case == "wrong-label":
                rows["health-monitor"]["writer"] = True
            elif case == "omitted-consumer":
                del rows["telegram-relay"]
            else:
                pytest.fail("unknown mutation")
        after["baseline_sha256"] = sha(encode(before))
    denied(check(tmp_path, "backup", [manifest, before, after]))


@pytest.mark.parametrize("purpose", ["backup", "shutdown"])
@pytest.mark.parametrize("role", ["redis", "manager", "accounting-coordinator"])
def test_stop_distinct_roles_cannot_share_local_image(tmp_path, manifest, purpose, role):
    before, after = inventory(manifest, purpose)
    for rows in (before["services"], after["services"]):
        # Keep every alias consistent so only the cross-role conflict remains.
        for service, configured in COMPOSE["REPOSITORIES"].items():
            if configured == role:
                rows[service]["image_id"] = rows["postgres"]["image_id"]
    after["baseline_sha256"] = sha(encode(before))
    denied(check(tmp_path, purpose, [manifest, before, after]))


@pytest.mark.parametrize("index", [0, 1, 2])
def test_unpinned_evidence_denied(tmp_path, manifest, index):
    denied(check(tmp_path, "backup", [manifest, *inventory(manifest, "backup")], index))


@pytest.mark.parametrize("zero", [b"-0", b"0.0", b"0e0"])
def test_require_canonical_exit_code(tmp_path, manifest, zero):
    before, after = inventory(manifest, "shutdown")
    raw = encode(after).replace(b'"exit_code":0', b'"exit_code":' + zero, 1)
    denied(check(tmp_path, "shutdown", [manifest, before, raw]))


@pytest.mark.parametrize("purpose", ["backup", "shutdown"])
@pytest.mark.parametrize("role", ["manager", "postgres"])
@pytest.mark.parametrize("case", [
    "zero-base", "zero-amd64", "zero-arm64", "bad-format", "missing-platform",
    "extra-platform", "repeated-platform", "index-as-platform", "base-as-platform",
    "peer-as-base", "peer-as-platform", "extra-role", "extra-field", "uid", "leading-zero",
])
def test_stop_platform_evidence(tmp_path, manifest, purpose, role, case):
    candidate = deepcopy(manifest)
    images = candidate["images"]
    ref = images[role]
    platforms = ref["platforms"]
    zero = "sha256:" + "0" * 64
    if case == "zero-base":
        ref["base_digest"] = zero
    elif case == "zero-amd64":
        platforms["linux/amd64"] = zero
    elif case == "zero-arm64":
        platforms["linux/arm64"] = zero
    elif case == "bad-format":
        platforms["linux/amd64"] = ref["digest"] + "\n"
    elif case == "missing-platform":
        del platforms["linux/arm64"]
    elif case == "extra-platform":
        platforms["linux/other"] = "sha256:" + "e" * 64
    elif case == "repeated-platform":
        platforms["linux/amd64"] = platforms["linux/arm64"]
    elif case == "index-as-platform":
        platforms["linux/arm64"] = ref["digest"]
    elif case == "base-as-platform":
        platforms["linux/amd64"] = ref["base_digest"]
    elif case == "peer-as-base":
        ref["base_digest"] = images["redis"]["platforms"]["linux/amd64"]
    elif case == "peer-as-platform":
        platforms["linux/amd64"] = images["redis"]["digest"]
    elif case == "extra-role":
        images["unrequested"] = {
            **ref,
            "repository": "ghcr.io/neelmusic11/nt-v4-unrequested",
            "digest": "sha256:" + sha(b"unrequested.index"),
            "platforms": {
                platform: "sha256:" + sha(("unrequested." + platform).encode())
                for platform in platforms
            },
        }
    elif case == "extra-field":
        ref["platform"] = "linux/other"
    elif case == "uid":
        ref["runtime_uid"] = 0
    else:
        ref["base_digest"] = zero[:-1] + "1"
        platforms["linux/arm64"] = zero[:-1] + "2"
    result = check(tmp_path, purpose, [candidate, *inventory(candidate, purpose)])
    if case == "leading-zero":
        assert result.returncode == 0
        assert result.stdout == "EVIDENCE_MATCH host_verified=false authorized=false\n"
    else:
        denied(result)
