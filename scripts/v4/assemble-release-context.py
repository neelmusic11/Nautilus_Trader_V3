"""Offline synthetic platform context only. No checkout, extraction or trust grant.

CLI: pass the canonical policy on stdin and its independent SHA-256 as
--policy-sha256. Only a fully checked uncompressed tar goes to stdout.
"""

import argparse
import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tokenize
from pathlib import Path


REMOTE = "https://github.com/neelmusic11/Nautilus_Trader_V3"
SOURCE = re.compile(
    r"(?:ntv4/__init__\.py|(?:ntv4/(?:runtime|marketdata)|nui/sdk)/[a-zA-Z_][a-zA-Z_0-9]*\.py"
    r"|nui/manager/(?:v4_dashboard\.py|routers/dashboard\.py|static/v3/v4\.(?:html|css|js))"
    r"|ops/instrument_provider/client\.py)"
)
PRIVATE = re.compile(
    r"config|secret|credential|token|password|settings|key|^test_", re.I
)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(policy):
    return json.dumps(policy, sort_keys=True, separators=(",", ":")).encode("ascii")


def _hex(value, length):
    return (
        isinstance(value, str)
        and len(value) == length
        and re.fullmatch("[0-9a-f]+", value)
    )


def _destinations(policy):
    if not isinstance(policy, dict):
        raise ValueError("invalid policy")
    fields = {"remote", "commit", "tree", "files"}
    manager = "layout" in policy
    if manager:
        fields.add("layout")
    if (
        policy.keys() != fields
        or policy["remote"] != REMOTE + ".git"
        or not _hex(policy["commit"], 40)
        or not _hex(policy["tree"], 40)
        or not isinstance(policy["files"], dict)
        or not policy["files"]
    ):
        raise ValueError("invalid policy")
    # The independently pinned projection is a separate input, never
    # an alias or a replacement for the runner's /app/sdk tree.
    if manager and (
        policy["layout"] != "manager-projection-v1"
        or policy["files"].keys() != {"nui/manager/v4_dashboard.py", "nui/sdk/api_contract.py"}
    ):
        raise ValueError("invalid manager policy")
    paths = {}
    seen = set()
    for src, digest in policy["files"].items():
        if not _hex(digest, 64):
            raise ValueError("invalid policy digest")
        if (
            not isinstance(src, str)
            or not SOURCE.fullmatch(src)
            or PRIVATE.search(src.split("/")[-1])
        ):
            raise ValueError("forbidden source path")
        dest = "app/" + (src[4:] if not manager and src.startswith("nui/sdk/") else src)
        if len(dest) > 100 or dest.lower() in seen:
            raise ValueError("invalid or colliding path")
        seen.add(dest.lower())
        paths[src] = dest
    return paths


def _pack(payload, policy):
    exceptions = "".join(f"!{path}\n" for path in sorted(payload))
    ignore = f"**\n# policy-sha256 {_sha(_canonical(policy))}\n{exceptions}"
    files = {**payload, ".dockerignore": ignore.encode("ascii")}
    files["SHA256SUMS"] = "".join(
        f"{_sha(files[path])}  {path}\n" for path in sorted(files)
    ).encode("ascii")
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for path, data in sorted(files.items()):
            member = tarfile.TarInfo(path)
            member.mode = 0o644
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return out.getvalue()


def _check_packaged_imports(payload):
    """Check static product modules at their /app locations, never on sys.path."""
    roots = {"ntv4", "nui", "sdk", "ops", "strategies"}
    modules = {}
    packages = set()
    for name, data in payload.items():
        if not name.endswith(".py"):
            continue
        parts = tuple(name.removeprefix("app/").removesuffix(".py").split("/"))
        for i in range(1, len(parts)):
            packages.add(parts[:i])
        modules[parts] = data

    def require(path):
        if path not in modules and path not in packages:
            raise ValueError("missing packaged import")

    for parts, data in modules.items():
        if parts in packages:
            raise ValueError("ambiguous packaged import")
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
            if encoding not in ("utf-8", "utf-8-sig"):
                raise ValueError("expected UTF-8")
            tree = ast.parse(data.decode(encoding))
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise ValueError("invalid packaged import source") from exc
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    path = tuple(alias.name.split("."))
                    if path[0] in roots:
                        require(path)
            elif isinstance(node, ast.ImportFrom):
                if node.level >= len(parts):
                    raise ValueError("packaged import outside package")
                path = tuple(node.module.split(".")) if node.module else ()
                if node.level:
                    path = parts[:-node.level] + path
                if path[0] not in roots:
                    continue
                require(path)
                # Names taken from a package must be explicit submodules.
                # Attribute existence on a declared leaf is a runtime check.
                if path in packages:
                    for alias in node.names:
                        require((*path, alias.name))


def verify_context(raw: bytes, policy: dict) -> None:
    """Check exact context bytes against an already independently pinned policy."""
    paths = _destinations(policy)
    expected = {dest: policy["files"][src] for src, dest in paths.items()}
    if not isinstance(raw, bytes):
        raise ValueError("invalid context bytes")
    # Read only fixed USTAR headers, never follow links, PAX or compression.
    offset = 0
    payload = {}
    for name in sorted([*expected, ".dockerignore", "SHA256SUMS"]):
        try:
            header = tarfile.TarInfo.frombuf(
                raw[offset : offset + 512], "ascii", "strict"
            )
        except tarfile.HeaderError as exc:
            raise ValueError("invalid context header") from exc
        offset += 512
        if (
            header.type != tarfile.REGTYPE
            or header.name != name
            or not 0 <= header.size <= len(raw) - offset
        ):
            raise ValueError("invalid context entry")
        if name in expected:
            data = raw[offset : offset + header.size]
            if _sha(data) != expected[name]:
                raise ValueError("context digest mismatch")
            payload[name] = data
        offset += (header.size + 511) // 512 * 512
    # Reproduction also checks metadata, padding, inventory, exclusions and EOF.
    if raw != _pack(payload, policy):
        raise ValueError("noncanonical context")
    _check_packaged_imports(payload)


def _git(repo, *args):
    env = {
        "PATH": os.defpath,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_TERMINAL_PROMPT": "0",
    }
    try:
        return subprocess.check_output(
            [
                "git",
                "--no-optional-locks",
                "--literal-pathspecs",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "tar.umask=0022",
                *args,
            ],
            cwd=repo,
            env=env,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        raise ValueError("local Git evidence unavailable") from None


def _sources(repo, policy, paths):
    commit = policy["commit"]
    if (
        _git(repo, "rev-parse", "--show-prefix") != b"\n"
        or _git(repo, "remote", "get-url", "--all", "origin")
        != (policy["remote"] + "\n").encode()
        or _git(repo, "rev-parse", "HEAD", "HEAD^{tree}")
        != f"{commit}\n{policy['tree']}\n".encode()
    ):
        raise ValueError("platform identity mismatch")
    if _git(repo, "check-attr", "--cached", "-z", "-a", "--", *paths):
        raise ValueError("unexpected source attribute")
    # Porcelain can hide edits behind assume-unchanged or skip-worktree.
    index = _git(repo, "ls-files", "-v", "-z")
    if any(row and not row.startswith(b"H ") for row in index.split(b"\0")):
        raise ValueError("dirty or hidden index state")
    if _git(
        repo,
        "status",
        "--porcelain=v1",
        "-uall",
        "--ignored",
        "--ignore-submodules=none",
    ):
        raise ValueError("dirty source")
    listing = _git(repo, "ls-tree", "-z", commit, "--", *paths)
    blobs = {}
    for row in listing.split(b"\0")[:-1]:
        meta, name = row.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if (mode, kind) != (b"100644", b"blob"):
            raise ValueError("unsafe source mode")
        blobs[name.decode()] = oid.decode()
    if blobs.keys() != paths.keys():
        raise ValueError("missing source")

    raw = _git(repo, "archive", "--format=tar", commit, "--", *paths)
    payload = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for member in archive:
            src = member.name
            if member.isdir() and any(path.startswith(src + "/") for path in paths):
                continue
            if src not in paths or paths[src] in payload:
                raise ValueError("unexpected archive path")
            if member.type != tarfile.REGTYPE or member.mode != 0o644:
                raise ValueError("unsafe archive mode")
            data = archive.extractfile(member).read()
            if data != _git(repo, "cat-file", "blob", blobs[src]):
                raise ValueError("Git attribute changed archived bytes")
            if _sha(data) != policy["files"][src]:
                raise ValueError("source digest mismatch")
            payload[paths[src]] = data
    if len(payload) != len(paths):
        raise ValueError("missing archive path")
    return payload


def assemble_context(repo: Path, raw_policy: bytes, policy_sha256: str) -> bytes:
    """Read only the named blobs of a clean local platform clone."""
    if _sha(raw_policy) != policy_sha256:
        raise ValueError("policy pin mismatch")
    try:
        policy = json.loads(raw_policy.decode("ascii"))
    except (ValueError, RecursionError):
        raise ValueError("invalid policy JSON") from None
    paths = _destinations(policy)
    # Exact round trip also rejects duplicate JSON keys and trailing whitespace.
    if _canonical(policy) != raw_policy:
        raise ValueError("noncanonical policy")
    payload = _sources(repo, policy, paths)
    _check_packaged_imports(payload)
    return _pack(payload, policy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--policy-sha256", required=True)
    args = parser.parse_args()
    try:
        raw = assemble_context(args.repo, sys.stdin.buffer.read(), args.policy_sha256)
    except (ValueError, tarfile.TarError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    main()
