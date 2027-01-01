"""PF10.1: isolated, non-signing, non-deployable manifest integrity checks."""

from __future__ import annotations

import base64
import builtins
import hashlib
import io
import json
from pathlib import Path
import random
import runpy
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile

from jsonschema import Draft202012Validator
import pytest

from ntv4.validation.canonical import canonical_json_bytes

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/v4/verify-release-manifest.py"
IMAGES = [
    "accounting-coordinator",
    "backup-scheduler",
    "binance-data-updater",
    "health-monitor",
    "ingestion",
    "instrument-provider",
    "manager",
    "postgres",
    "redis",
    "runner",
    "telegram-relay",
]
PLATFORMS = ("manylinux_2_36_x86_64", "manylinux_2_36_aarch64", "win_amd64")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source_context():
    name = "ntv4/runtime/native_host.py"
    content = b"# isolated non-executable sample\n"
    policy = {
        "remote": "https://github.com/neelmusic11/Nautilus_Trader_V3.git",
        "commit": "a" * 40,
        "tree": "b" * 40,
        "files": {name: digest(content)},
    }
    pin = digest(canonical_json_bytes(policy))
    files = {
        "app/" + name: content,
        ".dockerignore": f"**\n# policy-sha256 {pin}\n!app/{name}\n".encode(),
    }
    files["SHA256SUMS"] = "".join(
        f"{digest(files[path])}  {path}\n" for path in sorted(files)
    ).encode()
    result = io.BytesIO()
    with tarfile.open(
        fileobj=result, mode="w:", format=tarfile.USTAR_FORMAT
    ) as archive:
        for path, value in sorted(files.items()):
            entry = tarfile.TarInfo(path)
            entry.size = len(value)
            archive.addfile(entry, io.BytesIO(value))
    return result.getvalue(), policy["files"]


# Derive coverage independently from the checked fork register.
FORK_PYTHON = tuple(
    row.split("`")[1].removeprefix("nautilus_trader/")
    for row in (ROOT / "nautilus_core/PATCH_REGISTER.md").read_text().splitlines()
    if row.startswith("| `nautilus_trader/") and "| modified |" in row
    and row.split("`")[1].endswith(".py")
)


def fork_sample(path):
    return f"# synthetic fork fixture for {path}\n".encode()


HOST_PYTHON = (
    "__init__.py",
    "adapters/__init__.py",
    "adapters/binance/__init__.py",
    "adapters/binance/common/__init__.py",
    "adapters/binance/common/constants.py",
    "adapters/binance/common/enums.py",
    "adapters/binance/config.py",
    "adapters/binance/factories.py",
    "backtest/__init__.py",
    "common/__init__.py",
    "common/config.py",
    "config/__init__.py",
    "core/__init__.py",
    "live/__init__.py",
    "live/config.py",
    "live/node.py",
    "model/__init__.py",
    "risk/__init__.py",
    "trading/__init__.py",
    "trading/config.py",
)
HOST_EXTENSIONS = ("backtest/engine", "model/identifiers", "risk/engine")


def wheel(version, platform, case=None):
    """Header-only target markers; no code, sections, entry points or imports."""
    info = f"nautilus_trader-{version}.dist-info"
    module = "nautilus_trader/core/nautilus_pyo3."
    if platform == "win_amd64":
        module += "cp312-win_amd64.pyd"
        native = bytearray(64 + 24 + 240)
        native[:2] = b"MZ"
        struct.pack_into("<I", native, 60, 64)
        struct.pack_into("<4sH", native, 64, b"PE\0\0", 0x8664)
        struct.pack_into("<HHH", native, 84, 240, 0x2000, 0x20B)
        if case == "win-32bit":
            struct.pack_into("<H", native, 86, 0x2100)
        if case == "win-arm":
            struct.pack_into("<H", native, 68, 0xAA64)
    else:
        arch = platform.removeprefix("manylinux_2_36_")
        module += f"cpython-312-{arch}-linux-gnu.so"
        native = bytearray(64)
        native[:7] = b"\x7fELF\x02\x01\x01"
        machine = 183 if arch == "aarch64" or case == "wrong-target" else 62
        struct.pack_into("<HHI", native, 16, 3, machine, 1)
        struct.pack_into("<H", native, 52, 64)
        if case == "freebsd":
            native[7] = 9
    if case == "wrong-abi":
        module = module.replace("312", "311")
    if case == "truncated":
        native = native[:20]
    if case == "wrong-info":
        info = "other-1.0.dist-info"
    tag = "cp312-cp312-" + platform
    if case == "wrong-tag":
        tag = "cp311-cp311-" + platform
    if case == "duplicate-tag":
        tag += "\nTag: " + tag
    if case == "wrong-version":
        version = "1.224.0"
    name = "other" if case == "wrong-name" else "nautilus_trader"
    pure = "true" if case == "pure" else "false"
    members = {
        module: bytes(native),
        f"{info}/METADATA": (
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        ).encode(),
        f"{info}/WHEEL": (
            f"Wheel-Version: 1.0\nRoot-Is-Purelib: {pure}\nTag: {tag}\n"
        ).encode(),
    }
    suffix = module.split("nautilus_pyo3.")[1]
    for path in (*HOST_PYTHON, *HOST_EXTENSIONS):
        if case == ("omit", path):
            continue
        if path in HOST_EXTENSIONS:
            members[f"nautilus_trader/{path}.{suffix}"] = bytes(native)
        else:
            members["nautilus_trader/" + path] = b"" if case == ("empty", path) else b"# fixture\n"
    for path in FORK_PYTHON:
        if case != ("omit", path):
            body = fork_sample(path)
            if case == ("drift", path):
                body += b"# other source\n"
            members["nautilus_trader/" + path] = b"" if case == ("empty", path) else body
    if case == "python-excluded":
        members[f"{info}/METADATA"] += b"Requires-Python: <3.0\n"
    elif case != "no-python":
        members[f"{info}/METADATA"] += b"Requires-Python: >=3.12,<3.15\n"
    if case == "missing":
        del members[module]
    if case == "duplicate-name":
        members[f"{info}/METADATA"] += b"nAmE: nautilus_trader\n"
    if case == "duplicate-version":
        members[f"{info}/METADATA"] += f"Version: {version}\n".encode()
    if case == "hidden-version":
        members[f"{info}/METADATA"] += b"Summary: test\rVersion: other\n"
    if case == "duplicate-pure":
        members[f"{info}/WHEEL"] += b"Root-Is-Purelib: false\n"
    if case == "oversize":
        members["nautilus_trader/large.bin"] = bytes(256 * 1024 + 1)
    if case == "total":
        for label in ("a", "b"):
            members[f"nautilus_trader/{label}.bin"] = bytes(140 * 1024)
    if case in {"compressed", "bad-peer"}:
        members[f"{info}/METADATA"] = (
            f"Metadata-Version: 2.4\r\nName: nautilus-trader\r\nVersion: {version}\r\n"
            "Requires-Python: <3.15,>=3.12\r\n"
            "Requires-Dist: example-one\r\nRequires-Dist: example-two\r\n"
            "Summary: Synthetic\r\n description\r\n\r\nVersion: not a header"
        ).encode()
        members[f"{info}/WHEEL"] += b"Generator: synthetic fixture\n"
        members[f"{info}/licenses/LICENSE"] = b"synthetic"
        members["nautilus_trader/py.typed"] = b""
        members["nautilus_trader/data.bin"] = random.Random(1).randbytes(
            500_000
        ) + bytes(3 << 20)
        peer = bytearray(native)
        if case == "bad-peer":
            peer[18] = 183
        members[module.replace("nautilus_pyo3", "model")] = bytes(peer)
    if case == "alias":
        members[f"{info}/metadata"] = b"inert"
    if case in (
        "../escape",
        "/root",
        "C:/wheel",
        r"a\b",
        "nautilus_trader/../evil",
        "nautilus_trader/NUL.txt",
    ):
        members[case] = b"inert"
    record = f"{info}/RECORD"
    rows = []
    for name, body in members.items():
        sha = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=")
        rows.append(f"{name},sha256={sha.decode()},{len(body)}")
    rows.append(f"{record},,")
    if case == "bad-hash":
        rows[0] = f"{module},sha256={'A' * 43},{len(native)}"
    if case == "bad-size":
        rows[0] = rows[0].rsplit(",", 1)[0] + ",0"
    if case == "bad-self":
        rows[-1] += "1"
    if case == "missing-row":
        rows.pop(0)
    if case == "extra-row":
        rows.append("undeclared,,")
    if case == "duplicate-row":
        rows.append(rows[0])
    members[record] = ("\n".join(rows) + "\n").encode()
    if case == "missing-record":
        del members[record]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, body in members.items():
            entry = zipfile.ZipInfo(name)
            if case in {"compressed", "bad-peer", "oversize", "total", "bad-deflate"}:
                entry.compress_type = zipfile.ZIP_DEFLATED
            modes = {"link": 0o120777, "executable": 0o100755, "device": 0o020644}
            mode = (
                0o100755 if name.endswith(".so") and case == "compressed" else 0o100644
            )
            entry.external_attr = modes.get(case, mode) << 16
            archive.writestr(entry, body)
        if case == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(entry, body)
    if case in {"disk-number", "comment-overrun"}:
        offset = buf.getvalue().rindex(b"PK\x01\x02")
        if case == "disk-number":
            struct.pack_into("<H", buf.getbuffer(), offset + 34, 1)
        else:
            struct.pack_into("<H", buf.getbuffer(), offset + 32, 7)
    if case == "corrupt":
        return buf.getvalue()[:-10]
    if case == "bad-deflate":
        buf.getbuffer()[30 + len(module)] |= 7  # Reserved DEFLATE block type.
    return buf.getvalue()


def sample(directory, wheel_case=None, *, make_pair=None, target_platform=None):
    files = {}

    def add(name, raw=None):
        raw = name.encode() if raw is None else raw
        (directory / name).write_bytes(raw)
        files[name] = digest(raw)
        return files[name]

    context, context_files = source_context()
    add("platform.tar", context)
    add("installer", (ROOT / "scripts/v4/install.sh").read_bytes())
    for name in (
        "toolchain.json",
        "release-notes.md",
        "platform-payload.tar",
    ):
        add(name)
    for path in (
        "nautilus_core/PATCH_REGISTER.md",
        "nautilus_core/Cargo.lock",
        "runner/requirements-ntcore-build.lock",
        "runner/requirements-runtime.lock",
        "runner/release-build-materials.env",
        "deploy/v4/compose.release.yml",
    ):
        add(Path(path).name, (ROOT / path).read_bytes())
    lock, fleet_digest = runpy.run_path(str(ROOT / "scripts/verify-v4-source-lock.py"))[
        "load_checked_yaml"
    ](ROOT / "config/v4/fleet.lock.yaml")
    delta = lock["nautilus_core"]["patch_register"]["delta_sha256"]
    config = {
        "scope": "synthetic-core",
        "desired_state": "DISABLED",
        "venue_access": False,
        "strategies": [],
    }
    add("config.schema.json", canonical_json_bytes({"const": config}))
    add("synthetic-config.json", canonical_json_bytes(config))
    add(
        "migration-compatibility.json",
        canonical_json_bytes(
            {
                "schema_head": "018_epoch_owned_progress",
                "sources": lock["materials"]["migrations"]["files"],
                "allowed_adoption_states": [],
                "upgrade_from": [],
                "rollback_to": [],
                "allow_downgrade": False,
            }
        ),
    )
    wheel_version = "1.224.0+ntv4.p" + delta[:12]
    for platform in PLATFORMS:
        target = (
            PLATFORMS[2] if wheel_case in {"win-arm", "win-32bit"}
            else target_platform or PLATFORMS[0]
        )
        case = wheel_case if platform == target or wheel_case == "compressed" else None
        add(
            f"nautilus_trader-{wheel_version}-cp312-cp312-{platform}.whl",
            wheel(wheel_version, platform, case),
        )
    images = {}
    for name in IMAGES:
        ref = "ghcr.io/neelmusic11/nt-v4-" + name
        platforms, sizes = {}, {}
        for arch in ("linux/amd64", "linux/arm64"):
            if make_pair is None:
                platforms[arch] = "sha256:" + digest((ref + arch).encode())
                sizes[arch] = 100
            else:
                platforms[arch], sizes[arch] = make_pair(
                    name, arch.split("/")[1], files["platform.tar"]
                )
        sha = add(
            name + ".index.json",
            canonical_json_bytes(
                {
                    "schemaVersion": 2,
                    "mediaType": "application/vnd.oci.image.index.v1+json",
                    "manifests": [
                        {
                            "platform": {
                                "os": "linux",
                                "architecture": arch.split("/")[1],
                            },
                            "digest": hash_value,
                            "size": sizes[arch],
                            "mediaType": "application/vnd.oci.image.manifest.v1+json",
                        }
                        for arch, hash_value in platforms.items()
                    ],
                }
            ),
        )
        images[name] = {
            "repository": ref,
            "digest": "sha256:" + sha,
            "platforms": platforms,
            "base_digest": "sha256:" + "1" * 64,
            "runtime_uid": 10001,
        }
        add(
            name + ".spdx.json",
            canonical_json_bytes(
                {
                    "spdxVersion": "SPDX-2.3",
                    "name": ref + "@sha256:" + sha,
                }
            ),
        )
        add(
            name + ".intoto.json",
            canonical_json_bytes(
                {
                    "_type": "https://in-toto.io/Statement/v1",
                    "predicateType": "https://slsa.dev/provenance/v1",
                    "subject": [{"name": ref, "digest": {"sha256": sha}}],
                    "predicate": {
                        "buildDefinition": {
                            "resolvedDependencies": [
                                {"name": "base-image", "digest": {"sha256": "1" * 64}}
                            ]
                        },
                        "runDetails": {"builder": {"id": "offline-test"}},
                    },
                }
            ),
        )
    pinned = (directory / "compose.release.yml").read_text()
    for name, image in images.items():
        variable = "NTV4_" + name.upper().replace("-", "_") + "_SHA256"
        pinned = pinned.replace("${" + variable + ":?required}", image["digest"][7:])
    add("compose.pinned.yml", pinned.encode())
    add(
        "payload.intoto.json",
        canonical_json_bytes(
            {
                "_type": "https://in-toto.io/Statement/v1",
                "predicateType": "https://slsa.dev/provenance/v1",
                "subject": [
                    {"name": name, "digest": {"sha256": sha}}
                    for name, sha in sorted(files.items())
                    if not name.endswith((".intoto.json", ".spdx.json", ".index.json"))
                ],
                "predicate": {"runDetails": {"builder": {"id": "offline-test"}}},
            }
        ),
    )
    return {
        "schema": "nt-v4-core-integrity/1",
        "version": "4.0.0-rc.1",
        "channel": "rc",
        "created_at": "2026-12-23T00:00:00Z",
        "scope": "synthetic-core",
        "strategies": [],
        "source": {
            "remote": "https://github.com/neelmusic11/Nautilus_Trader_V3",
            "commit": "a" * 40,
            "tree": "b" * 40,
            "context_files": context_files,
            "fleet_lock_sha256": fleet_digest,
        },
        "core": {
            "tag": "v1.224.0",
            "commit": "076fe374f769ab65654aa5d472f8970ae47607eb",
            "patch_delta_sha256": delta,
            "wheel_version": wheel_version,
        },
        "host": {
            "os": "ubuntu-24.04",
            "architectures": ["amd64", "arm64"],
            "minimum_free_bytes": 25000000000,
        },
        "installer_version": "1.0.0",
        "schema_head": "018_epoch_owned_progress",
        "upgrade_from": [],
        "rollback_to": [],
        "allow_downgrade": False,
        "ci": {
            "workflow_commit": "a" * 40,
            "run_id": 1234,
            "url": "https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/1234",
        },
        "builder": "offline-test",
        "qualification": "pending",
        "files": files,
        "images": images,
    }


def test_offline_verifier_and_schema_shipped():
    assert SCRIPT.is_file(), "PF10.1 needs an offline integrity verifier"
    assert (ROOT / "schemas/v4/release-manifest.schema.json").is_file()


@pytest.fixture
def check():
    return runpy.run_path(str(SCRIPT))["verify_integrity"]


def test_rehashed_wrong_target_wheel_with_matching_subjects(check, tmp_path):
    raw = canonical_json_bytes(sample(tmp_path, "wrong-target"))
    with pytest.raises(ValueError, match="wheel native target"):
        check(raw, digest(raw), tmp_path)


def test_compressed_multifile_wheels(check, tmp_path):
    raw = canonical_json_bytes(sample(tmp_path, "compressed"))
    assert check(raw, digest(raw), tmp_path)["integrity_checked"]


def test_wrong_target_peer_extension(check, tmp_path):
    raw = canonical_json_bytes(sample(tmp_path, "bad-peer"))
    with pytest.raises(ValueError, match="wheel native target"):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize(
    "case",
    [
        "wrong-name",
        "wrong-version",
        "wrong-info",
        "wrong-tag",
        "duplicate-tag",
        "pure",
        "wrong-abi",
        "win-arm",
        "win-32bit",
        "freebsd",
        "disk-number",
        "comment-overrun",
        "python-excluded",
        "no-python",
        "missing",
        "truncated",
        "corrupt",
        "bad-deflate",
        "duplicate-name",
        "duplicate-version",
        "duplicate-pure",
        "nautilus_trader/../evil",
        "hidden-version",
        "nautilus_trader/NUL.txt",
        "../escape",
        "/root",
        "C:/wheel",
        r"a\b",
        "alias",
        "duplicate",
        "link",
        "device",
        "executable",
        "bad-hash",
        "bad-size",
        "bad-self",
        "missing-row",
        "extra-row",
        "duplicate-row",
        "missing-record",
    ],
)
def test_invalid_rehashed_wheel(check, tmp_path, case):
    raw = canonical_json_bytes(sample(tmp_path, case))
    with pytest.raises(ValueError, match="wheel"):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize(
    "case,limit", [("oversize", "MEMBER_LIMIT"), ("total", "TOTAL_LIMIT")]
)
def test_wheel_expansion_limits(check, tmp_path, monkeypatch, case, limit):
    raw = canonical_json_bytes(sample(tmp_path, case))
    monkeypatch.setitem(check.__globals__, limit, 256 * 1024)
    with pytest.raises(ValueError, match="wheel size limit"):
        check(raw, digest(raw), tmp_path)


@pytest.fixture
def ci_case(tmp_path):
    raw = canonical_json_bytes(sample(tmp_path))
    profile = {
        "Classify baseline v2 CI route": [
            "Classify baseline v2 CI route"
        ],
        "m2b-fixture-contract": [
            "Run the complete fixture contract without network"
        ],
        "Lint scripts + compose": [
            "bash -n every shell script",
            "docker compose config validation"
        ],
        "Accounting release contract": [
            "Run the accounting release lane",
            "Run isolated accounting fixture regressions",
            "Run the Phase 2 accounting release lane",
            "Retain revision-labelled accounting evidence",
            "Verify V4 read-only dashboard on isolated loopback",
            "Retain V4 dashboard synthetic evidence"
        ],
        "Migration test suite": [
            "Run static-only migration tests",
            "Checkout fleet-locked strategy-main V4 provenance",
            "Checkout pinned pristine Nautilus V4 provenance",
            "Run V4 governance and fleet source-lock contracts",
            "Post Checkout pinned pristine Nautilus V4 provenance",
            "Post Checkout fleet-locked strategy-main V4 provenance"
        ]
    }
    ok = {"status": "completed", "conclusion": "success"}
    remote = "https://github.com/neelmusic11/Nautilus_Trader_V3"
    receipt = {
        "schema": "nt-v4-synthetic-ci/1",
        "manifest_sha256": digest(raw),
        "runs": [
            {
                **ok,
                "event": event,
                "headSha": "a" * 40,
                "databaseId": number,
                "attempt": attempt,
                "url": f"{remote}/actions/runs/{number}",
                "workflow": ".github/workflows/ci.yml",
                "workflowName": "CI — lint + migration test suite",
                "jobs": {
                    name: {**ok, "steps": {step: ok.copy() for step in steps}}
                    for name, steps in profile.items()
                },
            }
            for event, number, attempt in (("push", 1234, 2), ("pull_request", 5678, 1))
        ],
    }
    verify = runpy.run_path(str(SCRIPT))["check_ci_binding"]

    def check(body=None, **overrides):
        evidence = canonical_json_bytes(receipt) if body is None else body
        args = {
            "expected_sha256": digest(raw),
            "receipt": evidence,
            "receipt_sha256": digest(evidence),
            "push": (1234, 2),
            "pull_request": (5678, 1),
            **overrides,
        }
        return verify(raw, tmp_path, **args)

    return check, receipt


def test_ci_binding_is_not_qualification(ci_case, tmp_path):
    check, receipt = ci_case
    assert check() == {
        "ci_binding_checked": True,
        "manifest_sha256": receipt["manifest_sha256"],
        "signature_verified": False,
        "release_eligible": False,
    }
    (tmp_path / "installer").write_bytes(b"changed after CI")
    with pytest.raises(ValueError):
        check()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("field,value", [
    ("headSha", "b" * 40), ("status", "in_progress"), ("conclusion", "cancelled"),
    ("url", "https://example.invalid/runs/1234"), ("workflow", "other.yml"),
    ("workflowName", "other"), ("event", "schedule"), ("attempt", 4),
    ("databaseId", 2345), ("unexpected", True),
])
def test_ci_binding_rejects_rehashed_run_drift(ci_case, index, field, value):
    check, receipt = ci_case
    receipt["runs"][index][field] = value
    with pytest.raises(ValueError, match="CI"):
        check()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("case", [
    "missing", "duplicate", "extra", "skipped", "pending", "no_steps", "wrong_job",
    "failed_step", "pending_step", "skipped_step", "no_job", "manifest",
])
def test_ci_binding_requires_complete_success(ci_case, index, case):
    check, receipt = ci_case
    runs = receipt["runs"]
    jobs = runs[index]["jobs"]
    job = jobs["Accounting release contract"]
    key = "Verify V4 read-only dashboard on isolated loopback"
    step = job["steps"][key]
    if case == "missing":
        runs.pop(index)
    elif case == "duplicate":
        runs.append(runs[index])
    elif case == "extra":
        jobs["other"] = job
    elif case == "skipped":
        job["conclusion"] = "skipped"
    elif case == "pending":
        job["status"] = "queued"
    elif case == "no_steps":
        job["steps"] = {}
    elif case == "wrong_job":
        jobs["Migration test suite"]["steps"][key] = job["steps"].pop(key)
    elif case == "pending_step":
        step["status"] = "in_progress"
    elif case in ("failed_step", "skipped_step"):
        step["conclusion"] = "failure" if case == "failed_step" else "skipped"
    elif case == "no_job":
        del jobs["m2b-fixture-contract"]
    else:
        receipt["manifest_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="CI"):
        check()


@pytest.mark.parametrize("pin", [(True, 1), (0, 1), (1234, False), (1234, 0), (2**53, 1), [1234, 2], None])
def test_ci_binding_requires_valid_independent_id_and_attempt(ci_case, pin):
    check, _ = ci_case
    with pytest.raises(ValueError, match="invalid CI run identity"):
        check(push=pin)


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("name", [
    "Retain revision-labelled accounting evidence",
    "Retain V4 dashboard synthetic evidence",
])
@pytest.mark.parametrize("missing", [True, False])
def test_ci_binding_needs_each_retention_step(ci_case, index, name, missing):
    check, receipt = ci_case
    steps = receipt["runs"][index]["jobs"]["Accounting release contract"]["steps"]
    if missing:
        del steps[name]
    else:
        steps[name]["conclusion"] = "skipped"
    with pytest.raises(ValueError, match="CI evidence mismatch"):
        check()


def test_ci_binding_rejects_replay_even_with_matching_pins(ci_case):
    check, receipt = ci_case
    original = canonical_json_bytes(receipt)
    with pytest.raises(ValueError):
        check(receipt_sha256="f" * 64)
    with pytest.raises(ValueError):
        check(original + b"\n")
    first, second = receipt["runs"]
    second.update(databaseId=1234, url=first["url"])
    with pytest.raises(ValueError, match="repeated CI run"):
        check(pull_request=(1234, 1))
    second.update(databaseId=9999, url=first["url"].replace("1234", "9999"))
    first.update(databaseId=5678, url=first["url"].replace("1234", "5678"))
    with pytest.raises(ValueError, match="unbound CI run"):
        check(push=(5678, 2), pull_request=(9999, 1))
    second.update(databaseId=1234, url=first["url"].replace("5678", "1234"))
    assert check(push=(5678, 2), pull_request=(1234, 1))["ci_binding_checked"] is True


@pytest.fixture
def review_case(tmp_path):
    raw = canonical_json_bytes(sample(tmp_path))
    pins = {
        "author_id": 101,
        "reviewer_id": 102,
        "signer_id": 103,
        "trusted_key_sha256": digest(b"synthetic fingerprint input"),
    }
    receipt = {
        "schema": "nt-v4-synthetic-review/1",
        "decision": "approved",
        "manifest_sha256": digest(raw),
        "reviewer": "msaineelesh",
        "custodian": "neelesh",
        **pins,
    }
    verify = runpy.run_path(str(SCRIPT))["check_review_binding"]

    def check(record=None, **overrides):
        evidence = canonical_json_bytes(receipt) if record is None else record
        args = {
            **pins,
            "expected_sha256": digest(raw),
            "review": evidence,
            "review_sha256": digest(evidence),
            **overrides,
        }
        return verify(raw, tmp_path, **args)

    return check, receipt


def test_review_binding_is_not_authentication(review_case, tmp_path):
    check, receipt = review_case
    assert check() == {
        "review_binding_checked": True,
        "manifest_sha256": receipt["manifest_sha256"],
        "signature_verified": False,
        "release_eligible": False,
    }
    # Only the reviewer is required to be independent of both other roles.
    receipt["author_id"] = receipt["signer_id"]
    assert check(author_id=receipt["signer_id"])["release_eligible"] is False
    (tmp_path / "installer").write_bytes(b"changed after review")
    with pytest.raises(ValueError):
        check(author_id=receipt["signer_id"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", "nt-v4-synthetic-review/2"),
        ("decision", "withdrawn"),
        ("reviewer", "neelesh"),
        ("custodian", "msaineelesh"),
        ("reviewer", "MSAINEELESH"),
        ("manifest_sha256", "a" * 64),
        ("trusted_key_sha256", "b" * 64),
        ("author_id", 104),
        ("reviewer_id", 104),
        ("signer_id", 104),
        ("release_eligible", True),
        ("signature_verified", True),
    ],
)
def test_review_binding_rejects_substitution(review_case, field, value):
    check, receipt = review_case
    receipt[field] = value
    with pytest.raises(ValueError, match="review"):
        check()


@pytest.mark.parametrize("role", ["author_id", "reviewer_id", "signer_id"])
@pytest.mark.parametrize("value", [True, False, 0, -1, "102", None, 2**53])
def test_review_binding_requires_exact_principals(review_case, role, value):
    check, receipt = review_case
    receipt[role] = value if value != 2**53 else 1
    with pytest.raises(ValueError, match="principal"):
        check(**{role: value})


@pytest.mark.parametrize("role", ["author_id", "signer_id"])
def test_review_binding_denies_aliases(review_case, role):
    check, receipt = review_case
    receipt[role] = receipt["reviewer_id"]
    with pytest.raises(ValueError, match="principal"):
        check(**{role: receipt["reviewer_id"]})


@pytest.mark.parametrize("field", ["reviewer", "custodian", "signer_id", "decision"])
def test_review_binding_denies_missing_fields(review_case, field):
    check, receipt = review_case
    del receipt[field]
    with pytest.raises(ValueError, match="review"):
        check()


def test_review_binding_requires_separate_pins_and_exact_bytes(review_case):
    check, receipt = review_case
    raw = canonical_json_bytes(receipt)
    for invalid in (b"", b'{"decision":"approved",' + raw[1:], raw + b"\n", raw[:-1]):
        with pytest.raises(ValueError, match="review"):
            check(invalid)
    for field in ("expected_sha256", "review_sha256", "trusted_key_sha256"):
        for bad in ("", "0" * 64, "f" * 64, "A" * 64):
            with pytest.raises(ValueError):
                check(**{field: bad})
    receipt["trusted_key_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        check(trusted_key_sha256=receipt["trusted_key_sha256"])


@pytest.mark.parametrize(
    "path",
    [
        ("source", "commit"),
        ("source", "tree"),
        ("ci", "workflow_commit"),
        ("source", "fleet_lock_sha256"),
        ("source", "context_files", "ntv4/runtime/native_host.py"),
        ("core", "patch_delta_sha256"),
        ("files", "installer"),
        ("images", "manager", "digest"),
        ("images", "manager", "base_digest"),
        ("images", "manager", "platforms", "linux/amd64"),
        ("images", "manager", "platforms", "linux/arm64"),
    ],
)
def test_material_identity_rejects_zero_not_leading_zero(check, tmp_path, path):
    data = sample(tmp_path)
    target = data
    for key in path[:-1]:
        target = target[key]
    field = path[-1]
    prefix = "sha256:" if target[field].startswith("sha256:") else ""
    zero = prefix + "0" * (len(target[field]) - len(prefix))

    # Schema validity alone does not imply matching material bytes.
    schema = json.loads((ROOT / "schemas/v4/release-manifest.schema.json").read_bytes())
    target[field] = zero[:-1] + "1"
    Draft202012Validator(schema).validate(data)

    target[field] = zero
    if field == "base_digest":
        proof = tmp_path / "manager.intoto.json"
        proof.write_bytes(proof.read_bytes().replace(b"1" * 64, b"0" * 64))
        data["files"][proof.name] = digest(proof.read_bytes())
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError, match="unexpected manifest shape"):
        check(raw, digest(raw), tmp_path)


@pytest.fixture
def rc_copy(check, tmp_path):
    source = tmp_path / "candidate"
    source.mkdir()
    data = sample(source)
    raw = canonical_json_bytes(data)
    pin = digest(raw)
    original = check(raw, pin, source)
    copied = shutil.copytree(source, tmp_path / "copy")
    assert check(raw, pin, copied) == original == {
        "integrity_checked": True,
        "manifest_sha256": pin,
        "signature_verified": False,
        "release_eligible": False,
    }
    return copied, data, raw, pin


@pytest.mark.parametrize(
    "name,reason",
    [
        ("wheel", "artifact hash mismatch"),
        ("platform-payload.tar", "artifact hash mismatch"),
        ("installer", "artifact hash mismatch"),
        ("compose.pinned.yml", "artifact hash mismatch"),
        ("runner.index.json", "invalid evidence bytes"),
        ("missing", "payload inventory mismatch"),
        ("extra", "payload inventory mismatch"),
    ],
)
def test_rc_copy_rechecks_destination(check, rc_copy, name, reason):
    copied, data, raw, pin = rc_copy
    if name == "missing":
        (copied / "platform-payload.tar").rename(copied.parent / "omitted")
    elif name == "extra":
        (copied / "extra").write_bytes(b"unlisted")
    else:
        if name == "wheel":
            name = next(key for key in data["files"] if key.endswith(".whl"))
        path = copied / name
        path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(ValueError, match=reason):
        check(raw, pin, copied)


def test_rc_copy_rejects_rehashed_replacement(check, rc_copy):
    copied, data, raw, pin = rc_copy
    payload = copied / "platform-payload.tar"
    proof = copied / "payload.intoto.json"
    payload.write_bytes(b"internally consistent replacement")
    old = data["files"][payload.name]
    new = digest(payload.read_bytes())
    proof.write_bytes(proof.read_bytes().replace(old.encode(), new.encode()))
    data["files"][payload.name] = new
    data["files"][proof.name] = digest(proof.read_bytes())
    replacement = canonical_json_bytes(data)

    # Internally consistent evidence is insufficient without the original pin.
    replacement_pin = digest(replacement)
    assert check(replacement, replacement_pin, copied) == {
        "integrity_checked": True,
        "manifest_sha256": replacement_pin,
        "signature_verified": False,
        "release_eligible": False,
    }
    with pytest.raises(ValueError, match="unexpected manifest digest"):
        check(replacement, pin, copied)
    with pytest.raises(ValueError, match="artifact hash mismatch"):
        check(raw, pin, copied)


def test_core_integrity_does_not_authorize_release(check, tmp_path):
    data = sample(tmp_path)
    raw = canonical_json_bytes(data)
    result = check(raw, digest(raw), tmp_path)
    assert result == {
        "integrity_checked": True,
        "manifest_sha256": digest(raw),
        "signature_verified": False,
        "release_eligible": False,
    }
    with pytest.raises(ValueError):
        check(raw, "0" * 64, tmp_path)
    for invalid in (raw + b"\n", b'{"scope":"synthetic-core",' + raw[1:]):
        with pytest.raises(ValueError):
            check(invalid, digest(invalid), tmp_path)


@pytest.mark.parametrize(
    "path,value",
    [
        ("source.commit", "main"),
        ("source.tree", "a" * 39),
        ("source.remote", "other"),
        ("source.fleet_lock_sha256", "invalid"),
        ("signature_verified", True),
        ("release_eligible", True),
        ("qualification", "complete"),
        ("strategies", ["S11"]),
        ("images.runner.repository", "ghcr.io/other/runner"),
        ("images.manager.digest", "latest"),
        ("images.runner.digest", "sha256:" + "0" * 64),
        ("images.manager.runtime_uid", 0),
        ("images.manager.runtime_uid", 10002),
        ("images.manager.base_digest", "sha256:" + "c" * 64),
        ("images.manager.platforms.linux/arm64", "sha256:" + "b" * 64),
        ("images.manager.platforms", {"linux/amd64": "sha256:" + "a" * 64}),
        ("images.runner.extra", True),
        ("core.wheel_version", "1.224.0"),
        ("core.commit", "a" * 40),
        ("core.tag", "v1.225.0"),
        ("ci.workflow_commit", "b" * 40),
        ("ci.run_id", 1235),
        ("schema_head", "unknown"),
        ("version", "4.0.0"),
        ("created_at", "2026-02-30T00:00:00Z"),
        ("channel", "stable"),
        ("allow_downgrade", True),
        ("builder", "other"),
        ("images", {}),
    ],
)
def test_mutation_denied_even_after_rehash(check, tmp_path, path, value):
    data = sample(tmp_path)
    target = data
    *parents, key = path.split(".")
    for field in parents:
        target = target[field]
    target[key] = value
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "unlisted",
        "extra",
        "symlink",
        "changed",
        "path",
        "sbom",
        "provenance",
        "compose",
        "empty",
    ],
)
def test_exact_payload_and_subjects(check, tmp_path, case):
    data = sample(tmp_path)
    files = data["files"]
    if case == "missing":
        del files["installer"]
        (tmp_path / "installer").unlink()
    elif case in {"extra", "unlisted"}:
        (tmp_path / "additional").write_bytes(b"extra")
        if case == "extra":
            files["additional"] = digest(b"extra")
    elif case == "symlink":
        (tmp_path / "installer").unlink()
        (tmp_path / "installer").symlink_to("toolchain.json")
        files["installer"] = files["toolchain.json"]
    elif case == "changed":
        (tmp_path / "installer").write_bytes(b"tampered")
    elif case == "path":
        files["../installer"] = files.pop("installer")
    elif case == "empty":
        (tmp_path / "installer").write_bytes(b"")
        files["installer"] = digest(b"")
    else:
        name = {
            "sbom": "manager.spdx.json",
            "provenance": "manager.intoto.json",
            "compose": "compose.release.yml",
        }[case]
        raw = (
            b"services: {}"
            if case == "compose"
            else (tmp_path / name.replace("manager", "runner")).read_bytes()
        )
        (tmp_path / name).write_bytes(raw)
        files[name] = digest(raw)
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize("pattern", ["manager.spdx.json", "*.whl"])
def test_do_not_parse_different_bytes_than_those_hashed(
    check, tmp_path, monkeypatch, pattern
):
    data = sample(tmp_path)
    path = next(tmp_path.glob(pattern))
    original = Path.open
    reads = []

    def observe(self, *args, **kwargs):
        if self == path:
            reads.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", observe)
    raw = canonical_json_bytes(data)
    check(raw, digest(raw), tmp_path)
    assert len(reads) == 1


@pytest.mark.parametrize("case", ["wheel", "index"])
def test_cross_target_aliasing_denied(check, tmp_path, case):
    data = sample(tmp_path)
    if case == "wheel":
        first, second, *_ = sorted(tmp_path.glob("*.whl"))
        second.write_bytes(first.read_bytes())
        data["files"][second.name] = data["files"][first.name]
    else:
        manager, runner = data["images"]["manager"], data["images"]["runner"]
        original = manager["digest"][7:]
        manager.update(digest=runner["digest"], platforms=runner["platforms"])
        # Keep the pinned topology and payload subjects internally consistent:
        # only reuse of the runner identity should cause this rejection.
        pinned = tmp_path / "compose.pinned.yml"
        pinned.write_bytes(
            pinned.read_bytes().replace(
                original.encode(), runner["digest"][7:].encode()
            )
        )
        proof = tmp_path / "payload.intoto.json"
        new = digest(pinned.read_bytes())
        proof.write_bytes(
            proof.read_bytes().replace(
                data["files"][pinned.name].encode(), new.encode()
            )
        )
        data["files"][pinned.name] = new
        data["files"][proof.name] = digest(proof.read_bytes())
        for suffix in (".index.json", ".spdx.json", ".intoto.json"):
            target = tmp_path / ("manager" + suffix)
            raw = (
                (tmp_path / "runner.index.json").read_bytes()
                if suffix == ".index.json"
                else target.read_bytes().replace(
                    original.encode(), runner["digest"][7:].encode()
                )
            )
            target.write_bytes(raw)
            data["files"][target.name] = digest(raw)
    raw = canonical_json_bytes(data)
    reason = (
        "duplicate wheel across platforms"
        if case == "wheel"
        else "reused image identity"
    )
    with pytest.raises(ValueError, match=reason):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize("case", ["swapped-wheels", "installer", "self-base"])
def test_internal_subject_contradictions(check, tmp_path, case):
    data = sample(tmp_path)
    if case == "self-base":
        image = data["images"]["manager"]
        image["base_digest"] = image["digest"]
        path = tmp_path / "manager.intoto.json"
        path.write_bytes(
            path.read_bytes().replace(b"1" * 64, image["digest"][7:].encode())
        )
    elif case == "installer":
        (tmp_path / "installer").write_bytes((tmp_path / "toolchain.json").read_bytes())
    else:
        first, second, *_ = sorted(tmp_path.glob("*.whl"))
        a, b = first.read_bytes(), second.read_bytes()
        first.write_bytes(b)
        second.write_bytes(a)
    data["files"] = {p.name: digest(p.read_bytes()) for p in tmp_path.iterdir()}
    raw = canonical_json_bytes(data)
    reason = (
        "runtime image"
        if case == "self-base"
        else "payload provenance subject mismatch"
    )
    with pytest.raises(ValueError, match=reason):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize(
    "name",
    [
        "fleet",
        "Cargo.lock",
        "installer",
        "config.schema.json",
        "synthetic-config.json",
        "migration-compatibility.json",
    ],
)
def test_contradictory_material_even_with_matching_attestation(check, tmp_path, name):
    data = sample(tmp_path)
    if name == "fleet":
        data["source"]["fleet_lock_sha256"] = "1" * 64
    else:
        wrong = {
            "Cargo.lock": b"not the locked Cargo.lock",
            "installer": b"substituted preflight",
            "config.schema.json": b"{}",
            "synthetic-config.json": b'{"desired_state":"RUNNING"}',
            "migration-compatibility.json": b'{"allowed_adoption_states":["fresh"]}',
        }[name]
        (tmp_path / name).write_bytes(wrong)
        files = data["files"]
        proof = tmp_path / "payload.intoto.json"
        proof.write_bytes(
            proof.read_bytes().replace(files[name].encode(), digest(wrong).encode())
        )
        files[name] = digest(wrong)
        files[proof.name] = digest(proof.read_bytes())
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError, match="material"):
        check(raw, digest(raw), tmp_path)


def test_wheel_identity_uses_audited_delta_not_register_text(tmp_path):
    data = sample(tmp_path)
    lock, fleet = runpy.run_path(str(ROOT / "scripts/verify-v4-source-lock.py"))[
        "load_checked_yaml"
    ](ROOT / "config/v4/fleet.lock.yaml")
    register = lock["nautilus_core"]["patch_register"]
    assert (
        data["core"]["wheel_version"]
        == "1.224.0+ntv4.p" + register["delta_sha256"][:12]
    )
    assert data["core"]["patch_delta_sha256"] == register["delta_sha256"]
    assert data["files"]["PATCH_REGISTER.md"] == register["sha256"]
    assert data["source"]["fleet_lock_sha256"] == fleet


@pytest.mark.parametrize("case", ["archive", "tree", "commit", "extra", "changed"])
def test_manifest_rejects_mismatched_source_context(check, tmp_path, case):
    data = sample(tmp_path)
    source = data["source"]
    if case == "archive":
        path = tmp_path / "platform.tar"
        path.write_bytes(b"not the source context")
        proof = tmp_path / "payload.intoto.json"
        before = data["files"][path.name]
        after = digest(path.read_bytes())
        proof.write_bytes(proof.read_bytes().replace(before.encode(), after.encode()))
        data["files"][path.name] = after
        data["files"][proof.name] = digest(proof.read_bytes())
    elif case in {"tree", "commit"}:
        source[case] = "7" * 40
        data["ci"]["workflow_commit"] = source["commit"]
    else:
        declared = source.setdefault("context_files", {})
        name = "ntv4/runtime/" + ("extra.py" if case == "extra" else "native_host.py")
        declared[name] = "2" * 64
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError, match="source context"):
        check(raw, digest(raw), tmp_path)


def test_compose_pins_every_image_in_manifest(check, tmp_path):
    data = sample(tmp_path)
    pinned = tmp_path / "compose.pinned.yml"
    assert pinned.name in data["files"], "manifest must bind digest-resolved input"
    raw = pinned.read_bytes()
    assert b"$" not in raw
    for image in data["images"].values():
        assert (image["repository"] + "@" + image["digest"]).encode() in raw
    digest_a = data["images"]["runner"]["digest"].encode()
    digest_b = data["images"]["postgres"]["digest"].encode()
    pinned.write_bytes(raw.replace(digest_a, digest_b))
    new = digest(pinned.read_bytes())
    proof = tmp_path / "payload.intoto.json"
    proof.write_bytes(proof.read_bytes().replace(digest(raw).encode(), new.encode()))
    data["files"][proof.name] = digest(proof.read_bytes())
    data["files"][pinned.name] = new
    manifest = canonical_json_bytes(data)
    with pytest.raises(ValueError, match="pinned topology"):
        check(manifest, digest(manifest), tmp_path)


# RFC 8032 §7.1, TEST 2: verification data only. No private or deployment key.
VECTOR_PUBLIC = bytes.fromhex(
    "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
)
VECTOR_SIGNATURE = bytes.fromhex(
    "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
    "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
)


def test_detached_public_verification():
    verify = runpy.run_path(str(SCRIPT))["verify_detached"]
    pub, sig, pin = VECTOR_PUBLIC, VECTOR_SIGNATURE, digest(VECTOR_PUBLIC)
    assert verify(b"r", sig, pub, pin) is None
    for case in (
        (b"R", sig, pub, pin),
        (b"r", sig[:-1], pub, pin),
        (b"r", sig + b"\n", pub, pin),
        (b"r", sig[:-1] + b"x", pub, pin),
        (b"r", sig, pub, "0" * 64),
        (b"r", sig, pub, pin + "\n"),
        (b"r", sig, pub[:-1], digest(pub[:-1])),
    ):
        with pytest.raises(ValueError):
            verify(*case)


def test_detached_cli_cannot_label_an_unsigned_manifest(tmp_path):
    payload = tmp_path / "payload"
    payload.mkdir()
    raw = canonical_json_bytes(sample(payload))
    manifest = tmp_path / "manifest"
    manifest.write_bytes(raw)
    public = tmp_path / "public"
    signature = tmp_path / "signature"
    public.write_bytes(VECTOR_PUBLIC)
    signature.write_bytes(VECTOR_SIGNATURE)
    cmd = [
        sys.executable,
        "-B",
        str(SCRIPT),
        "--manifest",
        str(manifest),
        "--payload",
        str(payload),
        "--expected-sha256",
        digest(raw),
    ]
    args = [
        "--signature",
        str(signature),
        "--trusted-public-key",
        str(public),
        "--trusted-key-sha256",
        digest(VECTOR_PUBLIC),
    ]
    result = subprocess.run(cmd + args, capture_output=True, text=True)
    assert result.returncode == 2
    assert (
        result.stdout
        == "INVALID_EVIDENCE signature_verified=false release_eligible=false\n"
    )
    for extra in [args[:2], args[2:], ["--integrity-only", *args]]:
        failed = subprocess.run(cmd + extra, capture_output=True)
        assert failed.returncode == 2
        assert b"signature_verified=true" not in failed.stdout


@pytest.mark.parametrize("error,missing", [
    (ModuleNotFoundError, "cryptography"),
    (ModuleNotFoundError, "synthetic_verifier_dependency"),
    (ImportError, "synthetic_verifier_dependency"),
])
def test_required_verifier_import_failure_blocks_signature_check(tmp_path, monkeypatch, capsys, error, missing):
    cli = runpy.run_path(str(SCRIPT))["main"]
    # No signed material or keys. Require the verifier to reach its import.
    def unexpected_integrity_check(*args):
        pytest.fail("continued to integrity checks after a required verifier import failed")

    monkeypatch.setitem(cli.__globals__, "verify_integrity", unexpected_integrity_check)
    manifest, signature, public = (tmp_path / n for n in ("body", "sig", "pub"))
    manifest.write_bytes(b"{}")
    signature.write_bytes(bytes(64))
    public.write_bytes(bytes(32))
    monkeypatch.setattr(sys, "argv", [
        str(SCRIPT), "--manifest", str(manifest), "--payload", str(tmp_path),
        "--expected-sha256", digest(b"{}"), "--signature-check-only",
        "--signature", str(signature), "--trusted-public-key", str(public),
        "--trusted-key-sha256", digest(bytes(32)),
    ])
    original = builtins.__import__
    attempts = []

    def unavailable(name, *args, **kwargs):
        if name == "cryptography.exceptions":
            attempts.append(name)
            raise error("synthetic import failure", name=missing)
        return original(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", unavailable)
        assert cli() == 2
    assert attempts == ["cryptography.exceptions"]
    assert capsys.readouterr() == ("INVALID_EVIDENCE signature_verified=false release_eligible=false\n", "")


def test_detached_mode_binds_one_manifest_read_without_release(
    tmp_path, monkeypatch, capsys
):
    # Simulate only a successful public verifier return. The real published
    # verification vector is tested above; no manifest is signed here.
    payload = tmp_path / "payload"
    payload.mkdir()
    raw = canonical_json_bytes(sample(payload))
    manifest = tmp_path / "manifest"
    signature = tmp_path / "signature"
    public = tmp_path / "public"
    signature.write_bytes(VECTOR_SIGNATURE)
    public.write_bytes(VECTOR_PUBLIC)
    cli = runpy.run_path(str(SCRIPT))["main"]
    pin = digest(VECTOR_PUBLIC)
    args = [
        str(SCRIPT),
        "--manifest",
        str(manifest),
        "--payload",
        str(payload),
        "--expected-sha256",
        digest(raw),
        "--signature",
        str(signature),
        "--trusted-public-key",
        str(public),
        "--trusted-key-sha256",
        pin,
    ]
    calls = []

    def record(*inputs):
        calls.append(inputs)
        manifest.write_bytes(b"changed after public verifier read")

    monkeypatch.setitem(cli.__globals__, "verify_detached", record)
    for flags, code in (([], 6), (["--signature-check-only"], 0)):
        manifest.write_bytes(raw)
        monkeypatch.setattr(sys, "argv", args + flags)
        assert cli() == code
        assert (
            capsys.readouterr().out
            == "SIGNATURE_MATCH signature_verified=true release_eligible=false\n"
        )
    assert calls == [(raw, VECTOR_SIGNATURE, VECTOR_PUBLIC, pin)] * 2
    monkeypatch.setattr(sys, "argv", args + ["--trusted-key-sha256", pin])
    with pytest.raises(SystemExit) as error:
        cli()
    assert error.value.code == 2
    assert len(calls) == 2


def test_cli_never_accepts_unverified_release(check, tmp_path):
    payload = tmp_path / "payload"
    payload.mkdir()
    raw = canonical_json_bytes(sample(payload))
    manifest = tmp_path / "release-manifest.json"
    manifest.write_bytes(raw)
    cmd = [
        sys.executable,
        "-B",
        str(SCRIPT),
        "--manifest",
        str(manifest),
        "--payload",
        str(payload),
        "--expected-sha256",
        digest(raw),
    ]
    denied = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert denied.returncode == 6 and "release_eligible=false" in denied.stdout
    offline = subprocess.run(
        cmd + ["--integrity-only"], capture_output=True, text=True, check=False
    )
    assert offline.returncode == 0 and "signature_verified=false" in offline.stdout
    assert "release_eligible=false" in offline.stdout

    raw = canonical_json_bytes(sample(payload, "corrupt"))
    manifest.write_bytes(raw)
    cmd[-1] = digest(raw)
    invalid = subprocess.run(
        cmd + ["--integrity-only"], capture_output=True, text=True, check=False
    )
    assert invalid.returncode == 2 and not invalid.stderr
    assert (
        invalid.stdout
        == "INVALID_EVIDENCE signature_verified=false release_eligible=false\n"
    )


def metadata_sample(root, case=None):
    """Rebuild the fixture index, config references and all enclosing subjects."""
    documents = {}

    def make_pair(role, arch, context):
        target = case if (role, arch) == ("runner", "arm64") else None
        labels = {
            "org.opencontainers.image.revision": "a" * 40,
            "nt.v4.tree": "b" * 40,
            "nt.v4.context.sha256": context,
            "nt.v4.role": role,
        }
        config = {
            "architecture": arch, "os": "linux",
            "config": {"User": "10001", "Labels": labels},
        }
        if target == "role":
            labels["nt.v4.role"] = "other"
        elif target == "revision":
            labels["org.opencontainers.image.revision"] = "b" * 40
        elif target == "tree":
            labels["nt.v4.tree"] = "d" * 40
        elif target == "context":
            labels["nt.v4.context.sha256"] = "c" * 64
        elif target == "arch":
            config["architecture"] = "386"
        elif target == "os":
            config["os"] = "windows"
        elif target == "root":
            config["config"]["User"] = "0"
        elif target == "uid-number":
            config["config"]["User"] = 10001
        elif target == "extra":
            config["config"]["Env"] = ["UNDECLARED=yes"]
        body = canonical_json_bytes(config)
        if target == "duplicate":
            body = b'{"architecture":"amd64",' + body[1:]
        elif target == "trailing":
            body += b" "
        descriptor = {
            "mediaType": "application/vnd.oci.image.config.v1+json",
            "digest": "sha256:" + digest(body),
            "size": len(body),
        }
        if target == "config-size":
            descriptor["size"] += 1
        elif target == "config-digest":
            descriptor["digest"] = "sha256:" + "3" * 64
        elif target == "config-kind":
            descriptor["mediaType"] = "text/plain"
        child = canonical_json_bytes({
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": descriptor,
            "layers": ["unexpected"] if target == "layers" else [],
        })
        documents[role, "linux/" + arch] = (child, body)
        pin = digest(b"x" * len(child) if target == "child-digest" else child)
        return "sha256:" + pin, len(child) + int(target == "child-size")

    return canonical_json_bytes(sample(root, make_pair=make_pair)), documents


def test_platform_metadata_exact_inventory(check, tmp_path):
    raw, docs = metadata_sample(tmp_path)
    ordinary = check(raw, digest(raw), tmp_path)
    assert "config_digests" not in ordinary
    assert len(docs) == 22
    expected = {role: {} for role in IMAGES}
    for (role, platform), (_, body) in docs.items():
        expected[role][platform] = "sha256:" + digest(body)
    assert check.__globals__["check_image_binding"](
        raw, tmp_path, expected_sha256=digest(raw), metadata=docs,
    ) == {**ordinary, "config_digests": expected, "runtime_verified": False}


@pytest.mark.parametrize("case", [
    "role", "revision", "tree", "context", "arch", "os", "root", "uid-number",
    "extra", "duplicate", "trailing", "config-size", "config-digest",
    "config-kind", "layers", "child-size", "child-digest",
])
def test_platform_metadata_rehashed_contradiction(check, tmp_path, case):
    raw, docs = metadata_sample(tmp_path, case)
    assert check(raw, digest(raw), tmp_path)["integrity_checked"]
    bind = check.__globals__["check_image_binding"]
    with pytest.raises(ValueError, match="platform metadata"):
        bind(raw, tmp_path, expected_sha256=digest(raw), metadata=docs)


@pytest.mark.parametrize("case", [
    "missing", "extra", "swapped-role", "swapped-arch", "mutable-child",
    "mutable-config", "other-config", "list", "child", "manifest", "pin",
    "payload", "non-mapping", "oversize", "oversize-child",
])
def test_platform_metadata_detached_evidence(check, tmp_path, case):
    raw, docs = metadata_sample(tmp_path)
    pin = digest(raw)
    key = ("manager", "linux/amd64")
    child, config = docs[key]
    if case == "missing":
        del docs["telegram-relay", "linux/arm64"]
    elif case == "extra":
        docs["unknown", "linux/amd64"] = docs[key]
    elif case == "swapped-role":
        docs[key] = docs["runner", key[1]]
    elif case == "swapped-arch":
        docs[key] = docs[key[0], "linux/arm64"]
    elif case == "mutable-child":
        docs[key] = (bytearray(child), config)
    elif case == "mutable-config":
        docs[key] = (child, bytearray(config))
    elif case == "other-config":
        docs[key] = (child, docs["runner", key[1]][1])
    elif case == "list":
        docs[key] = [child, config]
    elif case == "child":
        docs[key] = (child + b" ", config)
    elif case == "manifest":
        raw = bytearray(raw)
    elif case == "pin":
        pin = "a" * 64
    elif case == "payload":
        (tmp_path / "release-notes.md").write_bytes(b"replacement")
    elif case == "non-mapping":
        docs = list(docs.items())
    elif case in ("oversize", "oversize-child"):
        excess = b"x" * ((1 << 20) + 1)
        docs[key] = (child, excess) if case == "oversize" else (excess, config)
    bind = check.__globals__["check_image_binding"]
    reason = "invalid platform metadata pair" if case.startswith("oversize") else None
    with pytest.raises(ValueError, match=reason):
        bind(raw, tmp_path, expected_sha256=pin, metadata=docs)


@pytest.mark.parametrize("case", ["variant", "inline-data", "other-subject"])
def test_platform_metadata_index_conflicts(check, tmp_path, monkeypatch, case):
    encode = canonical_json_bytes

    def alter_index(document):
        if isinstance(document, dict) and "manifests" in document:
            entry = document["manifests"][0]
            if case == "variant":
                entry["platform"]["variant"] = "undeclared"
            elif case == "inline-data":
                entry["data"] = "e30="
            elif case == "other-subject":
                document["subject"] = {"digest": "sha256:" + "b" * 64}
        return encode(document)

    with monkeypatch.context() as patch:
        patch.setitem(sample.__globals__, "canonical_json_bytes", alter_index)
        raw, docs = metadata_sample(tmp_path)
    assert check(raw, digest(raw), tmp_path)["integrity_checked"]
    bind = check.__globals__["check_image_binding"]
    with pytest.raises(ValueError, match="platform metadata"):
        bind(raw, tmp_path, expected_sha256=digest(raw), metadata=docs)


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("case", [
    *(("omit", path) for path in (*HOST_PYTHON, *HOST_EXTENSIONS)),
    *(("empty", path) for path in HOST_PYTHON),
])
def test_missing_host_module_with_coherent_record(check, platform, case):
    verify = check.__globals__["_verify_wheel"]
    version = "1.224.0+ntv4.p123456789abc"
    with pytest.raises(ValueError, match="wheel host module"):
        verify(wheel(version, platform, case), version, platform)


def test_rehashed_missing_host_module(check, tmp_path):
    raw = canonical_json_bytes(sample(tmp_path, ("omit", "live/node.py")))
    with pytest.raises(ValueError, match="wheel host module"):
        check(raw, digest(raw), tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("path", FORK_PYTHON)
@pytest.mark.parametrize("action", ["omit", "empty"])
def test_fork_python_each_member(check, platform, path, action):
    version = "1.224.0+ntv4.p123456789abc"
    with pytest.raises(ValueError, match="wheel (host|fork) module"):
        check.__globals__["_verify_wheel"](
            wheel(version, platform, (action, path)), version, platform
        )


@pytest.mark.parametrize("platform", PLATFORMS)
def test_fork_python_cross_platform(check, tmp_path, platform):
    data = sample(tmp_path, ("drift", "live/reconciliation.py"), target_platform=platform)
    raw = canonical_json_bytes(data)
    with pytest.raises(ValueError, match="inconsistent wheel fork"):
        check(raw, digest(raw), tmp_path)


def test_fork_python_matching_wheels_not_proof(check, tmp_path):
    raw = canonical_json_bytes(sample(tmp_path))
    assert check(raw, digest(raw), tmp_path)["integrity_checked"]
    with pytest.raises(ValueError, match="fork source mismatch"):
        check.__globals__["check_fork_python"](raw, digest(raw), tmp_path)


def test_fork_python_exact_comparison(check, tmp_path, monkeypatch):
    assert len(set(FORK_PYTHON)) == len(FORK_PYTHON) == 15
    trusted = tmp_path / "trusted"
    payload = tmp_path / "payload"
    payload.mkdir()
    for path in FORK_PYTHON:
        source = trusted / path
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(fork_sample(path))
    monkeypatch.setitem(check.__globals__, "FORK_SOURCE", trusted)
    raw = canonical_json_bytes(sample(payload, "compressed"))
    compare = check.__globals__["check_fork_python"]
    with pytest.raises(ValueError, match="unexpected manifest digest"):
        compare(raw, "a" * 64, payload)
    result = compare(raw, digest(raw), payload)
    assert result == {
        "integrity_checked": True,
        "manifest_sha256": digest(raw),
        "fork_python_checked": True,
        "signature_verified": False,
        "release_eligible": False,
    }
    for path in FORK_PYTHON:
        source = trusted / path
        source.write_bytes(b"# wrong source\n")
        with pytest.raises(ValueError, match="fork source mismatch"):
            compare(raw, digest(raw), payload)
        source.write_bytes(fork_sample(path))


def _dependency_archive(name, tag, case):
    info = f"{name}-1.0.dist-info"
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(f"{name}/__init__.py", b"# non-executable fixture\n")
        if case != "missing-metadata":
            package = "other" if case == "wrong-name" else name
            version = "2.0" if case == "wrong-version" else "1.0"
            extra = "Version: 2.0\n" if case == "two-versions" else ""
            extra += {
                "python-excluded": "Requires-Python: >=3.13\n",
                "patch-excluded": "Requires-Python: !=3.12.8\n",
                "bad-python": "Requires-Python: nope\n",
                "comma-python": "Requires-Python: ,\n",
                "commas-python": "Requires-Python: , ,\n",
                "no-constraint": "",
                "nonascii-python": "Requires-Python: ≥3.9\n",
                "two-python": "Requires-Python: >=3\nRequires-Python: <4\n",
            }.get(case, "Requires-Python: >=3.9\n")
            header = {
                "no-metadata-version": "",
                "metadata-draft": "Metadata-Version: 2.0\n",
                "two-metadata-versions": "Metadata-Version: 2.1\nMetadata-Version: 2.2\n",
                "invalid-metadata-version": "Metadata-Version: invalid\n",
            }.get(case, "Metadata-Version: 2.1\n")
            if case == "nonascii-name":
                package = "binäry"
            archive.writestr(
                f"{info}/METADATA", f"{header}Name: {package}\nVersion: {version}\n{extra}",
            )
        if case != "missing-wheel":
            value = "cp312-cp312-win_amd64" if case == "wrong-tag" else tag
            if case == "nonascii-tag":
                value = "py3-none-äny"
            archive.writestr(f"{info}/WHEEL", f"Wheel-Version: 1.0\nTag: {value}\n")
        if case == "extra-info":
            archive.writestr("other-1.0.dist-info/METADATA", "Name: other\n")
    return data.getvalue()


def _runtime_set(root, case=None, override=None, *, shared_tag="py3-none-any"):
    plain = _dependency_archive("my_lib", shared_tag, None)
    files = {}
    hashes = []
    for target, arch in (("amd64", "x86_64"), ("arm64", "aarch64")):
        folder = root / target
        folder.mkdir()
        shared = folder / f"my_lib-1.0-{shared_tag}.whl"
        shared.write_bytes(plain)
        tag = f"cp39-abi3-manylinux_2_17_{arch}.manylinux2014_{arch}"
        if target == "arm64" and override:
            tag = override
        raw = _dependency_archive("binary", tag, case if target == "arm64" else None)
        binary = folder / f"binary-1.0-{tag}.whl"
        binary.write_bytes(raw)
        files[target] = (shared, binary)
        hashes.append(digest(raw))
    lock = (
        f"# CPython 3.12\nMy-Lib==1.0 --hash=sha256:{digest(plain)}\n"
        f"binary==1.0 --hash=sha256:{hashes[0]} --hash=sha256:{hashes[1]}\n"
    ).encode()
    return lock, files


def test_runtime_wheel_exact_receipt(check, tmp_path):
    lock, files = _runtime_set(tmp_path)
    result = check.__globals__["check_runtime_wheels"](tmp_path, lock, digest(lock), python_version="3.12.8")
    expected = {}
    for target, paths in files.items():
        expected[target] = {
            name: {"filename": path.name, "sha256": digest(path.read_bytes()),
                   "tag": path.name.split("-", 2)[2][:-4]}
            for name, path in zip(("my-lib", "binary"), paths, strict=True)
        }
    assert result == {
        "lock_sha256": digest(lock), "python_version": "3.12.8",
        "targets": expected, "release_eligible": False,
    }


def test_runtime_wheel_project_lock(check):
    raw = (ROOT / "runner/requirements-runtime.lock").read_bytes()
    pins = check.__globals__["_runtime_pins"](raw, digest(raw))
    assert len(pins) == 29 and sum(len(hashes) for _, hashes in pins.values()) == 41
    assert pins["pyyaml"][0] == "6.0.3"
    assert pins["typing-extensions"][0] == "4.16.0"


@pytest.mark.parametrize("case", [
    "missing-metadata", "wrong-name", "wrong-version", "two-versions",
    "missing-wheel", "wrong-tag", "extra-info", "pin", "tamper", "source",
    "missing", "extra", "other-version", "alias", "symlink", "linked-root",
    "linked-folder", "extra-folder", "missing-folder", "non-wheel",
    "duplicate-pin", "unpinned", "empty-lock", "wrong-lock-version",
    "python-excluded", "patch-excluded", "bad-python", "two-python",
    "no-metadata-version", "two-metadata-versions", "invalid-metadata-version",
    "nonascii-python", "nonascii-name", "nonascii-tag",
    "metadata-draft", "comma-python", "commas-python",
    "unused-hash", "duplicate-hash", "extra-requirement", "missing-requirement",
])
def test_runtime_wheel_rejects_incomplete_set(check, tmp_path, case):
    root = tmp_path / "set"
    root.mkdir()
    lock, files = _runtime_set(root, case)
    shared, binary = files["arm64"]
    if case == "missing":
        binary.rename(tmp_path / "outside")
    elif case == "extra":
        (root / "amd64" / "other-1.0-py3-none-any.whl").write_bytes(shared.read_bytes())
    elif case == "missing-folder":
        binary.parent.rename(tmp_path / "elsewhere")
    elif case == "extra-folder":
        (root / "windows").mkdir()
    elif case == "linked-root":
        alias = tmp_path / "alias"
        alias.symlink_to(root, target_is_directory=True)
        root = alias
    elif case == "linked-folder":
        moved = binary.parent.rename(tmp_path / "elsewhere")
        binary.parent.symlink_to(moved, target_is_directory=True)
    elif case == "alias":
        shared.with_name("My_Lib-1.0-py3-none-any.whl").write_bytes(shared.read_bytes())
    elif case == "symlink":
        moved = shared.rename(tmp_path / "elsewhere")
        shared.symlink_to(moved)
    elif case == "tamper":
        binary.write_bytes(binary.read_bytes() + b"x")
    elif case == "source":
        shared.rename(shared.with_suffix(".tar.gz"))
    elif case == "other-version":
        shared.rename(shared.with_name("my_lib-2.0-py3-none-any.whl"))
    elif case == "non-wheel":
        for path, _ in files.values():
            lock = lock.replace(digest(path.read_bytes()).encode(), digest(b"not zip").encode())
            path.write_bytes(b"not zip")
    elif case == "empty-lock":
        lock = b"# empty\n"
    elif case == "duplicate-pin":
        lock += lock.splitlines()[1].replace(b"My-Lib", b"my_lib") + b"\n"
    elif case == "unpinned":
        lock += b"other==1.0\n"
    elif case == "wrong-lock-version":
        lock = lock.replace(b"My-Lib==1.0", b"My-Lib==2.0")
    elif case in {"unused-hash", "duplicate-hash"}:
        extra = digest(shared.read_bytes()) if case == "duplicate-hash" else "e" * 64
        lock = lock.replace(b"\nbinary", f" --hash=sha256:{extra}\nbinary".encode())
    elif case == "extra-requirement":
        lock += b"other==1.0 --hash=sha256:" + b"e" * 64 + b"\n"
    elif case == "missing-requirement":
        lock = lock.splitlines()[2] + b"\n"
    pin = "c" * 64 if case == "pin" else digest(lock)
    with pytest.raises(ValueError):
        check.__globals__["check_runtime_wheels"](root, lock, pin, python_version="3.12.8")


@pytest.mark.parametrize("tag", [
    "cp312-cp312-win_amd64", "cp311-cp311-manylinux_2_17_aarch64",
    "cp313-abi3-manylinux_2_17_aarch64", "cp312-cp312-manylinux_2_37_aarch64",
    "cp312-cp312-manylinux2014_x86_64", "cp312-cp312-musllinux_1_2_aarch64",
    "cp312-cp312-manylinux_2_36_aarch64.manylinux_2_36_x86_64", "py3-none-any",
])
def test_runtime_wheel_target_mismatch(check, tmp_path, tag):
    lock, _ = _runtime_set(tmp_path, override=tag)
    with pytest.raises(ValueError):
        check.__globals__["check_runtime_wheels"](tmp_path, lock, digest(lock), python_version="3.12.8")


@pytest.mark.parametrize("version", [None, "3.12", "3.12.0rc1", "3.11.9", "3.13.0", "3.12.08"])
def test_runtime_wheel_requires_exact_interpreter(check, tmp_path, version):
    lock, _ = _runtime_set(tmp_path)
    with pytest.raises(ValueError, match="interpreter"):
        check.__globals__["check_runtime_wheels"](
            tmp_path, lock, digest(lock), python_version=version
        )


@pytest.mark.parametrize("tag", [
    "py3.-none-any", "py3.!!!-none-any", "py3.py3-none-any",
    "py3-none.-any", "py3-none-any.any", "py3.none-none-any",
    "cp312-cp312.-manylinux_2_17_aarch64", "cp312-cp312.!!!-manylinux_2_17_aarch64",
    "cp312-cp312.abi!!!-manylinux_2_17_aarch64",
])
def test_runtime_wheel_malformed_atoms(check, tmp_path, tag):
    kwargs = {"shared_tag": tag} if tag.startswith("py") else {"override": tag}
    lock, _ = _runtime_set(tmp_path, **kwargs)
    with pytest.raises(ValueError):
        check.__globals__["check_runtime_wheels"](
            tmp_path, lock, digest(lock), python_version="3.12.8"
        )


def test_runtime_wheel_multiple_interpreters(check, tmp_path):
    lock, _ = _runtime_set(tmp_path, shared_tag="py2.py3-none-any")
    check.__globals__["check_runtime_wheels"](
        tmp_path, lock, digest(lock), python_version="3.12.8"
    )


def test_runtime_wheel_optional_constraint(check, tmp_path):
    lock, _ = _runtime_set(tmp_path, "no-constraint")
    check.__globals__["check_runtime_wheels"](
        tmp_path, lock, digest(lock), python_version="3.12.8"
    )
