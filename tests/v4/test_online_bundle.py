"""Synthetic PF10.2 distribution; inspect bytes only, never run or extract them."""

import gzip
from hashlib import sha256
from pathlib import Path
import runpy
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/v4/assemble-online-bundle.py"
FIXTURE = runpy.run_path(str(ROOT / "tests/v4/test_release_manifest.py"))
PUBLIC = FIXTURE["VECTOR_PUBLIC"]
SIGNATURE = FIXTURE["VECTOR_SIGNATURE"]
canonical = FIXTURE["canonical_json_bytes"]
MIB = 1 << 20


def digest(data):
    return sha256(data).hexdigest()


def assembler():
    assert SCRIPT.is_file(), "missing online assembler"
    return runpy.run_path(str(SCRIPT))["assemble_online"]


def inputs(directory, manifest):
    raw = canonical(manifest)
    return raw, digest(raw), directory, SIGNATURE, PUBLIC, digest(PUBLIC)


def stub_signature(build, monkeypatch, raw):
    calls = []

    def record(document, signature, public, fingerprint):
        assert (document, signature, public, fingerprint) == (
            raw,
            SIGNATURE,
            PUBLIC,
            digest(PUBLIC),
        )
        calls.append(document)

    monkeypatch.setitem(build.__globals__, "verify_detached", record)
    return calls


def expected_files(directory, raw):
    selected = [
        "installer",
        "compose.release.yml",
        "compose.pinned.yml",
        "config.schema.json",
        "synthetic-config.json",
        "migration-compatibility.json",
        "release-notes.md",
        *(name + ".spdx.json" for name in FIXTURE["IMAGES"]),
    ]
    files = {
        "release-manifest.json": raw,
        "release-manifest.sig": SIGNATURE,
        "release-verification.pub": PUBLIC,
        **{"payload/" + name: (directory / name).read_bytes() for name in selected},
    }
    files["SHA256SUMS"] = b"".join(
        f"{digest(files[name])}  {name}\n".encode("ascii") for name in sorted(files)
    )
    return files


def test_exact_reproducible_online_profile(tmp_path, monkeypatch):
    build = assembler()
    manifest = FIXTURE["sample"](tmp_path)
    manifest["version"] = "4.2.1-rc.3"
    args = inputs(tmp_path, manifest)
    calls = stub_signature(build, monkeypatch, args[0])
    expected = expected_files(tmp_path, args[0])
    name, compressed = build(*args)
    assert name == "nt-v4-4.2.1-rc.3-online-linux-amd64.tar.gz"
    assert (name, compressed) == build(*args)
    assert calls == [args[0], args[0]]
    assert compressed[:8] == b"\x1f\x8b\x08\x00\x00\x00\x00\x00"
    raw = gzip.decompress(compressed)
    assert len(expected) == 22
    offset = 0
    for path, body in sorted(expected.items()):
        header = tarfile.TarInfo(path)
        header.mode = 0o644
        header.size = len(body)
        assert raw[offset : offset + 512] == header.tobuf(tarfile.USTAR_FORMAT)
        offset += 512
        padded = (len(body) + 511) // 512 * 512
        assert raw[offset : offset + padded] == body.ljust(padded, b"\0")
        offset += padded
    assert len(raw) % tarfile.RECORDSIZE == 0
    assert len(raw) >= offset + 1024 and not any(raw[offset:])

    # Independently materialize only fixture bytes already compared above.
    # The target gets neither the source tree nor the build inventory.
    staged = tmp_path / "online"
    for rel, content in expected.items():
        target = staged / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    trusted_key = tmp_path / "independent-public"
    trusted_key.write_bytes(PUBLIC)
    host = runpy.run_path(str(ROOT / "tests/v4/test_installer.py"))
    archive = tmp_path / name
    archive.write_bytes(compressed)
    checked = host["invoke"](
        'bash -p "$@"', host["INSTALL"], "--archive-identity-only",
        "v" + manifest["version"], digest(compressed), archive,
    )
    assert checked.returncode == 0 and not checked.stderr
    assert checked.stdout == "ARCHIVE_MATCH installed=false release_eligible=false\n"
    host["assert_preflight"](
        tmp_path,
        host["INSTALL"],
        "ok",
        None,
        "--online-preflight-only",
        "v" + manifest["version"],
        args[1],
        trusted_key,
        digest(PUBLIC),
        staged,
    )


def test_detached_verification_uses_independent_trust(tmp_path):
    build = assembler()
    verify = build.__globals__["verify_detached"]
    verify(b"r", SIGNATURE, PUBLIC, digest(PUBLIC))
    raw, pin, _, sig, key, fingerprint = inputs(tmp_path, FIXTURE["sample"](tmp_path))
    # The published signature is valid for b"r", never for this manifest.
    with pytest.raises(ValueError, match="signature"):
        build(raw, pin, tmp_path, sig, key, fingerprint)
    for signature, public, trusted in (
        (sig, key, "0" * 64),
        (sig[:-1], key, fingerprint),
        (sig, key[:-1], digest(key[:-1])),
    ):
        with pytest.raises(ValueError, match="public verification material"):
            build(raw, pin, tmp_path, signature, public, trusted)


@pytest.mark.parametrize("case", ["pin", "noncanonical", "missing", "extra", "omitted"])
def test_full_verification_before_selection(tmp_path, monkeypatch, case):
    build = assembler()
    raw, pin, *_ = inputs(tmp_path, FIXTURE["sample"](tmp_path))
    if case == "pin":
        pin = "0" * 64
    elif case == "noncanonical":
        raw += b"\n"
        pin = digest(raw)
    elif case == "missing":
        (tmp_path / "manager.spdx.json").unlink()
    elif case == "extra":
        (tmp_path / "unexpected").write_bytes(b"extra")
    else:
        (tmp_path / "platform-payload.tar").write_bytes(b"altered, not shipped")
    stub_signature(build, monkeypatch, raw)
    with pytest.raises(ValueError):
        build(raw, pin, tmp_path, SIGNATURE, PUBLIC, digest(PUBLIC))


@pytest.mark.parametrize("name", ["installer", "runner.spdx.json", "release-notes.md"])
def test_selected_bytes_rechecked_after_verification(tmp_path, monkeypatch, name):
    build = assembler()
    args = inputs(tmp_path, FIXTURE["sample"](tmp_path))
    stub_signature(build, monkeypatch, args[0])
    verify = build.__globals__["verify_integrity"]

    def change_after_check(raw, pin, directory):
        result = verify(raw, pin, directory)
        path = directory / name
        path.write_bytes(b"x" * path.stat().st_size)
        return result

    monkeypatch.setitem(build.__globals__, "verify_integrity", change_after_check)
    with pytest.raises(ValueError, match="digest"):
        build(*args)


@pytest.mark.parametrize("size", [MIB, MIB + 1])
def test_selected_file_limit_on_verified_material(tmp_path, monkeypatch, size):
    build = assembler()
    manifest = FIXTURE["sample"](tmp_path)
    files = manifest["files"]
    notes = tmp_path / "release-notes.md"
    notes.write_bytes(b"a" * size)
    proof = tmp_path / "payload.intoto.json"
    old = files[notes.name]
    files[notes.name] = digest(notes.read_bytes())
    proof.write_bytes(
        proof.read_bytes().replace(old.encode(), files[notes.name].encode())
    )
    files[proof.name] = digest(proof.read_bytes())
    args = inputs(tmp_path, manifest)
    stub_signature(build, monkeypatch, args[0])
    if size == MIB:
        build(*args)
    else:
        with pytest.raises(ValueError, match="limit"):
            build(*args)


def test_aggregate_includes_inventory(tmp_path, monkeypatch):
    build = assembler()
    args = inputs(tmp_path, FIXTURE["sample"](tmp_path))
    stub_signature(build, monkeypatch, args[0])
    size = sum(map(len, expected_files(tmp_path, args[0]).values()))
    assert build.__globals__["TOTAL_LIMIT"] == 16 * MIB
    monkeypatch.setitem(build.__globals__, "TOTAL_LIMIT", size)
    build(*args)
    monkeypatch.setitem(build.__globals__, "TOTAL_LIMIT", size - 1)
    with pytest.raises(ValueError, match="limit"):
        build(*args)


def test_manifest_size_limit(tmp_path):
    build = assembler()
    raw = b" " * (MIB + 1)
    with pytest.raises(ValueError, match="limit"):
        build(raw, digest(raw), tmp_path, SIGNATURE, PUBLIC, digest(PUBLIC))


def received_case(tmp_path, monkeypatch, fault=None):
    build = assembler()
    raw, metadata = FIXTURE["metadata_sample"](tmp_path, fault)
    manifest = build.__globals__["_verifier"]["load_json_strict"](raw)
    args = inputs(tmp_path, manifest)
    assert args[0] == raw
    calls = stub_signature(build, monkeypatch, args[0])
    name, archive = build(*args)
    assert calls == [args[0]]
    calls.clear()
    params = dict(
        tag="v" + manifest["version"], name=name, archive=archive, archive_pin=digest(archive),
        manifest=args[0], manifest_pin=args[1], payload=tmp_path, metadata=metadata,
        signature=SIGNATURE, trusted_public_key=PUBLIC, trusted_key_sha256=digest(PUBLIC),
    )
    return build, params, calls


def test_received_online_same_tag_requires_same_verified_bytes(tmp_path, monkeypatch):
    build, params, calls = received_case(tmp_path, monkeypatch)
    verify = build.__globals__["verify_received_online"]
    configs = {role: {} for role in FIXTURE["IMAGES"]}
    for (role, target), (_, config) in params["metadata"].items():
        configs[role][target] = "sha256:" + digest(config)
    assert len(params["metadata"]) == 22
    assert verify(**params) == {
        "image_binding": {
            "manifest_sha256": params["manifest_pin"], "integrity_checked": True,
            "config_digests": configs, "runtime_verified": False,
            "signature_verified": False, "release_eligible": False,
        },
        "tag": params["tag"],
        "manifest_sha256": params["manifest_pin"],
        "archive_sha256": params["archive_pin"],
        "release_eligible": False,
        "install_authorized": False,
    }
    assert calls == [params["manifest"]]

    # A second independently coherent candidate with the same version.
    other = build.__globals__["_verifier"]["load_json_strict"](params["manifest"])
    other["created_at"] = "2026-12-23T00:00:01Z"
    other_args = inputs(tmp_path, other)
    another = assembler()
    stub_signature(another, monkeypatch, other_args[0])
    name, replacement = another(*other_args)
    assert name == params["name"] and replacement != params["archive"]
    with pytest.raises(ValueError, match="archive mismatch"):
        verify(**dict(params, archive=replacement, archive_pin=digest(replacement)))
    assert calls == [params["manifest"]] * 2


@pytest.mark.parametrize("case", [
    "appended", "truncated", "recompressed", "second_member", "not_tar",
    "pin", "name", "tag", "tag_type", "name_type", "mutable", "small", "large", "manifest_pin",
    "signature", "staging",
])
def test_received_online_rejects_mixed_evidence(tmp_path, monkeypatch, case):
    build, params, calls = received_case(tmp_path, monkeypatch)
    verify = build.__globals__["verify_received_online"]

    def unexpected_platform_check(*args, **kwargs):
        pytest.fail("platform check before transport pairing")

    monkeypatch.setitem(build.__globals__["_verifier"], "check_image_binding", unexpected_platform_check)
    data = params["archive"]
    if case == "appended":
        data += b"\0"
    elif case == "truncated":
        data = data[:-1]
    elif case == "recompressed":
        data = gzip.compress(gzip.decompress(data), compresslevel=1, mtime=0)
        assert data != params["archive"]
    elif case == "second_member":
        data += gzip.compress(b"")
    elif case == "not_tar":
        data = gzip.compress(b"opaque")
    elif case == "mutable":
        data = bytearray(data)
    elif case == "small":
        data = b"x" * 19
    elif case == "large":
        data = b"x" * (17 * MIB + 1)
    elif case == "name":
        params["name"] = "./" + params["name"]
    elif case == "tag":
        params["tag"] = "v4.0.0-rc.2"
    elif case == "tag_type":
        params["tag"] = None
    elif case == "name_type":
        params["name"] = Path(params["name"])
    elif case == "manifest_pin":
        params["manifest_pin"] = "1" * 64
    elif case == "signature":
        # Published vector is valid for b"r", not for this synthetic manifest.
        monkeypatch.setitem(build.__globals__, "verify_detached", assembler().__globals__["verify_detached"])
    elif case == "staging":
        (tmp_path / "release-notes.md").write_bytes(b"changed")
    params.update(archive=data, archive_pin=digest(data) if case != "pin" else "1" * 64)

    with pytest.raises(ValueError):
        verify(**params)
    if case in {"pin", "small", "large", "mutable"}:
        assert not calls
    if case in {"manifest_pin", "staging"}:
        assert calls == [params["manifest"]]


@pytest.mark.parametrize("field", ["tag", "name", "archive_pin"])
def test_received_online_requires_literal_strings(tmp_path, monkeypatch, field):
    class Alternate(str):
        pass

    build, params, calls = received_case(tmp_path, monkeypatch)
    params[field] = Alternate(params[field])
    with pytest.raises(ValueError, match="archive identity"):
        build.__globals__["verify_received_online"](**params)
    assert not calls


def test_received_online_forwards_independent_fingerprint(tmp_path, monkeypatch):
    _, params, _ = received_case(tmp_path, monkeypatch)
    params["trusted_key_sha256"] = "1" * 64
    with pytest.raises(ValueError, match="public verification material"):
        assembler().__globals__["verify_received_online"](**params)


def test_received_online_requires_platform_evidence(tmp_path, monkeypatch):
    build, params, _ = received_case(tmp_path, monkeypatch)
    del params["metadata"]
    with pytest.raises(ValueError, match="platform metadata"):
        build.__globals__["verify_received_online"](**params)


@pytest.mark.parametrize("fault", [
    "root", "arch", "role", "revision", "context", "child-size", "layers",
])
def test_received_online_rejects_coherent_platform_drift(tmp_path, monkeypatch, fault):
    # The archive, staging tree and manifest pins all agree. The detached
    # child/config pair is inconsistent with the declared release profile.
    build, params, _ = received_case(tmp_path, monkeypatch, fault)
    with pytest.raises(ValueError, match="platform metadata"):
        build.__globals__["verify_received_online"](**params)


@pytest.mark.parametrize("fault", ["omitted", "other_target", "other_role", "extra"])
def test_received_online_requires_exact_metadata_set(tmp_path, monkeypatch, fault):
    build, params, _ = received_case(tmp_path, monkeypatch)
    pairs = params["metadata"]
    target = ("manager", "linux/amd64")
    if fault == "omitted":
        del pairs[target]
    elif fault == "extra":
        pairs["extra", "linux/amd64"] = pairs[target]
    elif fault == "other_target":
        pairs[target] = pairs["manager", "linux/arm64"]
    else:
        pairs[target] = pairs["runner", "linux/amd64"]
    with pytest.raises(ValueError, match="platform metadata"):
        build.__globals__["verify_received_online"](**params)
