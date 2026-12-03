#!/usr/bin/env python3
"""Generate or verify the exact Nautilus v1.224.0 pristine-to-fork delta."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urlsplit


UPSTREAM_TAG = "v1.224.0"
UPSTREAM_REMOTE = "https://github.com/nautechsystems/nautilus_trader"
UPSTREAM_COMMIT = "076fe374f769ab65654aa5d472f8970ae47607eb"
UPSTREAM_TREE = "1f7e1a83399beb74206eaede1d1baaf1d7874e98"
PRODUCTION_DELTA_SHA256 = "636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1"
DEFAULT_PRISTINE_ROOT = Path(
    "/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/"
    "upstream-nautilus-v1.224.0",
)
REGISTER_NAME = "PATCH_REGISTER.md"
EXCLUDED_PATHS = frozenset({REGISTER_NAME})
SHA40 = re.compile(r"[0-9a-f]{40}\Z")
UPSTREAM_TAG_PATTERN = re.compile(r"v[0-9A-Za-z][0-9A-Za-z._-]*\Z")


class AuditUnavailable(Exception):
    """Required local evidence cannot be read or evaluated."""


class AuditMismatch(Exception):
    """Required provenance or checked register does not match."""


@dataclass(frozen=True)
class FileIdentity:
    mode: str
    sha256: str


@dataclass(frozen=True)
class PatchEntry:
    path: str
    status: str
    pristine_mode: str | None
    pristine_sha256: str | None
    fork_mode: str | None
    fork_sha256: str | None
    owner: str
    purpose: str
    tests: str
    disposition: str


def _normalize_remote(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise AuditMismatch("pristine_remote") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise AuditMismatch("pristine_remote")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not path.startswith("/") or path.count("/") != 2:
        raise AuditMismatch("pristine_remote")
    return f"https://{parsed.hostname.lower()}{path}"


def _git(
    root: Path,
    *arguments: str,
    mismatch_reason: str | None = None,
) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=False,
            capture_output=True,
            text=True,
        )
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditUnavailable("git_unavailable") from exc
    if result.returncode != 0:
        if mismatch_reason is not None:
            raise AuditMismatch(mismatch_reason)
        raise AuditUnavailable("git_evidence_unavailable")
    return result.stdout.strip()


def verify_pristine_identity(
    root: Path,
    *,
    upstream_remote: str = UPSTREAM_REMOTE,
    upstream_tag: str = UPSTREAM_TAG,
    upstream_commit: str = UPSTREAM_COMMIT,
    upstream_tree: str = UPSTREAM_TREE,
) -> None:
    if not root.is_dir():
        raise AuditUnavailable("pristine_root_missing")
    if _normalize_remote(upstream_remote) != upstream_remote:
        raise AuditMismatch("expected_remote_noncanonical")
    if SHA40.fullmatch(upstream_commit) is None or SHA40.fullmatch(upstream_tree) is None:
        raise AuditMismatch("expected_git_identity")
    if UPSTREAM_TAG_PATTERN.fullmatch(upstream_tag) is None:
        raise AuditMismatch("expected_tag")
    if (
        _normalize_remote(
            _git(
                root,
                "remote",
                "get-url",
                "origin",
                mismatch_reason="pristine_remote",
            ),
        )
        != upstream_remote
    ):
        raise AuditMismatch("pristine_remote")
    if _git(root, "rev-parse", "HEAD", mismatch_reason="pristine_commit") != upstream_commit:
        raise AuditMismatch("pristine_commit")
    if _git(root, "rev-parse", "HEAD^{tree}", mismatch_reason="pristine_tree") != upstream_tree:
        raise AuditMismatch("pristine_tree")
    if (
        _git(
            root,
            "rev-parse",
            f"refs/tags/{upstream_tag}^{{commit}}",
            mismatch_reason="pristine_tag",
        )
        != upstream_commit
    ):
        raise AuditMismatch("pristine_tag")
    if _git(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
        mismatch_reason="pristine_dirt",
    ):
        raise AuditMismatch("pristine_dirt")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise AuditUnavailable("file_unreadable") from exc
    return digest.hexdigest()


def _file_identity(path: Path) -> FileIdentity:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise AuditUnavailable("file_unreadable") from exc
    if stat.S_ISLNK(metadata.st_mode):
        try:
            target = os.readlink(path).encode("utf-8")
        except (OSError, UnicodeEncodeError) as exc:
            raise AuditUnavailable("symlink_unreadable") from exc
        return FileIdentity("120000", hashlib.sha256(target).hexdigest())
    if not stat.S_ISREG(metadata.st_mode):
        raise AuditUnavailable("unsupported_file_type")
    mode = "100755" if metadata.st_mode & 0o111 else "100644"
    return FileIdentity(mode, _sha256_file(path))


def _walk_files(root: Path) -> dict[str, FileIdentity]:
    if not root.is_dir():
        raise AuditUnavailable("source_root_missing")
    result: dict[str, FileIdentity] = {}
    try:
        iterator = os.walk(root, topdown=True, followlinks=False)
        for directory, dirnames, filenames in iterator:
            directory_path = Path(directory)
            relative_directory = directory_path.relative_to(root)
            dirnames[:] = sorted(name for name in dirnames if name != ".git")

            for name in tuple(dirnames):
                candidate = directory_path / name
                if candidate.is_symlink():
                    dirnames.remove(name)
                    relative = (relative_directory / name).as_posix()
                    if relative not in EXCLUDED_PATHS:
                        result[relative] = _file_identity(candidate)

            for name in sorted(filenames):
                relative = (relative_directory / name).as_posix()
                if relative.startswith(".git/") or relative in EXCLUDED_PATHS:
                    continue
                if relative in result:
                    raise AuditUnavailable("duplicate_path")
                result[relative] = _file_identity(directory_path / name)
    except OSError as exc:
        raise AuditUnavailable("source_walk_unavailable") from exc
    return result


@dataclass(frozen=True)
class PatchPolicy:
    paths: frozenset[str]
    owner: str
    purpose: str
    tests: str
    disposition: str = "forward-port"


PROJECT_PATCH_POLICIES: tuple[PatchPolicy, ...] = (
    PatchPolicy(
        frozenset({"PATCHES.md"}),
        "nautilus-vendor-maintainers",
        "Document each out-of-tree behavior change, its incident history, and its forward-port or removal condition.",
        "tests/v4/test_nautilus_patch_audit.py (inventory, metadata policy, and digest checks)",
    ),
    PatchPolicy(
        frozenset({"VENDORED_FROM.md"}),
        "nautilus-vendor-maintainers",
        "Bind the vendored snapshot to its upstream release and commit and preserve upgrade provenance.",
        "tests/v4/test_nautilus_patch_audit.py (provenance and checked-register parity)",
    ),
    PatchPolicy(
        frozenset({"VERSION"}),
        "nautilus-vendor-maintainers",
        "Publish the vendored Nautilus release version consumed by the local packaging pipeline.",
        "tests/v4/test_nautilus_patch_audit.py (fork-only path and file-hash coverage)",
    ),
    PatchPolicy(
        frozenset(
            {
                "crates/adapters/binance/src/spot/execution.rs",
                "nautilus_trader/adapters/binance/spot/execution.py",
                "tests/integration_tests/adapters/binance/test_execution_spot.py",
            },
        ),
        "binance-adapter",
        "Synthesize deterministic spot PositionStatusReports from non-cash wallet balances with stablecoin and quote-priority safeguards.",
        "tests/integration_tests/adapters/binance/test_execution_spot.py; tests/v4/test_nautilus_patch_audit.py",
    ),
    PatchPolicy(
        frozenset(
            {
                "crates/adapters/binance/src/futures/execution.rs",
                "nautilus_trader/adapters/binance/config.py",
                "nautilus_trader/adapters/binance/futures/enums.py",
                "nautilus_trader/adapters/binance/futures/execution.py",
                "nautilus_trader/adapters/binance/futures/schemas/account.py",
                "nautilus_trader/adapters/binance/futures/schemas/user.py",
                "tests/integration_tests/adapters/binance/test_config_validation.py",
                "tests/integration_tests/adapters/binance/test_execution_futures.py",
                "tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py",
            },
        ),
        "binance-adapter",
        "Preserve Binance futures hedge-side, margin-type, leverage, account-event, and position-report reconciliation semantics.",
        "tests/integration_tests/adapters/binance/test_config_validation.py; tests/integration_tests/adapters/binance/test_execution_futures.py; tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py",
    ),
    PatchPolicy(
        frozenset(
            {
                "nautilus_trader/adapters/binance/common/schemas/account.py",
                "nautilus_trader/adapters/binance/common/symbol.py",
                "nautilus_trader/adapters/binance/execution.py",
                "tests/integration_tests/adapters/binance/test_parsing_common.py",
                "tests/integration_tests/adapters/binance/test_parsing_ws.py",
            },
        ),
        "binance-adapter",
        "Carry adapter-wide symbol normalization, account parsing, and partial-report health metadata into reconciliation.",
        "tests/integration_tests/adapters/binance/test_parsing_common.py; tests/integration_tests/adapters/binance/test_parsing_ws.py; tests/integration_tests/adapters/binance/test_execution_futures.py",
    ),
    PatchPolicy(
        frozenset(
            {
                "nautilus_trader/execution/engine.pxd",
                "nautilus_trader/execution/engine.pyx",
                "nautilus_trader/execution/messages.pxd",
                "nautilus_trader/execution/messages.pyx",
                "nautilus_trader/execution/reports.py",
                "nautilus_trader/live/execution_client.py",
                "nautilus_trader/live/execution_engine.py",
                "nautilus_trader/live/reconciliation.py",
                "nautilus_trader/trading/trader.py",
                "tests/unit_tests/execution/test_engine.py",
                "tests/unit_tests/live/test_execution_client.py",
                "tests/unit_tests/live/test_execution_engine.py",
                "tests/unit_tests/live/test_execution_recon.py",
                "tests/unit_tests/live/test_position_readiness_envelope.py",
            },
        ),
        "execution-reconciliation",
        "Propagate completeness-aware reports, exact-side external claims, readiness envelopes, and scoped native-report adoption through execution reconciliation.",
        "tests/unit_tests/execution/test_engine.py; tests/unit_tests/live/test_execution_client.py; tests/unit_tests/live/test_execution_engine.py; tests/unit_tests/live/test_execution_recon.py; tests/unit_tests/live/test_position_readiness_envelope.py",
    ),
    PatchPolicy(
        frozenset(
            {
                "nautilus_trader/risk/config.py",
                "nautilus_trader/risk/engine.pxd",
                "nautilus_trader/risk/engine.pyx",
                "tests/unit_tests/risk/test_engine_safety_lane.py",
            },
        ),
        "risk-kernel",
        "Add a bounded safety command lane so close and risk-reducing traffic can drain while standard submissions are gated.",
        "tests/unit_tests/risk/test_engine_safety_lane.py; tests/v4/test_nautilus_patch_audit.py",
    ),
    PatchPolicy(
        frozenset({"crates/infrastructure/src/sql/cache.rs"}),
        "rust-infrastructure",
        "Replace panic-prone SQL cache startup with bounded connection retries and explicit failure logging.",
        "cargo test -p nautilus-infrastructure; tests/v4/test_nautilus_patch_audit.py",
    ),
    PatchPolicy(
        frozenset({"rust-toolchain.toml"}),
        "rust-core-toolchain",
        "Pin the Rust channel and components used to reproduce the vendored core build.",
        "cargo test --workspace; tests/v4/test_nautilus_patch_audit.py (mode and hash coverage)",
    ),
)


def _pruned_metadata(path: str) -> tuple[str, str, str, str]:
    if path.startswith(".docker/"):
        return (
            "nautilus-vendor-maintainers",
            "Omit the upstream container entrypoint because NT V4 packages the vendored source through project-owned images.",
            "tests/v4/test_nautilus_patch_audit.py (complete pruned-file inventory)",
            "remove",
        )
    if path.startswith(".pre-commit-hooks/"):
        return (
            "build-toolchain",
            "Omit upstream contributor pre-commit helpers from the source-only production vendor snapshot.",
            "tests/v4/test_nautilus_patch_audit.py (complete pruned-file inventory)",
            "remove",
        )
    if path.startswith("scripts/"):
        return (
            "build-toolchain",
            "Omit upstream maintainer, release, and developer scripts not invoked by the NT V4 vendored build.",
            "tests/v4/test_nautilus_patch_audit.py (complete pruned-file inventory)",
            "remove",
        )
    if path.startswith("crates/adapters/databento/test_data/") or path.startswith(
        "tests/test_data/"
    ):
        return (
            "nautilus-core-quality",
            "Omit upstream binary test fixtures that are not production runtime inputs; retain their absence as an explicit file-level delta.",
            "tests/v4/test_nautilus_patch_audit.py (complete pruned-file inventory and hashes)",
            "remove",
        )
    raise AuditMismatch("unreviewed_pruned_path_metadata")


def _metadata(path: str, status: str) -> tuple[str, str, str, str]:
    if status == "upstream-only/pruned":
        return _pruned_metadata(path)
    matches = [policy for policy in PROJECT_PATCH_POLICIES if path in policy.paths]
    if len(matches) != 1:
        raise AuditMismatch("unreviewed_project_patch_metadata")
    policy = matches[0]
    return policy.owner, policy.purpose, policy.tests, policy.disposition


def build_inventory(pristine_root: Path, fork_root: Path) -> list[PatchEntry]:
    pristine = _walk_files(Path(pristine_root))
    fork = _walk_files(Path(fork_root))
    entries: list[PatchEntry] = []
    for path in sorted(set(pristine) | set(fork)):
        pristine_identity = pristine.get(path)
        fork_identity = fork.get(path)
        if pristine_identity == fork_identity:
            continue
        if pristine_identity is None:
            status = "fork-only"
        elif fork_identity is None:
            status = "upstream-only/pruned"
        else:
            status = "modified"
        owner, purpose, tests, disposition = _metadata(path, status)
        entries.append(
            PatchEntry(
                path=path,
                status=status,
                pristine_mode=None if pristine_identity is None else pristine_identity.mode,
                pristine_sha256=(
                    None if pristine_identity is None else pristine_identity.sha256
                ),
                fork_mode=None if fork_identity is None else fork_identity.mode,
                fork_sha256=None if fork_identity is None else fork_identity.sha256,
                owner=owner,
                purpose=purpose,
                tests=tests,
                disposition=disposition,
            ),
        )
    return entries


def _delta_payload(entries: Iterable[PatchEntry]) -> list[dict[str, str | None]]:
    return [
        {
            "fork_mode": entry.fork_mode,
            "fork_sha256": entry.fork_sha256,
            "path": entry.path,
            "pristine_mode": entry.pristine_mode,
            "pristine_sha256": entry.pristine_sha256,
            "status": entry.status,
        }
        for entry in entries
    ]


def canonical_delta_bytes(entries: Iterable[PatchEntry]) -> bytes:
    return json.dumps(
        _delta_payload(entries),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def delta_sha256(entries: Iterable[PatchEntry]) -> str:
    return hashlib.sha256(canonical_delta_bytes(entries)).hexdigest()


def _cell(value: str | None, *, code: bool = False) -> str:
    if value is None:
        return "—"
    clean = value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")
    return f"`{clean}`" if code else clean


def render_register(
    entries: list[PatchEntry],
    *,
    upstream_remote: str = UPSTREAM_REMOTE,
    upstream_tag: str = UPSTREAM_TAG,
    upstream_commit: str = UPSTREAM_COMMIT,
    upstream_tree: str = UPSTREAM_TREE,
) -> str:
    counts = {
        status: sum(entry.status == status for entry in entries)
        for status in ("modified", "fork-only", "upstream-only/pruned")
    }
    digest = delta_sha256(entries)
    lines = [
        "# Nautilus Core Patch Register",
        "",
        "This file is generated deterministically by `scripts/audit-nautilus-patches.py`.",
        "It inventories the complete filesystem delta from pristine NautilusTrader v1.224.0",
        "to the vendored `nautilus_core` fork. VCS internals and this generated register are",
        "the only exclusions. `forward-port` entries must move with an upgrade; `remove`",
        "entries are intentional upstream paths omitted from the vendored fork and must be",
        "re-evaluated before changing the upstream base.",
        "",
        f"- Upstream tag: `{upstream_tag}`",
        f"- Upstream remote: `{upstream_remote}`",
        f"- Upstream commit: `{upstream_commit}`",
        f"- Upstream tree: `{upstream_tree}`",
        f"- Delta SHA-256: `{digest}`",
        f"- Modified paths: `{counts['modified']}`",
        f"- Fork-only paths: `{counts['fork-only']}`",
        f"- Upstream-only/pruned paths: `{counts['upstream-only/pruned']}`",
        f"- Total file-level delta paths: `{len(entries)}`",
    ]
    if (
        upstream_remote == UPSTREAM_REMOTE
        and upstream_tag == UPSTREAM_TAG
        and upstream_commit == UPSTREAM_COMMIT
        and upstream_tree == UPSTREAM_TREE
        and digest == PRODUCTION_DELTA_SHA256
        and counts
        == {"modified": 34, "fork-only": 6, "upstream-only/pruned": 93}
    ):
        lines.extend(
            [
                "- Stage A coarse `diff -qr` observations: `62` (34 modified, 4 fork-only, 24 upstream-only records)",
                "- Reconciliation: Stage A excluded project metadata `PATCHES.md` and `VENDORED_FROM.md`; this exact inventory includes both and expands those 24 upstream-only records to 93 individual pruned files.",
            ],
        )
    lines.extend(
        [
            "",
            "| Path | Status | Pristine mode | Pristine SHA-256 | Fork mode | Fork SHA-256 | Owner | Purpose | Tests | Disposition |",
            "|---|---|---:|---|---:|---|---|---|---|---|",
        ],
    )
    for entry in entries:
        lines.append(
            "| "
            + " | ".join(
                [
                    _cell(entry.path, code=True),
                    _cell(entry.status),
                    _cell(entry.pristine_mode, code=True),
                    _cell(entry.pristine_sha256, code=True),
                    _cell(entry.fork_mode, code=True),
                    _cell(entry.fork_sha256, code=True),
                    _cell(entry.owner),
                    _cell(entry.purpose),
                    _cell(entry.tests),
                    _cell(entry.disposition),
                ],
            )
            + " |",
        )
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="verify the checked register")
    action.add_argument("--generate", action="store_true", help="write the register to stdout")
    parser.add_argument("--pristine-root", type=Path, default=DEFAULT_PRISTINE_ROOT)
    parser.add_argument("--fork-root", type=Path)
    parser.add_argument("--register", type=Path)
    parser.add_argument("--upstream-remote", default=UPSTREAM_REMOTE)
    parser.add_argument("--upstream-tag", default=UPSTREAM_TAG)
    parser.add_argument("--upstream-commit", default=UPSTREAM_COMMIT)
    parser.add_argument("--upstream-tree", default=UPSTREAM_TREE)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    repository_root = Path(__file__).resolve().parents[1]
    fork_root = arguments.fork_root or repository_root / "nautilus_core"
    register = arguments.register or fork_root / REGISTER_NAME
    try:
        identity = {
            "upstream_remote": arguments.upstream_remote,
            "upstream_tag": arguments.upstream_tag,
            "upstream_commit": arguments.upstream_commit,
            "upstream_tree": arguments.upstream_tree,
        }
        verify_pristine_identity(arguments.pristine_root, **identity)
        entries = build_inventory(arguments.pristine_root, fork_root)
        rendered = render_register(entries, **identity)
        if arguments.generate:
            sys.stdout.write(rendered)
            return 0
        try:
            checked = register.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise AuditMismatch("register_encoding") from exc
        except OSError as exc:
            raise AuditUnavailable("register_unavailable") from exc
        if checked != rendered:
            raise AuditMismatch("register_mismatch")
    except AuditMismatch as exc:
        print(f"PATCH_AUDIT_FAIL reason={exc}")
        return 4
    except AuditUnavailable as exc:
        print(f"PATCH_AUDIT_UNAVAILABLE reason={exc}")
        return 7

    counts = {
        status: sum(entry.status == status for entry in entries)
        for status in ("modified", "fork-only", "upstream-only/pruned")
    }
    print(
        "PATCH_AUDIT_OK "
        f"modified={counts['modified']} "
        f"fork_only={counts['fork-only']} "
        f"upstream_only_pruned={counts['upstream-only/pruned']} "
        f"total={len(entries)} "
        f"delta_sha256={delta_sha256(entries)}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
