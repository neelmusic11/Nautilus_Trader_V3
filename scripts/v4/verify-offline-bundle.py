"""Check pinned synthetic PF10.2 transport inventory, never install or unpack.

Use an independently trusted verifier checkout and stationary inputs.
Component hashes cover ordered opaque bytes, not validated OCI content.
"""

from hashlib import sha256
import os
from pathlib import Path
import runpy
import stat


_verifier = runpy.run_path(str(Path(__file__).with_name("verify-release-manifest.py")))
canonical = _verifier["canonical_json_bytes"]
load_json = _verifier["load_json_strict"]
require_sha256 = _verifier["require_sha256"]
PART_LIMIT = 1_900_000_000


def _require(condition):
    if not condition:
        raise ValueError("invalid offline transport inventory")


def _read_part(path, size, component):
    # Reject links and special files before opening, then check the opened file.
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size == size)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        _require(os.path.samestat(before, opened) and opened.st_nlink == 1)
        part = sha256()
        remaining = size
        while remaining:
            chunk = stream.read(min(remaining, 1 << 20))
            _require(chunk)
            part.update(chunk)
            component.update(chunk)
            remaining -= len(chunk)
        _require(not stream.read(1))
    return part.hexdigest()


def _inventory(document, candidate, pin):
    _require(type(document) is dict and document.keys() == {
        "schema", "version", "platform", "manifest_sha256", "components",
    })
    version = candidate["version"]
    _require(
        document["schema"] == "nt-v4-synthetic-offline/1"
        and document["manifest_sha256"] == pin
        and document["version"] == version
        and document["platform"] == "linux/amd64"
    )
    components = document["components"]
    _require(type(components) is dict and components.keys() == candidate["images"].keys())
    names = set()
    for role, image in candidate["images"].items():
        item = components[role]
        _require(type(item) is dict and item.keys() == {
            "repository", "index_digest", "platform_digest", "sha256", "parts",
        })
        _require(
            item["repository"] == image["repository"]
            and item["index_digest"] == image["digest"]
            and item["platform_digest"] == image["platforms"]["linux/amd64"]
        )
        require_sha256(item["sha256"])
        parts = item["parts"]
        _require(type(parts) is list and 1 <= len(parts) <= 99)
        for number, part in enumerate(parts, 1):
            name = f"nt-v4-{version}-offline-linux-amd64-{role}-part{number:02}.tar.zst"
            _require(type(part) is dict and part.keys() == {"name", "size", "sha256"})
            _require(part["name"] == name and name not in names)
            _require(type(part["size"]) is int and 0 < part["size"] < PART_LIMIT)
            require_sha256(part["sha256"])
            names.add(name)
    return names


def verify_parts(*, manifest: bytes, manifest_pin: str, payload: Path,
                 index: bytes, index_pin: str, directory: Path,
                 metadata: dict[tuple[str, str], tuple[bytes, bytes]] | None = None) -> dict:
    """Check transport first, then detached metadata for the same synthetic RC.

    The parts remain opaque. The metadata comparison covers the full manifest,
    not just the amd64 target, and does not attest the contents of the parts.
    """
    _require(type(index) is bytes and 0 < len(index) <= 1 << 20)
    _require(type(manifest) is bytes and 0 < len(manifest) <= 1 << 20)
    _require(sha256(index).hexdigest() == require_sha256(index_pin))
    try:
        document = load_json(index)
        _require(canonical(document) == index)
        _verifier["verify_integrity"](manifest, manifest_pin, payload)
        names = _inventory(document, load_json(manifest), manifest_pin)
        try:
            resolved = directory.resolve(strict=True)
        except RuntimeError:  # Python 3.12 symlink loop
            raise ValueError("invalid offline directory") from None
        _require(resolved == directory and directory.is_dir())
        for path in directory.iterdir():
            _require(path.name in names)
            names.remove(path.name)
        _require(not names)
        count = 0
        for item in document["components"].values():
            component = sha256()
            for part in item["parts"]:
                actual = _read_part(directory / part["name"], part["size"], component)
                _require(actual == part["sha256"])
                count += 1
            _require(component.hexdigest() == item["sha256"])
    except (KeyError, OSError, RecursionError, TypeError, ValueError):
        raise ValueError("invalid offline bundle evidence") from None
    binding = _verifier["check_image_binding"](
        manifest, payload, expected_sha256=manifest_pin, metadata=metadata,
    )
    return {
        "image_binding": binding,
        "manifest_sha256": manifest_pin,
        "index_sha256": index_pin,
        "parts_checked": count,
        "release_eligible": False,
        "install_authorized": False,
    }
