"""Offline PF10.1 context: only synthetic, non-executed bytes and local Git."""

import hashlib
import io
import json
import os
import runpy
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/v4/assemble-release-context.py"
REMOTE = "https://github.com/neelmusic11/Nautilus_Trader_V3.git"
HOST = "ntv4/runtime/native_host.py"
UI = "nui/manager/static/v3/v4.html"
SDK = "nui/sdk/api_contract.py"
INPUTS = {HOST: b"# $Format:%H$\n", UI: b"synthetic\n", SDK: b"# fixture\n"}
ENV = {
    "PATH": os.defpath,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_ALLOW_PROTOCOL": "",
    "PYTHONDONTWRITEBYTECODE": "1",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(policy):
    return json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()


def git(repo, *args):
    return (
        subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                *args,
            ],
            cwd=repo,
            env=ENV,
        )
        .decode()
        .strip()
    )


def snapshot(repo):
    paths = [HOST, UI, SDK, "docs/unrelated.md"]
    if (repo / ".gitattributes").exists():
        paths.append(".gitattributes")
    git(repo, "--literal-pathspecs", "add", "--", *paths)
    git(repo, "commit", "-qm", "fixture")
    return {
        "remote": REMOTE,
        "commit": git(repo, "rev-parse", "HEAD"),
        "tree": git(repo, "rev-parse", "HEAD^{tree}"),
        "files": {name: digest(data) for name, data in INPUTS.items()},
    }


@pytest.fixture
def source(tmp_path):
    repo = tmp_path / "platform"
    repo.mkdir()
    git(repo, "init", "-q", "--template=", "--object-format=sha1")
    git(repo, "remote", "add", "origin", REMOTE)
    for name, data in {**INPUTS, "docs/unrelated.md": b"exclude"}.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return repo, snapshot(repo)


def api():
    assert SCRIPT.is_file(), "missing context assembler"
    return runpy.run_path(str(SCRIPT))


def assemble(repo, policy):
    raw = canonical(policy)
    return api()["assemble_context"](repo, raw, digest(raw))


def test_deterministic_context_and_binary_cli(source):
    repo, policy = source
    first = assemble(repo, policy)
    assert first == assemble(repo, policy)
    assert api()["verify_context"](first, policy) is None
    encoded = canonical(policy)
    command = [sys.executable, str(SCRIPT), "--repo", str(repo), "--policy-sha256"]
    result = subprocess.run(
        command + [digest(encoded)],
        input=encoded,
        capture_output=True,
        env=ENV,
        check=True,
    )
    assert result.stdout == first
    bad = subprocess.run(
        command + ["0" * 64], input=encoded, capture_output=True, env=ENV
    )
    assert bad.returncode and not bad.stdout and b"pin" in bad.stderr

    files = {
        f"app/{HOST}": INPUTS[HOST],
        f"app/{UI}": INPUTS[UI],
        "app/sdk/api_contract.py": INPUTS[SDK],
    }
    exceptions = "".join(f"!{name}\n" for name in sorted(files))
    files[".dockerignore"] = (
        f"**\n# policy-sha256 {digest(encoded)}\n{exceptions}".encode()
    )
    files["SHA256SUMS"] = "".join(
        f"{digest(files[name])}  {name}\n" for name in sorted(files)
    ).encode()
    with tarfile.open(fileobj=io.BytesIO(first), mode="r:") as archive:
        assert archive.getnames() == sorted(files)
        for member in archive:
            assert member.isfile() and member.mode == 0o644
            assert (member.uid, member.gid, member.mtime) == (0, 0, 0)
            assert archive.extractfile(member).read() == files[member.name]


def test_pin_and_strict_canonical_bytes(source):
    repo, policy = source
    build = api()["assemble_context"]
    raw = canonical(policy)
    with pytest.raises(ValueError, match="pin"):
        build(repo, raw, "0" * 64)
    duplicate = b'{"commit":"bad",' + raw[1:]
    for data in (raw + b"\n", duplicate, b"{", canonical({**policy, "extra": 1})):
        with pytest.raises(ValueError, match="policy"):
            build(repo, data, digest(data))


def test_policy_rejects_unsafe_or_unreviewed_sources_and_aliases(source):
    repo, policy = source
    for path in (
        "../escape.py",
        "/ntv4/runtime/x.py",
        "ntv4/runtime/../x.py",
        "ntv4/runtime//x.py",
        "ntv4/runtime/a\\b.py",
        "ntv4/runtime/*.py",
        "ntv4/runtime/config.py",
        "ntv4/runtime/.env",
        "nui/sdk/secrets.py",
        "nui/manager/static/v3/other.js",
        "ntv4/validation/fixture.py",
        "strategies/run.py",
        ".git/config",
        "tests/test.py",
        "ntv4/runtime/NATIVE_HOST.py",
    ):
        with pytest.raises(ValueError, match="path"):
            assemble(repo, {**policy, "files": {**policy["files"], path: "1" * 64}})
    for change in (
        {"files": {}},
        {"files": {HOST: True}},
        {"commit": "HEAD"},
        {"tree": 0},
        {"remote": None},
    ):
        with pytest.raises(ValueError, match="policy"):
            assemble(repo, {**policy, **change})


def test_context_requires_manifest_remote_spelling(source):
    repo, policy = source
    alias = REMOTE.removesuffix(".git")
    git(repo, "remote", "set-url", "origin", alias)
    with pytest.raises(ValueError, match="invalid policy"):
        assemble(repo, {**policy, "remote": alias})


def test_git_identity_and_dirty_state(source):
    repo, policy = source
    for key in ("commit", "tree"):
        with pytest.raises(ValueError, match="identity"):
            assemble(repo, {**policy, key: "0" * 40})
    git(repo, "remote", "set-url", "origin", "https://example.invalid/other.git")
    with pytest.raises(ValueError, match="identity"):
        assemble(repo, policy)
    git(repo, "remote", "set-url", "origin", REMOTE)
    (repo / "new").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="dirty"):
        assemble(repo, policy)
    (repo / "new").unlink()
    (repo / UI).write_bytes(b"changed")
    with pytest.raises(ValueError, match="dirty"):
        assemble(repo, policy)
    git(repo, "--literal-pathspecs", "add", "--", UI)
    with pytest.raises(ValueError, match="dirty"):
        assemble(repo, policy)


def test_git_status_cannot_hide_selected_edits(source):
    repo, policy = source
    git(repo, "update-index", "--assume-unchanged", "--", HOST)
    (repo / HOST).write_bytes(b"# hidden change\n")
    assert git(repo, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="dirty"):
        assemble(repo, policy)


def test_resealed_context_still_requires_original_policy(source):
    repo, policy = source
    replacement = b"# substituted\n"
    (repo / HOST).write_bytes(replacement)
    changed = snapshot(repo)
    changed["files"][HOST] = digest(replacement)
    raw = assemble(repo, changed)
    verify = api()["verify_context"]
    assert verify(raw, changed) is None
    with pytest.raises(ValueError, match="digest"):
        verify(raw, policy)


def test_missing_and_wrong_bytes(source):
    repo, policy = source
    with pytest.raises(ValueError, match="missing"):
        assemble(repo, {**policy, "files": {"ntv4/runtime/missing.py": "0" * 64}})
    with pytest.raises(ValueError, match="digest"):
        assemble(repo, {**policy, "files": {HOST: "0" * 64}})


@pytest.mark.parametrize(
    "change", ["symlink", "execute", "export-ignore", "export-subst"]
)
def test_reject_nonregular_modes_and_archive_transformations(source, change):
    repo, _ = source
    path = repo / HOST
    if change == "symlink":
        path.unlink()
        path.symlink_to("../../../outside")
    elif change == "execute":
        path.chmod(0o755)
    else:
        (repo / ".gitattributes").write_text(f"{HOST} {change}\n", encoding="ascii")
    with pytest.raises(ValueError, match="mode|attribute"):
        assemble(repo, snapshot(repo))


def test_pure_verifier_rejects_changed_policy_and_noncanonical_tar(source):
    repo, policy = source
    raw = assemble(repo, policy)
    verify = api()["verify_context"]
    with pytest.raises(ValueError):
        verify(raw, {**policy, "tree": "0" * 40})
    for bad in (
        b"",
        b"not tar",
        raw[:-1],
        raw + bytes(512),
        raw + raw,
        raw.replace(b"synthetic", b"swapped!!"),
        raw.replace(b"**\n", b"!!\n"),
        raw.replace(b"  .dockerignore", b"  .dockerignorE"),
    ):
        with pytest.raises(ValueError):
            verify(bad, policy)


@pytest.mark.parametrize(
    "change",
    [
        "absolute",
        "escape",
        "duplicate",
        "case",
        "extra",
        "missing",
        "link",
        "device",
        "executable",
        "timestamp",
        "ignore",
        "inventory",
    ],
)
def test_reject_well_formed_tar_substitutions(source, change):
    repo, policy = source
    raw = assemble(repo, policy)
    output = io.BytesIO()
    with (
        tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as original,
        tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as altered,
    ):
        for entry in original:
            data = original.extractfile(entry).read()
            if entry.name == f"app/{HOST}":
                if change == "missing":
                    continue
                if change in {"duplicate", "case", "extra"}:
                    altered.addfile(entry, io.BytesIO(data))
                entry.name = {
                    "absolute": "/" + entry.name,
                    "escape": "../escape",
                    "case": entry.name.upper(),
                    "extra": "app/extra",
                }.get(change, entry.name)
                if change == "link":
                    entry.type, entry.linkname = tarfile.SYMTYPE, "../../escape"
                    data = b""
                if change == "device":
                    entry.type, data = tarfile.CHRTYPE, b""
                if change == "executable":
                    entry.mode = 0o755
                if change == "timestamp":
                    entry.mtime = 1
            if (change, entry.name) in {
                ("ignore", ".dockerignore"),
                ("inventory", "SHA256SUMS"),
            }:
                data = b""
            entry.size = len(data)
            altered.addfile(entry, io.BytesIO(data))
    with pytest.raises(ValueError):
        api()["verify_context"](output.getvalue(), policy)


@pytest.mark.parametrize("line", [
    "import ntv4.runtime.absent",
    "from ntv4.runtime.absent import Missing",
    "from .absent import Missing",
    "from . import absent",
    "from ..marketdata import missing",
    "from ... import outside",
    "from nui.sdk.api_contract import build_projection_envelope",
    "def lazy():\n    import sdk.unlisted as local",
    "import os, ops.instrument_provider.client",
    "from strategies import live",
    "import ntv4.runtime.native_host.child",
])
@pytest.mark.parametrize("stage", ["assemble", "inspect"])
def test_undeclared_packaged_import_rejected_in_both_directions(source, line, stage):
    repo, _ = source
    data = (line + "\n").encode()
    (repo / HOST).write_bytes(data)
    policy = snapshot(repo)
    policy["files"][HOST] = digest(data)
    if stage == "assemble":
        with pytest.raises(ValueError, match="packaged import"):
            assemble(repo, policy)
        return
    tool = api()
    payload = {path: (data if name == HOST else INPUTS[name])
               for name, path in tool["_destinations"](policy).items()}
    raw = tool["_pack"](payload, policy)
    with pytest.raises(ValueError, match="packaged import"):
        tool["verify_context"](raw, policy)


def test_declared_modules_not_imported_or_executed(source):
    repo, _ = source
    sample = b"import sdk.api_contract\nfrom . import native_host\nraise RuntimeError()\n"
    (repo / HOST).write_bytes(sample)
    policy = snapshot(repo)
    policy["files"][HOST] = digest(sample)
    raw = assemble(repo, policy)
    api()["verify_context"](raw, policy)


@pytest.mark.parametrize("sample", [
    b"# coding: unicode_escape\n# appears inert\\nimport ntv4.runtime.absent\n",
    b"#!/usr/bin/python3\n# coding=unicode_escape\n# text\\nimport strategies\n",
])
def test_archive_cannot_reinterpret_a_comment_as_an_import(source, sample):
    repo, _ = source
    (repo / HOST).write_bytes(sample)
    policy = snapshot(repo)
    policy["files"][HOST] = digest(sample)
    with pytest.raises(ValueError, match="packaged import"):
        assemble(repo, policy)


def test_relative_product_imports_resolve_within_exact_package_tree():
    tool = api()
    inputs = {
        "ntv4/runtime/__init__.py": b"from .native_host import NativeHost\n",
        HOST: b"from ..marketdata import source\n",
        "ntv4/marketdata/source.py": b"from ..runtime.native_host import NativeHost\n",
    }
    policy = {
        "remote": REMOTE, "commit": "a" * 40, "tree": "b" * 40,
        "files": {name: digest(data) for name, data in inputs.items()},
    }
    payload = {"app/" + name: data for name, data in inputs.items()}
    tool["verify_context"](tool["_pack"](payload, policy), policy)


def test_independent_inspector_rejects_non_utf8_encoding():
    tool = api()
    data = b"# coding: latin-1\n# \xe9\n"
    policy = {
        "remote": REMOTE, "commit": "a" * 40, "tree": "b" * 40,
        "files": {HOST: digest(data)},
    }
    archive = tool["_pack"]({"app/" + HOST: data}, policy)
    with pytest.raises(ValueError, match="packaged import"):
        tool["verify_context"](archive, policy)


MANAGER = "nui/manager/v4_dashboard.py"


def manager_policy(repo, files):
    """Commit only local fixture inputs. Never import their contents."""
    for name, data in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    git(repo, "add", "--", *files)
    git(repo, "commit", "-qm", "manager fixture")
    return {
        "layout": "manager-projection-v1",
        "remote": REMOTE,
        "commit": git(repo, "rev-parse", "HEAD"),
        "tree": git(repo, "rev-parse", "HEAD^{tree}"),
        "files": {name: digest(data) for name, data in files.items()},
    }


def test_manager_layout_preserves_actual_imports_and_runner_separation(source):
    repo, _ = source
    files = {name: (ROOT / name).read_bytes() for name in (MANAGER, SDK)}
    policy = manager_policy(repo, files)
    runner = {key: value for key, value in policy.items() if key != "layout"}
    with pytest.raises(ValueError, match="missing packaged import"):
        assemble(repo, runner)

    encoded = canonical(policy)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), "--policy-sha256", digest(encoded)],
        input=encoded, capture_output=True, env=ENV,
    )
    assert result.returncode == 0, result.stderr
    raw = result.stdout
    assert raw == assemble(repo, policy)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        assert archive.getnames() == sorted([".dockerignore", "SHA256SUMS", f"app/{MANAGER}", f"app/{SDK}"])
        for name, data in files.items():
            assert archive.extractfile(f"app/{name}").read() == data
    api()["verify_context"](raw, policy)
    with pytest.raises(ValueError):
        api()["verify_context"](raw, runner)
    with pytest.raises(ValueError, match="pin"):
        api()["assemble_context"](repo, encoded, digest(canonical(runner)))


@pytest.mark.parametrize("line", [
    "import sdk.api_contract",
    "from nui.sdk.unlisted import missing",
    "from strategies import shared",
    "from . import manager",
])
def test_manager_layout_rejects_missing_import_on_both_paths(source, line):
    repo, _ = source
    files = {MANAGER: (line + "\n").encode(), SDK: b"# synthetic\n"}
    policy = manager_policy(repo, files)
    with pytest.raises(ValueError, match="missing packaged import"):
        assemble(repo, policy)
    tool = api()
    raw = tool["_pack"]({"app/" + name: data for name, data in files.items()}, policy)
    with pytest.raises(ValueError, match="missing packaged import"):
        tool["verify_context"](raw, policy)


@pytest.mark.parametrize("change", [
    {"layout": "manager"}, {"layout": None}, {"layout": False},
    {"layout": ["manager-projection-v1"]}, {"destination": "app/sdk"},
    {"remove": SDK}, {"remove": MANAGER}, {"add": HOST}, {"add": UI},
    {"remove": SDK, "add": HOST}, {"remove": MANAGER, "add": UI},
])
def test_manager_layout_requires_exact_policy_and_inventory(source, change):
    repo, _ = source
    files = {MANAGER: b"raise RuntimeError()\n", SDK: b"# synthetic\n"}
    policy = manager_policy(repo, files)
    if "remove" in change:
        del policy["files"][change["remove"]]
    if "add" in change:
        name = change["add"]
        policy["files"][name] = digest(INPUTS[name])
    if change.keys().isdisjoint({"add", "remove"}):
        policy.update(change)
    with pytest.raises(ValueError, match="policy"):
        assemble(repo, policy)
    with pytest.raises(ValueError, match="policy"):
        api()["verify_context"](b"", policy)


@pytest.mark.parametrize("fault", ["moved", "alias", "tamper", "runner_pin", "missing"])
def test_manager_layout_inspector_rejects_repacked_context(source, fault):
    repo, _ = source
    files = {
        MANAGER: b"import nui.sdk.api_contract\nraise RuntimeError()\n",
        SDK: b"raise RuntimeError()\n",
    }
    policy = manager_policy(repo, files)
    tool = api()
    payload = {"app/" + name: data for name, data in files.items()}
    assert assemble(repo, policy) == tool["_pack"](payload, policy)
    pinned = dict(policy)
    if fault in ("moved", "alias"):
        payload["app/sdk/api_contract.py"] = files[SDK]
    if fault in ("moved", "missing"):
        del payload["app/" + SDK]
    if fault == "tamper":
        payload["app/" + SDK] += b"# changed\n"
    if fault == "runner_pin":
        del pinned["layout"]
    # Reproduce all archive checksums and ignore entries for the substitution.
    with pytest.raises(ValueError):
        tool["verify_context"](tool["_pack"](payload, pinned), policy)
