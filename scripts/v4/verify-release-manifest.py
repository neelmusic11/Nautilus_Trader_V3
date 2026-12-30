"""Inspect an isolated PF10.1 synthetic-core payload, never authorize release.

The expected digest must come from outside the payload. This checks file
integrity, wheel and source context structure and subject bindings, not
authenticity, registry state or runtime qualification. No network or
payload execution.
"""

from __future__ import annotations

import argparse
import base64
import csv
from email.parser import BytesHeaderParser
import hashlib
import io
from pathlib import Path
import re
import runpy
import stat
import struct
import sys
import tomllib
import zipfile
import zlib

from jsonschema import Draft202012Validator
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ntv4.validation.canonical import (  # noqa: E402
    MAX_JSON_COUNT,
    canonical_json_bytes,
    load_json_strict,
    require_canonical_utc_timestamp,
    require_sha256,
)

SCHEMA = ROOT / "schemas/v4/release-manifest.schema.json"
COMPOSE = ROOT / "deploy/v4/compose.release.yml"
REQUIRED_FILES = {
    "platform.tar",
    "PATCH_REGISTER.md",
    "Cargo.lock",
    "requirements-ntcore-build.lock",
    "requirements-runtime.lock",
    "release-build-materials.env",
    "toolchain.json",
    "installer",
    "config.schema.json",
    "synthetic-config.json",
    "migration-compatibility.json",
    "release-notes.md",
    "platform-payload.tar",
    "payload.intoto.json",
    "compose.release.yml",
    "compose.pinned.yml",
}
WHEEL_TAGS = ("manylinux_2_36_x86_64", "manylinux_2_36_aarch64", "win_amd64")
# PF2.1 entry points, parent packages and selected defining modules.
# This is a minimum inventory, not proof of transitive imports or loadability.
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
# All modified Python modules in the pinned v1.224.0 patch register.
FORK_SOURCE = ROOT / "nautilus_core/nautilus_trader"
FORK_PYTHON = (
    "adapters/binance/common/schemas/account.py",
    "adapters/binance/common/symbol.py",
    "adapters/binance/config.py",
    "adapters/binance/execution.py",
    "adapters/binance/futures/enums.py",
    "adapters/binance/futures/execution.py",
    "adapters/binance/futures/schemas/account.py",
    "adapters/binance/futures/schemas/user.py",
    "adapters/binance/spot/execution.py",
    "execution/reports.py",
    "live/execution_client.py",
    "live/execution_engine.py",
    "live/reconciliation.py",
    "risk/config.py",
    "trading/trader.py",
)
WHEEL_LIMIT = 256 << 20
MEMBER_LIMIT = 512 << 20
TOTAL_LIMIT = 1536 << 20
DOCUMENT_LIMIT = 8 << 20


def _wheel_path(entry: zipfile.ZipInfo, info: str) -> tuple[str, bool]:
    name = entry.orig_filename
    parts = name.split("/")
    mode = entry.external_attr >> 16
    native = bool(re.search(r"\.(?:so(?:\.\d+)*|pyd|dll)$", name, re.I))
    if (
        len(name) > 512
        or not 2 <= len(parts) <= 32
        or parts[0] not in {"nautilus_trader", "nautilus_trader.libs", info}
        or any(
            not re.fullmatch(r"[A-Za-z0-9_+.-]{1,255}", part)
            or part.endswith(".")
            or re.fullmatch(
                r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0]
            )
            for part in parts
        )
        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
        or mode & 0o7002  # special bits or world-writable
        or (mode & 0o111 and (not native or mode & 0o020))
        or entry.external_attr & 0x410  # DOS directory or reparse point
        or entry.flag_bits & ~0x800
        or entry.extra
        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    ):
        raise ValueError("unsafe wheel member")
    return name, native


def _scan_member(raw: bytes, start: int, entry: zipfile.ZipInfo, keep: int):
    # Check the complete DEFLATE stream, not just a declared-size prefix.
    decoder = (
        zlib.decompressobj(-15) if entry.compress_type == zipfile.ZIP_DEFLATED else None
    )
    end = start + entry.compress_size
    digest, prefix = hashlib.sha256(), bytearray()
    size = crc = 0
    while start < end:
        block = raw[start : min(end, start + 65536)]
        start += len(block)
        while block:
            chunk = decoder.decompress(block, 1 << 20) if decoder else block
            block = decoder.unconsumed_tail if decoder else b""
            size += len(chunk)
            if size > entry.file_size or (decoder and decoder.unused_data):
                raise ValueError("wheel size limit")
            digest.update(chunk)
            crc = zlib.crc32(chunk, crc)
            prefix.extend(chunk[: keep - len(prefix)])
    if size != entry.file_size or crc != entry.CRC or (decoder and not decoder.eof):
        raise ValueError("invalid wheel stream")
    sha = base64.urlsafe_b64encode(digest.digest()).rstrip(b"=").decode()
    return bytes(prefix), ("sha256=" + sha, str(size))


def _headers(body: bytes, required: set[str]) -> dict[str, str]:
    # Do not decode encoded words or merge duplicate identity fields.
    fields = {}
    key = None
    header = body.decode("utf-8").replace("\r\n", "\n").partition("\n\n")[0]
    if "\r" in header or "\0" in header:
        raise ValueError("invalid wheel header")
    for line in io.StringIO(header):
        line = line.removesuffix("\n")
        if line.startswith((" ", "\t")) and key and key not in required:
            continue
        name, sep, value = line.partition(":")
        key = name.lower()
        if not re.fullmatch(r"[A-Za-z0-9-]+", name) or not sep or key in fields:
            raise ValueError("invalid wheel header")
        if key in required:
            fields[key] = value.strip(" \t")
    if fields.keys() != required:
        raise ValueError("missing wheel header")
    return fields


def _native_target(body: bytes, arch: str) -> bool:
    # Header identity only, not loadability or ABI qualification.
    if arch == "win_amd64":
        pe = int.from_bytes(body[60:64], "little")
        return (
            body.startswith(b"MZ")
            and 64 <= pe <= len(body) - 24 - 240
            and body[pe : pe + 6] == b"PE\0\0\x64\x86"
            and body[pe + 20 : pe + 22] == b"\xf0\0"
            and body[pe + 23] & 0x21 == 0x20  # DLL, not IMAGE_FILE_32BIT_MACHINE
            and body[pe + 24 : pe + 26] == b"\x0b\x02"  # PE32+
        )
    machine = {"x86_64": 62, "aarch64": 183}[arch]
    return (
        len(body) >= 64
        and body.startswith(b"\x7fELF\x02\x01\x01")
        and body[7] in (0, 3)  # System V or Linux
        and struct.unpack_from("<HHI", body, 16) == (3, machine, 1)
        and body[52:54] == b"\x40\0"
    )


def _wheel_inventory(raw: bytes, info: str, arch: str, suffix: str):
    # Bound the central directory before ZipFile materializes its entries.
    if len(raw) < 22 or raw[-22:-18] != b"PK\x05\x06" or raw[-2:] != b"\0\0":
        raise ValueError("invalid wheel ZIP")
    disk, start_disk, local, count, directory, end = struct.unpack_from(
        "<4HII", raw, len(raw) - 18
    )
    if (
        disk
        or start_disk
        or local != count
        or not 1 <= count <= 20000
        or raw[-42:-38] == b"PK\x06\x07"  # No ZIP64 overrides of these bounds.
        or directory > DOCUMENT_LIMIT
        or end + directory + 22 != len(raw)
    ):
        raise ValueError("wheel size limit")
    # ZipFile can accept missing comment bytes or split-disk declarations.
    cursor = end
    for _ in range(count):
        if cursor + 46 > end + directory or raw[cursor : cursor + 4] != b"PK\x01\x02":
            raise ValueError("invalid wheel directory")
        names, extras, comments, volume = struct.unpack_from("<4H", raw, cursor + 28)
        if volume or comments or extras:
            raise ValueError("unsupported wheel directory member")
        cursor += 46 + names
    if cursor != end + directory:
        raise ValueError("invalid wheel directory length")
    meta, wheel, record = (f"{info}/{name}" for name in ("METADATA", "WHEEL", "RECORD"))
    documents = {}
    expected = {record: ("", "")}
    paths = set()
    offset = total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = sorted(archive.infolist(), key=lambda e: e.header_offset)
            if len(entries) != count:
                raise ValueError("invalid wheel entry count")
            for entry in entries:
                name, native = _wheel_path(entry, info)
                folded = name.lower()
                if folded in paths:
                    raise ValueError("duplicate wheel path")
                paths.add(folded)
                header = entry.FileHeader()
                start = offset + len(header)
                if entry.header_offset != offset or not raw.startswith(header, offset):
                    raise ValueError("inconsistent wheel header")
                offset = start + entry.compress_size
                total += entry.file_size
                document = name in (meta, wheel, record)
                limit = DOCUMENT_LIMIT if document else MEMBER_LIMIT
                if offset > end or entry.file_size > limit or total > TOTAL_LIMIT:
                    raise ValueError("wheel size limit")
                keep = entry.file_size if document else 65536 if native else 0
                body, row = _scan_member(raw, start, entry, keep)
                if name != record:
                    expected[name] = row
                if document:
                    documents[name] = body
                if native and (
                    not _native_target(body, arch)
                    or (folded.endswith((".pyd", ".dll")) != (arch == "win_amd64"))
                    or (
                        re.search(r"\.(cpython-|cp\d)", folded)
                        and not name.endswith("." + suffix)
                    )
                ):
                    raise ValueError("wheel native target mismatch")
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        struct.error,
        zlib.error,
        EOFError,
    ) as exc:
        raise ValueError("invalid wheel ZIP") from exc
    if offset != end or len(documents) != 3:
        raise ValueError("invalid wheel inventory")
    if any(
        parent.as_posix() in paths for path in paths for parent in Path(path).parents
    ):
        raise ValueError("conflicting wheel paths")
    return documents[meta], documents[wheel], documents[record], expected


def _verify_wheel(raw: bytes, version: str, platform: str) -> dict[str, str]:
    arch = platform.removeprefix("manylinux_2_36_")
    suffix = (
        "cp312-win_amd64.pyd"
        if arch == "win_amd64"
        else f"cpython-312-{arch}-linux-gnu.so"
    )
    module = "nautilus_trader/core/nautilus_pyo3." + suffix
    info = f"nautilus_trader-{version}.dist-info"
    metadata, tags, rows, expected = _wheel_inventory(raw, info, arch, suffix)
    if module not in expected:
        raise ValueError("missing wheel native module")
    required = (*HOST_PYTHON, *(f"{name}.{suffix}" for name in HOST_EXTENSIONS))
    for path in required:
        row = expected.get("nautilus_trader/" + path)
        if row is None or row[1] == "0":
            raise ValueError(f"missing or empty wheel host module: {path}")
    fork_rows = {}
    for path in FORK_PYTHON:
        row = expected.get("nautilus_trader/" + path)
        if row is None or row[1] == "0":
            raise ValueError(f"missing or empty wheel fork module: {path}")
        fork_rows[path] = row[0]
    identity = _headers(
        metadata, {"metadata-version", "name", "version", "requires-python"}
    )
    with (ROOT / "nautilus_core/pyproject.toml").open("rb") as source:
        supported = tomllib.load(source)["project"]["requires-python"]
    try:
        if SpecifierSet(identity["requires-python"]) != SpecifierSet(supported):
            raise ValueError("wheel Python constraint mismatch")
    except InvalidSpecifier as exc:
        raise ValueError("invalid wheel Python constraint") from exc
    if (
        not re.fullmatch(r"2\.[0-5]", identity["metadata-version"])
        or re.sub("[-_.]+", "_", identity["name"].lower()) != "nautilus_trader"
        or identity["version"] != version
        or _headers(tags, {"wheel-version", "root-is-purelib", "tag"})
        != {
            "wheel-version": "1.0",
            "root-is-purelib": "false",
            "tag": "cp312-cp312-" + platform,
        }
    ):
        raise ValueError("wheel metadata mismatch")
    try:
        for row in csv.reader(io.StringIO(rows.decode("utf-8")), strict=True):
            if len(row) != 3 or expected.pop(row[0], None) != tuple(row[1:]):
                raise ValueError("wheel RECORD mismatch")
    except csv.Error as exc:
        raise ValueError("invalid wheel RECORD") from exc
    if expected:
        raise ValueError("incomplete wheel RECORD")
    return fork_rows


def _file_hash(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError("not a regular nonempty artifact")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _evidence(path: Path, expected: str) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid evidence path")
    limit = 64 * 1024 * 1024
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("invalid evidence bytes")
    value = load_json_strict(raw)
    if type(value) is not dict:
        raise ValueError("invalid evidence document")
    return value


def _verify_image(
    name: str, image: dict, builder: str, payload: Path, files: dict
) -> None:
    repository = "ghcr.io/neelmusic11/nt-v4-" + name
    if image["repository"] != repository:
        raise ValueError("unexpected image repository")
    digest = image["digest"]
    if len({digest, *image["platforms"].values()}) != 3:
        raise ValueError("ambiguous architecture manifest")
    index = _evidence(payload / (name + ".index.json"), files[name + ".index.json"])
    if (
        index.get("schemaVersion") != 2
        or index.get("mediaType") != "application/vnd.oci.image.index.v1+json"
        or not isinstance(index.get("manifests"), list)
        or len(index["manifests"]) != 2
    ):
        raise ValueError("invalid OCI index")
    observed = {}
    for item in index["manifests"]:
        platform = item["platform"]
        if (
            item["mediaType"] != "application/vnd.oci.image.manifest.v1+json"
            or type(item["size"]) is not int
            or item["size"] < 1
        ):
            raise ValueError("invalid OCI descriptor")
        observed[platform["os"] + "/" + platform["architecture"]] = item["digest"]
    if observed != image["platforms"]:
        raise ValueError("architecture digest mismatch")
    sbom = _evidence(payload / (name + ".spdx.json"), files[name + ".spdx.json"])
    if (
        sbom.get("spdxVersion") != "SPDX-2.3"
        or sbom.get("name") != repository + "@" + digest
    ):
        raise ValueError("SBOM subject mismatch")
    provenance = _evidence(
        payload / (name + ".intoto.json"), files[name + ".intoto.json"]
    )
    expected = [
        {"name": repository, "digest": {"sha256": digest.removeprefix("sha256:")}}
    ]
    if (
        provenance.get("_type") != "https://in-toto.io/Statement/v1"
        or provenance.get("predicateType") != "https://slsa.dev/provenance/v1"
        or provenance.get("subject") != expected
        or provenance["predicate"]["buildDefinition"]["resolvedDependencies"]
        != [
            {
                "name": "base-image",
                "digest": {"sha256": image["base_digest"].removeprefix("sha256:")},
            }
        ]
        or provenance["predicate"]["runDetails"]["builder"]["id"] != builder
    ):
        raise ValueError("provenance subject mismatch")


def _verify_source_context(path: Path, expected: str, source: dict) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid source context path")
    limit = 64 * 1024 * 1024
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("invalid source context bytes")
    policy = {
        "remote": source["remote"] + ".git",
        "commit": source["commit"],
        "tree": source["tree"],
        "files": source["context_files"],
    }
    assembler = runpy.run_path(str(ROOT / "scripts/v4/assemble-release-context.py"))
    try:
        assembler["verify_context"](raw, policy)
    except ValueError as exc:
        raise ValueError("inconsistent source context") from exc


def _verify_materials(data: dict) -> None:
    # This verifier and its checkout are trusted independently of the payload.
    # The source-lock gate still has to check the underlying repositories.
    parser = runpy.run_path(str(ROOT / "scripts/verify-v4-source-lock.py"))
    try:
        lock, digest = parser["load_checked_yaml"](ROOT / "config/v4/fleet.lock.yaml")
    except parser["CheckFailure"] as exc:
        raise ValueError("unavailable material identity") from exc

    register = lock["nautilus_core"]["patch_register"]
    materials = lock["materials"]
    locks = {entry["path"]: entry["sha256"] for entry in materials["lockfiles"]}
    expected = {
        "PATCH_REGISTER.md": register["sha256"],
        "Cargo.lock": locks["nautilus_core/Cargo.lock"],
        "requirements-ntcore-build.lock": locks[
            "runner/requirements-ntcore-build.lock"
        ],
        "requirements-runtime.lock": locks["runner/requirements-runtime.lock"],
        "release-build-materials.env": _file_hash(
            ROOT / "runner/release-build-materials.env"
        ),
    }
    config = {
        "scope": "synthetic-core",
        "desired_state": "DISABLED",
        "venue_access": False,
        "strategies": [],
    }
    documents = {
        "config.schema.json": {"const": config},
        "synthetic-config.json": config,
        "migration-compatibility.json": {
            "schema_head": data["schema_head"],
            "sources": materials["migrations"]["files"],
            "allowed_adoption_states": [],
            "upgrade_from": [],
            "rollback_to": [],
            "allow_downgrade": False,
        },
    }
    for name, document in documents.items():
        expected[name] = hashlib.sha256(canonical_json_bytes(document)).hexdigest()
    if (
        data["source"]["fleet_lock_sha256"] != digest
        or data["core"]["patch_delta_sha256"] != register["delta_sha256"]
        or data["schema_head"]
        != materials["migrations"]["compatibility"]["target_revision"]
        or any(data["files"].get(name) != sha for name, sha in expected.items())
    ):
        raise ValueError("contradictory source or deployment material")


def _verify_topology(files: dict, images: dict) -> None:
    template = COMPOSE.read_bytes()
    if hashlib.sha256(template).hexdigest() != files["compose.release.yml"]:
        raise ValueError("unexpected topology")
    for name, image in images.items():
        variable = "NTV4_" + name.upper().replace("-", "_") + "_SHA256"
        prefix = image["repository"] + "@"
        slot = (prefix + "sha256:${" + variable + ":?required}").encode()
        if slot not in template:
            raise ValueError("missing topology image")
        template = template.replace(slot, (prefix + image["digest"]).encode())
    if (
        b"$" in template
        or hashlib.sha256(template).hexdigest() != files["compose.pinned.yml"]
    ):
        raise ValueError("inconsistent pinned topology")


def _verify_integrity(
    raw: bytes, expected_sha256: str, payload: Path
) -> tuple[dict, dict[str, str]]:
    if hashlib.sha256(raw).hexdigest() != require_sha256(expected_sha256):
        raise ValueError("unexpected manifest digest")
    data = load_json_strict(raw)
    if canonical_json_bytes(data) != raw:
        raise ValueError("noncanonical manifest")
    validator = Draft202012Validator(load_json_strict(SCHEMA.read_bytes()))
    if not validator.is_valid(data) or b"\\n" in raw:
        raise ValueError("unexpected manifest shape")
    require_canonical_utc_timestamp(data["created_at"])
    source, ci, files = data["source"], data["ci"], data["files"]
    if ci["workflow_commit"] != source["commit"] or ci["url"] != source[
        "remote"
    ] + "/actions/runs/" + str(ci["run_id"]):
        raise ValueError("CI identity mismatch")
    _verify_materials(data)
    version = "1.224.0+ntv4.p" + data["core"]["patch_delta_sha256"][:12]
    if data["core"]["wheel_version"] != version:
        raise ValueError("wrong wheel patch identity")
    wheels = {
        f"nautilus_trader-{version}-cp312-cp312-{tag}.whl": tag for tag in WHEEL_TAGS
    }
    required = (
        REQUIRED_FILES
        | set(wheels)
        | {
            name + suffix
            for name in data["images"]
            for suffix in (".intoto.json", ".spdx.json", ".index.json")
        }
    )
    if set(files) != required or payload.is_symlink() or not payload.is_dir():
        raise ValueError("unexpected inventory")
    if {path.name for path in payload.iterdir()} != required:
        raise ValueError("payload inventory mismatch")
    wheel_hashes = {files[name] for name in wheels}
    if len(wheel_hashes) != len(WHEEL_TAGS):
        raise ValueError("duplicate wheel across platforms")
    subjects = []
    for name in sorted(required):
        if name.endswith((".index.json", ".intoto.json", ".spdx.json")):
            continue  # _verify_image hashes and parses the same bytes.
        if name == "platform.tar":
            _verify_source_context(payload / name, files[name], source)
        elif name not in wheels and _file_hash(payload / name) != files[name]:
            raise ValueError("artifact hash mismatch")
        subjects.append({"name": name, "digest": {"sha256": files[name]}})
    attestation = _evidence(
        payload / "payload.intoto.json", files["payload.intoto.json"]
    )
    if (
        attestation.get("_type") != "https://in-toto.io/Statement/v1"
        or attestation.get("predicateType") != "https://slsa.dev/provenance/v1"
        or attestation.get("subject") != subjects
        or attestation["predicate"]["runDetails"]["builder"]["id"] != data["builder"]
    ):
        raise ValueError("payload provenance subject mismatch")
    if files["installer"] != _file_hash(ROOT / "scripts/v4/install.sh"):
        raise ValueError("installer does not match reviewed preflight material")
    _verify_topology(files, data["images"])
    image_digests = set()
    for name, image in data["images"].items():
        identities = {image["digest"], *image["platforms"].values()}
        if identities & image_digests:
            raise ValueError("reused image identity")
        image_digests.update(identities)
        if (
            image["digest"] != "sha256:" + files[name + ".index.json"]
            or image["runtime_uid"] != 10001
        ):
            raise ValueError("image index or runtime UID mismatch")
        _verify_image(name, image, data["builder"], payload, files)
    if any(image["base_digest"] in image_digests for image in data["images"].values()):
        raise ValueError("runtime image cannot serve as its own base or a peer base")
    fork_rows = None
    for name, tag in wheels.items():
        path = payload / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("invalid wheel path")
        with path.open("rb") as stream:
            body = stream.read(WHEEL_LIMIT + 1)
        if not 0 < len(body) <= WHEEL_LIMIT:
            raise ValueError("invalid wheel size")
        if hashlib.sha256(body).hexdigest() != files[name]:
            raise ValueError("artifact hash mismatch")
        rows = _verify_wheel(body, version, tag)
        if fork_rows is not None and fork_rows != rows:
            raise ValueError("inconsistent wheel fork modules across platforms")
        fork_rows = rows
        del body
    return {
        "integrity_checked": True,
        "manifest_sha256": expected_sha256,
        "signature_verified": False,
        "release_eligible": False,
    }, fork_rows


def verify_integrity(raw: bytes, expected_sha256: str, payload: Path) -> dict:
    receipt, _ = _verify_integrity(raw, expected_sha256, payload)
    return receipt


def check_fork_python(raw: bytes, expected_sha256: str, payload: Path) -> dict:
    """Supplemental comparison against the independently verified checkout.

    Shared bytes across targets alone cannot distinguish upstream from fork.
    No claim about compiled extensions, installed behavior or release trust.
    """
    receipt, rows = _verify_integrity(raw, expected_sha256, payload)
    for path in FORK_PYTHON:
        digest = bytes.fromhex(_file_hash(FORK_SOURCE / path))
        encoded = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if rows[path] != "sha256=" + encoded:
            raise ValueError(f"wheel fork source mismatch: {path}")
    return {**receipt, "fork_python_checked": True}


def _runtime_pins(lock: bytes, expected_sha256: str) -> dict[str, tuple[str, set[str]]]:
    """Parse only the reviewed runner lock format, never pip instructions."""
    if (
        type(lock) is not bytes or not 0 < len(lock) <= DOCUMENT_LIMIT
        or hashlib.sha256(lock).hexdigest() != require_sha256(expected_sha256)
    ):
        raise ValueError("untrusted runtime lock")
    pins = {}
    for line in lock.decode("ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(
            r"([a-zA-Z0-9]+(?:[-_.][a-zA-Z0-9]+)*)==([0-9]+(?:\.[0-9]+)*)"
            r"((?: --hash=sha256:[a-f0-9]{64}){1,2})", line
        )
        if not match:
            raise ValueError("invalid runtime pin")
        name = canonicalize_name(match[1])
        hashes = match[3].split(" --hash=sha256:")[1:]
        if name in pins or len(set(hashes)) != len(hashes) or "0" * 64 in hashes:
            raise ValueError("ambiguous runtime pin")
        pins[name] = (match[2], set(hashes))
    if not pins:
        raise ValueError("empty runtime lock")
    return pins


def _runtime_tags(arch: str):
    # Match the pinned CPython 3.12 Bookworm targets, not the verifier host.
    minimum = 5 if arch == "x86_64" else 17
    platforms = [f"manylinux_2_{v}_{arch}" for v in range(minimum, 37)]
    platforms.append(f"manylinux2014_{arch}")
    if arch == "x86_64":
        platforms.extend(("manylinux1_x86_64", "manylinux2010_x86_64"))
    tags = set(cpython_tags((3, 12), abis=["cp312"], platforms=platforms))
    tags.update(compatible_tags((3, 12), interpreter="cp312", platforms=platforms))
    return tags, set(platforms)


def _runtime_tag(value: str):
    # packaging expands dot-separated tags into a set. Check each original
    # component before expansion can hide empty or repeated alternatives.
    if type(value) is not str or len(value) > 255 or value.count("-") != 2:
        raise ValueError("invalid compatibility tag")
    patterns = (r"(?:py|cp)[0-9]+", r"none|abi3|cp[0-9]+", r"[a-z0-9_]+")
    for field, pattern in zip(value.split("-"), patterns, strict=True):
        atoms = field.split(".")
        if len(atoms) != len(set(atoms)) or any(not re.fullmatch(pattern, a) for a in atoms):
            raise ValueError("invalid compatibility atom")
    return parse_tag(value)


def _runtime_metadata(
    raw: bytes, stem: str, name: str, version: str, tags: set, python_version: str
) -> None:
    """Inspect identity headers only after the entire file matches a trusted pin."""
    info = stem + ".dist-info"
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            roots = {n.split("/")[0] for n in names if n.split("/")[0].endswith(".dist-info")}
            if roots != {info} or len(names) != len(set(names)):
                raise ValueError("ambiguous dependency metadata")

            def headers(file):
                entry = archive.getinfo(f"{info}/{file}")
                if not 0 < entry.file_size <= DOCUMENT_LIMIT:
                    raise ValueError("invalid dependency header size")
                message = BytesHeaderParser().parsebytes(archive.read(entry))
                identity = (
                    ("Name", "Version", "Metadata-Version", "Requires-Python")
                    if file == "METADATA" else ("Wheel-Version", "Tag")
                )
                if message.defects or any(
                    type(value) is not str or not value.isascii()
                    for field in identity for value in message.get_all(field, [])
                ):
                    raise ValueError("malformed dependency headers")
                return message

            metadata = headers("METADATA")
            wheel = headers("WHEEL")
    except (KeyError, OSError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error) as exc:
        raise ValueError("invalid runtime wheel") from exc
    constraints = metadata.get_all("Requires-Python", [])
    if constraints:
        if len(constraints) != 1:
            raise ValueError("ambiguous dependency Python constraint")
        supported = SpecifierSet(constraints[0])
        if not supported or python_version not in supported:
            raise ValueError("incompatible dependency Python constraint")
    declared = wheel.get_all("Tag", [])
    if (
        len(metadata.get_all("Metadata-Version", [])) != 1
        or metadata["Metadata-Version"] not in {
            "1.0", "1.1", "1.2", "2.1", "2.2", "2.3", "2.4", "2.5",
        }
        or len(metadata.get_all("Name", [])) != 1
        or canonicalize_name(metadata["Name"], validate=True) != name
        or metadata.get_all("Version") != [version]
        or wheel.get_all("Wheel-Version") != ["1.0"]
        or not declared or len(declared) != len(set(declared))
        or {tag for value in declared for tag in _runtime_tag(value)} != tags
    ):
        raise ValueError("inconsistent runtime wheel metadata")


def check_runtime_wheels(
    root: Path, lock: bytes, expected_sha256: str, *, python_version: str
) -> dict:
    """Compare a stationary dependency-only wheelhouse, without extracting files."""
    if type(python_version) is not str or not re.fullmatch(r"3\.12\.(?:0|[1-9][0-9]?)", python_version):
        raise ValueError("invalid target interpreter")
    pins = _runtime_pins(lock, expected_sha256)
    targets = {}
    observed = {name: set() for name in pins}
    arches = {"amd64": "x86_64", "arm64": "aarch64"}
    if root.is_symlink() or not root.is_dir() or {x.name for x in root.iterdir()} != arches.keys():
        raise ValueError("unexpected runtime wheel targets")
    for target, arch in arches.items():
        folder = root / target
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("invalid runtime wheel directory")
        inventory = {}
        supported, platforms = _runtime_tags(arch)
        for path in sorted(folder.iterdir()):
            if path.is_symlink() or not path.is_file() or not path.name.isascii():
                raise ValueError("invalid runtime wheel path")
            name, version, build, tags = parse_wheel_filename(path.name)
            fields = path.name[:-4].split("-", 2)
            if name not in pins or name in inventory or build:
                raise ValueError("unexpected runtime wheel")
            required, hashes = pins[name]
            shared = len(hashes) == 1
            if (
                fields[1] != required or str(version) != required
                or _runtime_tag(fields[2]) != tags
                or not tags.intersection(supported)
                or any(t.platform not in ({"any"} if shared else platforms) for t in tags)
            ):
                raise ValueError("incompatible runtime wheel")
            with path.open("rb") as stream:
                raw = stream.read(WHEEL_LIMIT + 1)
            digest = hashlib.sha256(raw).hexdigest()
            if not 0 < len(raw) <= WHEEL_LIMIT or digest not in hashes:
                raise ValueError("unverified runtime wheel")
            _runtime_metadata(raw, "-".join(fields[:2]), name, required, tags, python_version)
            observed[name].add(digest)
            inventory[name] = {"filename": path.name, "sha256": digest, "tag": fields[2]}
        if inventory.keys() != pins.keys():
            raise ValueError("incomplete runtime wheel set")
        targets[target] = inventory
    if any(observed[name] != hashes for name, (_, hashes) in pins.items()):
        raise ValueError("incomplete runtime hash coverage")
    return {
        "lock_sha256": expected_sha256, "python_version": python_version,
        "targets": targets, "release_eligible": False,
    }


def check_image_binding(
    raw: bytes,
    payload: Path,
    *,
    expected_sha256: str,
    metadata: dict[tuple[str, str], tuple[bytes, bytes]],
) -> dict:
    """Check detached synthetic child/config pairs, not layers or a runtime.

    The verified index pins the child, which pins the config. Compare the
    exact canonical documents for this fixed, layerless fixture profile;
    do not read paths, URLs or instructions from supplemental evidence.
    """
    if type(raw) is not bytes or type(metadata) is not dict:
        raise ValueError("invalid platform metadata inputs")
    result = verify_integrity(raw, expected_sha256, payload)
    data = load_json_strict(raw)
    targets = {
        (role, platform)
        for role, image in data["images"].items()
        for platform in image["platforms"]
    }
    if metadata.keys() != targets:
        raise ValueError("incomplete platform metadata")
    digests = {}
    for role, image in data["images"].items():
        name = role + ".index.json"
        index = _evidence(payload / name, data["files"][name])
        if index.keys() != {"schemaVersion", "mediaType", "manifests"}:
            raise ValueError("unexpected platform metadata index")
        digests[role] = {}
        for entry in index["manifests"]:
            platform = entry["platform"]
            if (
                entry.keys() != {"mediaType", "size", "digest", "platform"}
                or platform.keys() != {"os", "architecture"}
            ):
                raise ValueError("unexpected platform metadata descriptor")
            arch = platform["architecture"]
            target = "linux/" + arch
            pair = metadata[role, target]
            if (
                type(pair) is not tuple or len(pair) != 2
                or any(type(b) is not bytes or not 0 < len(b) <= 1 << 20 for b in pair)
            ):
                raise ValueError("invalid platform metadata pair")
            child, config = pair
            config_digest = "sha256:" + hashlib.sha256(config).hexdigest()
            expected_config = {
                "architecture": arch,
                "os": "linux",
                "config": {
                    "User": str(image["runtime_uid"]),
                    "Labels": {
                        "org.opencontainers.image.revision": data["source"]["commit"],
                        "nt.v4.tree": data["source"]["tree"],
                        "nt.v4.context.sha256": data["files"]["platform.tar"],
                        "nt.v4.role": role,
                    },
                },
            }
            expected_child = {
                "schemaVersion": 2,
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": {
                    "mediaType": "application/vnd.oci.image.config.v1+json",
                    "digest": config_digest,
                    "size": len(config),
                },
                "layers": [],
            }
            if (
                config != canonical_json_bytes(expected_config)
                or child != canonical_json_bytes(expected_child)
                or entry["size"] != len(child)
                or entry["digest"] != "sha256:" + hashlib.sha256(child).hexdigest()
            ):
                raise ValueError("inconsistent platform metadata")
            digests[role][target] = config_digest
    return {**result, "config_digests": digests, "runtime_verified": False}


# Ordinary development CI only. No inference from a successful job name:
# a conditional route can omit the steps required for this profile.
_CI_STEPS = {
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


def check_ci_binding(
    raw: bytes,
    payload: Path,
    *,
    expected_sha256: str,
    receipt: bytes,
    receipt_sha256: str,
    push: tuple[int, int],
    pull_request: tuple[int, int],
) -> dict:
    """Compare a pinned, losslessly normalized result for the selected steps.

    The external collector must reject ambiguous names before normalization
    and independently verify the complete job set, current IDs and attempts.
    This is not an authenticated check of GitHub or a release workflow.
    """
    for pin in (push, pull_request):
        if (
            type(pin) is not tuple
            or len(pin) != 2
            or any(type(n) is not int or not 0 < n <= MAX_JSON_COUNT for n in pin)
        ):
            raise ValueError("invalid CI run identity")
    if push[0] == pull_request[0]:
        raise ValueError("repeated CI run")
    if (
        type(raw) is not bytes
        or type(receipt) is not bytes
        or hashlib.sha256(receipt).hexdigest() != require_sha256(receipt_sha256)
    ):
        raise ValueError("unexpected CI evidence")

    verify_integrity(raw, expected_sha256, payload)
    data = load_json_strict(raw)
    if data["ci"]["run_id"] not in (push[0], pull_request[0]):
        raise ValueError("unbound CI run")
    ok = {"status": "completed", "conclusion": "success"}
    jobs = {
        name: {**ok, "steps": {key: ok for key in steps}}
        for name, steps in _CI_STEPS.items()
    }
    runs = [
        {
            **ok,
            "event": event,
            "headSha": data["source"]["commit"],
            "databaseId": number,
            "attempt": attempt,
            "url": f"{data['source']['remote']}/actions/runs/{number}",
            "workflow": ".github/workflows/ci.yml",
            "workflowName": "CI — lint + migration test suite",
            "jobs": jobs,
        }
        for event, (number, attempt) in (("push", push), ("pull_request", pull_request))
    ]
    expected = {
        "schema": "nt-v4-synthetic-ci/1",
        "manifest_sha256": expected_sha256,
        "runs": runs,
    }
    if receipt != canonical_json_bytes(expected):
        raise ValueError("CI evidence mismatch")
    return {
        "ci_binding_checked": True,
        "manifest_sha256": expected_sha256,
        "signature_verified": False,
        "release_eligible": False,
    }


def check_review_binding(
    raw: bytes,
    payload: Path,
    *,
    expected_sha256: str,
    review: bytes,
    review_sha256: str,
    author_id: int,
    reviewer_id: int,
    signer_id: int,
    trusted_key_sha256: str,
) -> dict:
    """Check synthetic consistency, not authentication or release permission.

    The caller must supply independent pins and resolve the three principals
    in one namespace. Neither the payload nor the review supplies these facts.
    """
    principals = (author_id, reviewer_id, signer_id)
    if (
        any(type(value) is not int or not 0 < value <= MAX_JSON_COUNT for value in principals)
        or reviewer_id in (author_id, signer_id)
    ):
        raise ValueError("invalid or conflicting review principals")
    if require_sha256(trusted_key_sha256) == "0" * 64:
        raise ValueError("missing review key fingerprint")
    expected = canonical_json_bytes(
        {
            "schema": "nt-v4-synthetic-review/1",
            "decision": "approved",
            "manifest_sha256": require_sha256(expected_sha256),
            "reviewer": "msaineelesh",
            "custodian": "neelesh",
            "author_id": author_id,
            "reviewer_id": reviewer_id,
            "signer_id": signer_id,
            "trusted_key_sha256": trusted_key_sha256,
        }
    )
    if (
        type(review) is not bytes
        or review != expected
        or hashlib.sha256(review).hexdigest() != require_sha256(review_sha256)
    ):
        raise ValueError("review record mismatch")
    verify_integrity(raw, expected_sha256, payload)
    return {
        "review_binding_checked": True,
        "manifest_sha256": expected_sha256,
        "signature_verified": False,
        "release_eligible": False,
    }


def verify_detached(
    raw: bytes, signature: bytes, public_key: bytes, trusted_sha256: str
) -> None:
    """Authenticate exact bytes against a caller-pinned Ed25519 public key only."""
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if (
        len(public_key) != 32
        or len(signature) != 64
        or hashlib.sha256(public_key).hexdigest() != require_sha256(trusted_sha256)
    ):
        raise ValueError("invalid public verification material")
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, raw)
    except (InvalidSignature, UnsupportedAlgorithm) as exc:
        raise ValueError("signature not verified") from exc


def _read_limited(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid evidence file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("invalid evidence size")
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--integrity-only", action="store_true")
    mode.add_argument("--signature-check-only", action="store_true")
    parser.add_argument("--signature", type=Path)
    parser.add_argument("--trusted-public-key", type=Path)
    parser.add_argument("--trusted-key-sha256")
    options = [arg.partition("=")[0] for arg in sys.argv[1:] if arg.startswith("--")]
    if len(options) != len(set(options)):
        parser.error("duplicate verification argument")
    args = parser.parse_args()
    evidence = (args.signature, args.trusted_public_key, args.trusted_key_sha256)
    supplied = any(value is not None for value in evidence)
    if (supplied and args.integrity_only) or (
        (supplied or args.signature_check_only) and not all(evidence)
    ):
        parser.error(
            "require a detached signature, trusted public key and independent pin together"
        )
    try:
        raw = _read_limited(args.manifest, 1024 * 1024)
        if supplied:
            verify_detached(
                raw,
                _read_limited(args.signature, 64),
                _read_limited(args.trusted_public_key, 32),
                args.trusted_key_sha256,
            )
        verify_integrity(raw, args.expected_sha256, args.payload)
    except (ImportError, OSError, KeyError, TypeError, ValueError, RecursionError):
        print("INVALID_EVIDENCE signature_verified=false release_eligible=false")
        return 2
    if supplied:
        print("SIGNATURE_MATCH signature_verified=true release_eligible=false")
        return 0 if args.signature_check_only else 6
    print("INTEGRITY_ONLY signature_verified=false release_eligible=false")
    return 0 if args.integrity_only else 6


if __name__ == "__main__":
    raise SystemExit(main())
