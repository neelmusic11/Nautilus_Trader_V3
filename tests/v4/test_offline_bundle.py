"""PF10.2 offline transport: opaque synthetic bytes, no OCI operations."""

from hashlib import sha256
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/v4/verify-offline-bundle.py"
FIXTURE = runpy.run_path(str(ROOT / "tests/v4/test_release_manifest.py"))
canonical = FIXTURE["canonical_json_bytes"]


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def bundle(tmp_path):
    payload = tmp_path / "material"
    payload.mkdir()
    candidate = FIXTURE["sample"](payload)
    manifest = canonical(candidate)
    folder = tmp_path / "parts"
    folder.mkdir()
    index = {
        "schema": "nt-v4-synthetic-offline/1",
        "version": candidate["version"],
        "platform": "linux/amd64",
        "manifest_sha256": digest(manifest),
        "components": {},
    }
    for role, image in candidate["images"].items():
        chunks = [f"{role}:first".encode(), f"{role}:second".encode()]
        parts = []
        for number, chunk in enumerate(chunks, 1):
            name = f"nt-v4-{candidate['version']}-offline-linux-amd64-{role}-part{number:02}.tar.zst"
            (folder / name).write_bytes(chunk)
            parts.append({"name": name, "size": len(chunk), "sha256": digest(chunk)})
        index["components"][role] = {
            "repository": image["repository"],
            "index_digest": image["digest"],
            "platform_digest": image["platforms"]["linux/amd64"],
            "sha256": digest(b"".join(chunks)),
            "parts": parts,
        }

    def verify(**overrides):
        assert SCRIPT.is_file(), "missing offline transport verifier"
        raw = canonical(index)
        return runpy.run_path(str(SCRIPT))["verify_parts"](**{
            "manifest": manifest, "manifest_pin": digest(manifest), "payload": payload,
            "index": raw, "index_pin": digest(raw), "directory": folder, **overrides,
        })

    return verify, index, folder, candidate


@pytest.mark.parametrize("count,size,ok", [
    (1, 1, True), (99, 1_899_999_999, True), (100, 1, False),
    (1, 1_900_000_000, False), (1, 1_900_000_001, False),
    (1, True, False), (1, 0, False), (0, 1, False),
])
def test_offline_inventory_metadata_boundaries(bundle, count, size, ok):
    # Isolate declared limits from the subsequent stat and content checks.
    _, index, _, candidate = bundle
    inventory = runpy.run_path(str(SCRIPT))["_inventory"]
    component = index["components"]["runner"]
    template = component["parts"][0]
    component["parts"] = [
        {
            **template,
            "name": template["name"].replace("part01", f"part{number:02}"),
            "size": size,
        }
        for number in range(1, count + 1)
    ]
    if ok:
        assert len(inventory(index, candidate, index["manifest_sha256"])) == 20 + count
    else:
        with pytest.raises(ValueError):
            inventory(index, candidate, index["manifest_sha256"])


def test_offline_inventory_alias_and_directory_error(bundle, monkeypatch):
    verify, _, folder, _ = bundle
    alias = folder.parent / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    with pytest.raises(ValueError, match="offline bundle"):
        verify(directory=alias)

    resolve = Path.resolve

    def loop(path, *args, **kwargs):
        if path == folder:
            raise RuntimeError("simulated directory loop")
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", loop)
    with pytest.raises(ValueError, match="offline bundle"):
        verify()


def test_offline_inventory_metadata_rejects_different_case(bundle):
    _, index, _, candidate = bundle
    inventory = runpy.run_path(str(SCRIPT))["_inventory"]
    part = index["components"]["runner"]["parts"][0]
    part["name"] = part["name"].upper()
    with pytest.raises(ValueError):
        inventory(index, candidate, index["manifest_sha256"])


def test_offline_inventory_is_not_installation_authority(bundle):
    verify, index, _, _ = bundle
    assert verify() == {
        "manifest_sha256": index["manifest_sha256"],
        "index_sha256": digest(canonical(index)),
        "parts_checked": 22,
        "release_eligible": False,
        "install_authorized": False,
    }


@pytest.mark.parametrize("case", [
    "release", "architecture", "manifest", "schema", "unknown", "missing", "extra",
    "name", "image", "repository", "platform", "component", "reverse", "duplicate",
    "empty", "traversal", "gap", "extension", "size", "zero", "negative", "bool",
    "oversize", "digest", "noncanonical", "index_pin", "manifest_pin", "payload",
    "agreed_wrong_manifest_pin",
    "extra_file", "missing_file", "tamper", "symlink", "hardlink", "directory",
])
def test_offline_inventory_rejects_drift(bundle, case):
    verify, index, folder, _ = bundle
    components = index["components"]
    runner = components["runner"]
    parts = runner["parts"]
    part = parts[0]
    path = folder / part["name"]
    args = {}
    if case == "release":
        index["version"] = "4.99.0-rc.1"
    elif case == "architecture":
        index["platform"] = "linux/arm64"
    elif case == "manifest":
        index["manifest_sha256"] = "a" * 64
    elif case == "schema":
        index["schema"] += "0"
    elif case == "unknown":
        index["release_eligible"] = True
    elif case == "missing":
        del components["manager"]
    elif case == "extra":
        components["unexpected"] = runner
    elif case == "name":
        part["name"] = part["name"].upper()
        path.rename(folder / part["name"])
    elif case in ("image", "repository", "platform"):
        key = {"image": "index_digest", "platform": "platform_digest"}.get(case, case)
        runner[key] = components["manager"][key]
    elif case == "component":
        runner["sha256"] = digest(b"runner:secondrunner:first")
    elif case == "reverse":
        parts.reverse()
    elif case == "duplicate":
        parts.append(part)
    elif case == "empty":
        parts.clear()
    elif case == "traversal":
        part["name"] = "../parts/" + part["name"]
    elif case == "gap":
        part["name"] = part["name"].replace("part01", "part03")
    elif case == "extension":
        part["other"] = True
    elif case in ("size", "zero", "negative", "bool", "oversize"):
        part["size"] = {
            "size": 1, "zero": 0, "negative": -1, "bool": True, "oversize": 1_900_000_000,
        }[case]
    elif case == "digest":
        part["sha256"] = "f" * 64
    elif case == "noncanonical":
        raw = canonical(index) + b"\n"
        args = {"index": raw, "index_pin": digest(raw)}
    elif case in ("index_pin", "manifest_pin"):
        args[case] = "a" * 64
    elif case == "agreed_wrong_manifest_pin":
        # Even a freshly pinned index cannot vouch for different manifest bytes.
        assert index["manifest_sha256"] != "a" * 64
        index["manifest_sha256"] = args["manifest_pin"] = "a" * 64
    elif case == "payload":
        (folder.parent / "material/installer").write_bytes(b"changed")
    elif case == "extra_file":
        (folder / ".hidden").touch()
    elif case == "tamper":
        path.write_bytes(b"runner:FiRST")
    else:
        saved = path.rename(folder.parent / "saved")
        if case == "symlink":
            path.symlink_to(saved)
        elif case == "hardlink":
            path.hardlink_to(saved)
        elif case == "directory":
            path.mkdir()
        else:
            assert case == "missing_file"
    with pytest.raises(ValueError):
        verify(**args)
