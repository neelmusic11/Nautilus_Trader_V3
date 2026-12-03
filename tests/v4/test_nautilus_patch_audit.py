from __future__ import annotations

import copy
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "audit-nautilus-patches.py"
VERIFIER = REPO / "scripts" / "verify-v4-source-lock.py"
FLEET_LOCK = REPO / "config" / "v4" / "fleet.lock.yaml"
REGISTER = REPO / "nautilus_core" / "PATCH_REGISTER.md"
REAL_DELTA_SHA256 = "636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1"


def _load_audit_module():
    spec = importlib.util.spec_from_file_location("audit_nautilus_patches", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_verifier_module():
    spec = importlib.util.spec_from_file_location("verify_v4_source_lock", VERIFIER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, relative: str, content: str, mode: int = 0o644) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    os.chmod(path, mode)


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


@dataclass(frozen=True)
class AuditFixture:
    pristine: Path
    fork: Path
    register: Path
    remote: str
    tag: str
    commit: str
    tree: str


@pytest.fixture()
def audit_fixture(tmp_path: Path) -> AuditFixture:
    audit = _load_audit_module()
    pristine = tmp_path / "pristine"
    fork = tmp_path / "fork"
    pristine.mkdir()
    fork.mkdir()

    _write(
        pristine,
        "nautilus_trader/live/execution_engine.py",
        "NATIVE_REPORT_ADOPTION = False\n",
    )
    _write(
        fork,
        "nautilus_trader/live/execution_engine.py",
        "NATIVE_REPORT_ADOPTION = True\n",
    )
    _write(pristine, "rust-toolchain.toml", "channel = 'fixture'\n", 0o644)
    _write(fork, "rust-toolchain.toml", "channel = 'fixture'\n", 0o755)
    _write(
        pristine,
        ".pre-commit-hooks/check_docs_conventions.sh",
        "#!/bin/sh\n",
        0o755,
    )
    _write(
        fork,
        "tests/unit_tests/live/test_position_readiness_envelope.py",
        "def test_fixture(): pass\n",
    )
    _write(pristine, "unchanged.txt", "same\n")
    _write(fork, "unchanged.txt", "same\n")

    remote = "https://github.com/example/nautilus-fixture"
    tag = "v1.224.0-fixture"
    _git(pristine, "init", "-q")
    _git(pristine, "config", "user.name", "NT V4 Tests")
    _git(pristine, "config", "user.email", "nt-v4-tests@example.invalid")
    _git(pristine, "remote", "add", "origin", remote)
    _git(pristine, "add", "-A")
    _git(pristine, "commit", "-q", "-m", "fixture pristine")
    _git(pristine, "tag", tag)
    commit = _git(pristine, "rev-parse", "HEAD")
    tree = _git(pristine, "rev-parse", "HEAD^{tree}")

    entries = audit.build_inventory(pristine, fork)
    rendered = audit.render_register(
        entries,
        upstream_remote=remote,
        upstream_tag=tag,
        upstream_commit=commit,
        upstream_tree=tree,
    )
    register = tmp_path / "PATCH_REGISTER.md"
    register.write_text(rendered, encoding="utf-8")
    return AuditFixture(pristine, fork, register, remote, tag, commit, tree)


def _identity_args(fixture: AuditFixture) -> list[str]:
    return [
        "--upstream-remote",
        fixture.remote,
        "--upstream-tag",
        fixture.tag,
        "--upstream-commit",
        fixture.commit,
        "--upstream-tree",
        fixture.tree,
    ]


def _run_audit(
    fixture: AuditFixture,
    *,
    register: Path | None = None,
    pristine: Path | None = None,
    identity_args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--check",
            "--pristine-root",
            str(pristine or fixture.pristine),
            "--fork-root",
            str(fixture.fork),
            "--register",
            str(register or fixture.register),
            *(identity_args or _identity_args(fixture)),
        ],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
    )


def test_hermetic_checked_register_matches_exact_delta(audit_fixture: AuditFixture) -> None:
    result = _run_audit(audit_fixture)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PATCH_AUDIT_OK" in result.stdout
    assert "modified=2" in result.stdout
    assert "fork_only=1" in result.stdout
    assert "upstream_only_pruned=1" in result.stdout
    assert "total=4" in result.stdout


def test_generate_with_explicit_pristine_identity_matches_register(
    audit_fixture: AuditFixture,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--generate",
            "--pristine-root",
            str(audit_fixture.pristine),
            "--fork-root",
            str(audit_fixture.fork),
            *_identity_args(audit_fixture),
        ],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == audit_fixture.register.read_text(encoding="utf-8")


def test_register_tampering_is_detected(
    tmp_path: Path,
    audit_fixture: AuditFixture,
) -> None:
    tampered = tmp_path / "tampered-register.md"
    tampered.write_text(
        audit_fixture.register.read_text(encoding="utf-8") + "unauthorized drift\n",
        encoding="utf-8",
    )

    result = _run_audit(audit_fixture, register=tampered)

    assert result.returncode == 4
    assert "PATCH_AUDIT_FAIL" in result.stdout
    assert "register_mismatch" in result.stdout


def test_invalid_utf8_register_has_stable_exit_4(
    tmp_path: Path,
    audit_fixture: AuditFixture,
) -> None:
    invalid = tmp_path / "invalid-register.md"
    invalid.write_bytes(b"\xff")

    result = _run_audit(audit_fixture, register=invalid)

    assert result.returncode == 4
    assert "PATCH_AUDIT_FAIL reason=register_encoding" in result.stdout
    assert "Traceback" not in result.stderr


def test_missing_pristine_evidence_is_unavailable(
    tmp_path: Path,
    audit_fixture: AuditFixture,
) -> None:
    result = _run_audit(audit_fixture, pristine=tmp_path / "missing")

    assert result.returncode == 7
    assert "PATCH_AUDIT_UNAVAILABLE" in result.stdout


def test_pristine_remote_with_port_is_rejected(
    audit_fixture: AuditFixture,
) -> None:
    _git(
        audit_fixture.pristine,
        "remote",
        "set-url",
        "origin",
        "https://github.com:8443/example/nautilus-fixture",
    )

    result = _run_audit(audit_fixture)

    assert result.returncode == 4
    assert "PATCH_AUDIT_FAIL reason=pristine_remote" in result.stdout


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("tag", "v9.9.9-missing", "pristine_tag"),
        ("commit", "0" * 40, "pristine_commit"),
        ("tree", "1" * 40, "pristine_tree"),
    ],
)
def test_declared_pristine_identity_tamper_has_stable_exit_4(
    audit_fixture: AuditFixture,
    field: str,
    value: str,
    reason: str,
) -> None:
    identity = {
        "remote": audit_fixture.remote,
        "tag": audit_fixture.tag,
        "commit": audit_fixture.commit,
        "tree": audit_fixture.tree,
    }
    identity[field] = value
    identity_args = [
        "--upstream-remote",
        identity["remote"],
        "--upstream-tag",
        identity["tag"],
        "--upstream-commit",
        identity["commit"],
        "--upstream-tree",
        identity["tree"],
    ]

    result = _run_audit(audit_fixture, identity_args=identity_args)

    assert result.returncode == 4, result.stdout + result.stderr
    assert f"PATCH_AUDIT_FAIL reason={reason}" in result.stdout


def test_fixture_inventory_covers_hashes_modes_and_substantive_metadata(
    audit_fixture: AuditFixture,
) -> None:
    audit = _load_audit_module()
    entries = audit.build_inventory(audit_fixture.pristine, audit_fixture.fork)

    assert [entry.path for entry in entries] == [
        ".pre-commit-hooks/check_docs_conventions.sh",
        "nautilus_trader/live/execution_engine.py",
        "rust-toolchain.toml",
        "tests/unit_tests/live/test_position_readiness_envelope.py",
    ]
    assert {entry.status for entry in entries} == {
        "modified",
        "fork-only",
        "upstream-only/pruned",
    }
    mode_entry = next(entry for entry in entries if entry.path == "rust-toolchain.toml")
    assert mode_entry.pristine_sha256 == mode_entry.fork_sha256
    assert mode_entry.pristine_mode == "100644"
    assert mode_entry.fork_mode == "100755"
    project_entries = [entry for entry in entries if entry.status != "upstream-only/pruned"]
    assert all("reviewed fork divergence" not in entry.purpose for entry in project_entries)
    assert all("tests/" in entry.tests or "cargo test" in entry.tests for entry in project_entries)
    assert all(entry.disposition in {"forward-port", "remove"} for entry in entries)


def test_unreviewed_fork_addition_has_stable_exit_4(
    audit_fixture: AuditFixture,
) -> None:
    _write(
        audit_fixture.fork,
        "nautilus_trader/unreviewed_runtime.py",
        "VALUE = 1\n",
    )

    result = _run_audit(audit_fixture)

    assert result.returncode == 4
    assert "PATCH_AUDIT_FAIL reason=unreviewed_project_patch_metadata" in result.stdout


def test_unreviewed_fork_removal_has_stable_exit_4(
    audit_fixture: AuditFixture,
) -> None:
    (audit_fixture.fork / "nautilus_trader/live/execution_engine.py").unlink()

    result = _run_audit(audit_fixture)

    assert result.returncode == 4
    assert "PATCH_AUDIT_FAIL reason=unreviewed_pruned_path_metadata" in result.stdout


def test_checked_real_register_is_structurally_complete_without_pristine_checkout() -> None:
    text = REGISTER.read_text(encoding="utf-8")
    assert "- Modified paths: `34`" in text
    assert "- Fork-only paths: `6`" in text
    assert "- Upstream-only/pruned paths: `93`" in text
    assert "- Total file-level delta paths: `133`" in text
    assert (
        "- Stage A coarse `diff -qr` observations: `62` "
        "(34 modified, 4 fork-only, 24 upstream-only records)" in text
    )
    assert "excluded project metadata `PATCHES.md` and `VENDORED_FROM.md`" in text
    assert "expands those 24 upstream-only records to 93 individual pruned files" in text

    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert len(rows) == 133
    statuses = [row.split(" | ")[1] for row in rows]
    assert statuses.count("modified") == 34
    assert statuses.count("fork-only") == 6
    assert statuses.count("upstream-only/pruned") == 93
    assert all(re.search(r"`[0-9a-f]{64}`", row) for row in rows)
    project_rows = [row for row in rows if "upstream-only/pruned" not in row]
    assert all("reviewed fork divergence" not in row for row in project_rows)
    assert all("V4 patch audit" in row or "tests/" in row or "cargo test" in row for row in project_rows)


def test_checked_real_register_binds_lock_header_and_exact_row_identities() -> None:
    verifier = _load_verifier_module()
    lock, _ = verifier.load_checked_yaml(FLEET_LOCK)
    verifier.validate_schema(lock)

    summary = verifier.verify_checked_patch_register(REPO, lock["nautilus_core"])

    assert summary.delta_sha256 == REAL_DELTA_SHA256
    assert summary.counts == {
        "fork-only": 6,
        "modified": 34,
        "upstream-only/pruned": 93,
    }
    assert summary.total == 133


def test_checked_register_rejects_row_identity_tamper_even_when_file_hash_is_resealed(
    tmp_path: Path,
) -> None:
    verifier = _load_verifier_module()
    lock, _ = verifier.load_checked_yaml(FLEET_LOCK)
    core = copy.deepcopy(lock["nautilus_core"])
    register = tmp_path / "PATCH_REGISTER.md"
    text = REGISTER.read_text(encoding="utf-8")
    pristine_hash = re.search(
        r"\| `[0-9a-f]{64}` \| — \| — \|",
        text,
    )
    assert pristine_hash is not None
    mutated = text[: pristine_hash.start()] + pristine_hash.group().replace(
        re.search(r"[0-9a-f]{64}", pristine_hash.group()).group(),
        "0" * 64,
    ) + text[pristine_hash.end() :]
    register.write_text(mutated, encoding="utf-8")
    core["patch_register"]["path"] = register.name
    core["patch_register"]["sha256"] = hashlib.sha256(register.read_bytes()).hexdigest()

    with pytest.raises(verifier.CheckFailure) as failure:
        verifier.verify_checked_patch_register(tmp_path, core)

    assert failure.value.exit_code == 4
    assert failure.value.reason == "checked_register_delta_mismatch"


def test_checked_register_rejects_contradictory_resealed_header(tmp_path: Path) -> None:
    verifier = _load_verifier_module()
    lock, _ = verifier.load_checked_yaml(FLEET_LOCK)
    core = copy.deepcopy(lock["nautilus_core"])
    register = tmp_path / "PATCH_REGISTER.md"
    expected = "- Upstream tag: `v1.224.0`"
    mutated = REGISTER.read_text(encoding="utf-8").replace(
        expected,
        "- Upstream tag: `v0.0.0-tampered`\n" + expected,
        1,
    )
    register.write_text(mutated, encoding="utf-8")
    core["patch_register"]["path"] = register.name
    core["patch_register"]["sha256"] = hashlib.sha256(register.read_bytes()).hexdigest()

    with pytest.raises(verifier.CheckFailure) as failure:
        verifier.verify_checked_patch_register(tmp_path, core)

    assert failure.value.exit_code == 4
    assert failure.value.reason == "checked_register_header_mismatch"


def test_delta_digest_is_deterministic(audit_fixture: AuditFixture) -> None:
    audit = _load_audit_module()
    entries = audit.build_inventory(audit_fixture.pristine, audit_fixture.fork)
    digest = audit.delta_sha256(entries)

    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == audit.delta_sha256(audit.build_inventory(audit_fixture.pristine, audit_fixture.fork))
    assert digest == hashlib.sha256(audit.canonical_delta_bytes(entries)).hexdigest()


def test_historical_count_reconciliation_requires_exact_reviewed_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit = _load_audit_module()
    entries = []
    for status, count in (("modified", 34), ("fork-only", 6), ("upstream-only/pruned", 93)):
        for index in range(count):
            entries.append(
                audit.PatchEntry(
                    path=f"fixture/{status}/{index}",
                    status=status,
                    pristine_mode=None,
                    pristine_sha256=None,
                    fork_mode=None,
                    fork_sha256=None,
                    owner="fixture",
                    purpose="fixture",
                    tests="fixture",
                    disposition="remove",
                ),
            )
    monkeypatch.setattr(audit, "delta_sha256", lambda _: "f" * 64)

    rendered = audit.render_register(entries)

    assert "Stage A coarse `diff -qr` observations" not in rendered
