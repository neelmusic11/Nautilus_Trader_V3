"""Build a synthetic Linux amd64 online bundle in memory; no release authority.

The caller independently checks the tag and supplies trusted pins and a
stationary full staging tree. The bundled public key is not a trust source.
"""

import gzip
from hashlib import sha256
import io
from pathlib import Path
import runpy
import tarfile


_verifier = runpy.run_path(
    str(Path(__file__).resolve().with_name("verify-release-manifest.py"))
)
verify_detached = _verifier["verify_detached"]
verify_integrity = _verifier["verify_integrity"]
FILE_LIMIT = 1 << 20
TOTAL_LIMIT = 16 << 20
ONLINE_FILES = (
    "installer",
    "compose.release.yml",
    "compose.pinned.yml",
    "config.schema.json",
    "synthetic-config.json",
    "migration-compatibility.json",
    "release-notes.md",
)


def _archive(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with (
        gzip.GzipFile(
            filename="", mode="wb", fileobj=output, mtime=0, compresslevel=9
        ) as stream,
        tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as archive,
    ):
        for name, body in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o644
            entry.size = len(body)
            archive.addfile(entry, io.BytesIO(body))
    return output.getvalue()


def assemble_online(
    raw: bytes,
    expected_sha256: str,
    payload: Path,
    signature: bytes,
    trusted_public_key: bytes,
    trusted_key_sha256: str,
) -> tuple[str, bytes]:
    if any(type(value) is not bytes for value in (raw, signature, trusted_public_key)):
        raise ValueError("expected immutable evidence bytes")
    if len(raw) > FILE_LIMIT:
        raise ValueError("manifest exceeds file limit")
    verify_detached(raw, signature, trusted_public_key, trusted_key_sha256)
    verify_integrity(raw, expected_sha256, payload)
    manifest = _verifier["load_json_strict"](raw)
    files = {
        "release-manifest.json": raw,
        "release-manifest.sig": signature,
        "release-verification.pub": trusted_public_key,
    }
    # PF10.1 fixes the exact image set. Hash the same snapshot we will package.
    sboms = [name + ".spdx.json" for name in manifest["images"]]
    for name in (*ONLINE_FILES, *sboms):
        path = payload / name
        if payload.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError("invalid online payload file")
        with path.open("rb") as stream:
            data = stream.read(FILE_LIMIT + 1)
        if len(data) > FILE_LIMIT:
            raise ValueError("online payload exceeds file limit")
        if sha256(data).hexdigest() != manifest["files"][name]:
            raise ValueError("online payload digest mismatch")
        files["payload/" + name] = data

    files["SHA256SUMS"] = "".join(
        f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(files.items())
    ).encode("ascii")
    if sum(map(len, files.values())) > TOTAL_LIMIT:
        raise ValueError("online bundle exceeds aggregate limit")
    return f"nt-v4-{manifest['version']}-online-linux-amd64.tar.gz", _archive(files)


def verify_received_online(
    *, tag: str, name: str, archive: bytes, archive_pin: str,
    manifest: bytes, manifest_pin: str, payload: Path, signature: bytes,
    trusted_public_key: bytes, trusted_key_sha256: str,
    metadata: dict[tuple[str, str], tuple[bytes, bytes]] | None = None,
) -> dict:
    """Pair independently pinned compressed bytes with one fully inspected RC.

    Verifier side only, using the producer's compression toolchain. Compare
    the received bytes as opaque data. Do not unpack or execute them.
    Require detached platform evidence for that same manifest. The nested
    PF10.1 result describes metadata consistency, not runtime equivalence.
    """
    if (
        type(archive) is not bytes or not 20 <= len(archive) <= 17 << 20
        or type(archive_pin) is not str or sha256(archive).hexdigest() != archive_pin
        or type(tag) is not str or type(name) is not str
    ):
        raise ValueError("invalid online archive identity")
    expected_name, expected = assemble_online(
        manifest, manifest_pin, payload, signature, trusted_public_key, trusted_key_sha256,
    )
    version = _verifier["load_json_strict"](manifest)["version"]
    if tag != "v" + version or name != expected_name or archive != expected:
        raise ValueError("online archive mismatch")
    binding = _verifier["check_image_binding"](
        manifest, payload, expected_sha256=manifest_pin, metadata=metadata,
    )
    return {
        "image_binding": binding,
        "tag": tag,
        "manifest_sha256": manifest_pin,
        "archive_sha256": archive_pin,
        "release_eligible": False,
        "install_authorized": False,
    }
