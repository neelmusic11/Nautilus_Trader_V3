"""PF10.2 offline preflight only. Never run candidate scripts or a Docker daemon."""

import hashlib
import os
from pathlib import Path
import runpy
import subprocess

import pytest

from ntv4.validation.canonical import canonical_json_bytes

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "scripts/v4/install.sh"
FIXTURES = runpy.run_path(str(ROOT / "tests/v4/test_release_manifest.py"))
PUBLIC, SIGNATURE = FIXTURES["VECTOR_PUBLIC"], FIXTURES["VECTOR_SIGNATURE"]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def invoke(script, *args):
    return subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-c", script, "preflight", *args],
        capture_output=True,
        text=True,
        timeout=15,
        env={"PATH": os.defpath, "LC_ALL": "C"},
    )


@pytest.mark.parametrize("cli,compose,fail,accepted", [
    ("Docker version 27.3.1, build synthetic", "2.31.0", "", True),
    ("Docker version 28.0.1-rc.1, build test", "v2.34.0-desktop.1", "", True),
    ("Docker version 29.0.0", "5.0.0", "", True),
    ("", "2.31.0", "", False),
    ("  ", "2.31.0", "", False),
    ("Docker version unknown", "2.31.0", "", False),
    ("Docker version 27.3.1\nunavailable", "2.31.0", "", False),
    ("Docker version 27.3.1", "", "", False),
    ("Docker version 27.3.1", " \t", "", False),
    ("Docker version 27.3.1", "unavailable", "", False),
    ("Docker version 27.3.1", "2.31.0\n2.32.0", "", False),
    ("Docker version 27.3.1", "2.31.0", "cli", False),
    ("Docker version 27.3.1", "2.31.0", "compose", False),
    (r"Dock\000er version 27.3.1", "2.31.0", "", False),
    ("Docker version 27.3.1", r"2.3\x001.0", "", False),
])
def test_client_version_evidence(cli, compose, fail, accepted):
    result = invoke(
        """
        source "$1"
        fixture_cli=$2 fixture_compose=$3 fail=$4
        docker() {
            case "$*" in
                --version) printf '%b\\n' "$fixture_cli"; [[ $fail != cli ]] ;;
                "compose version --short") printf '%b\\n' "$fixture_compose"; [[ $fail != compose ]] ;;
                *) echo unexpected >&2; return 99 ;;
            esac
        }
        nt_client
        """, INSTALL, cli, compose, fail,
    )
    assert not result.stdout and not result.stderr
    assert (result.returncode == 0) is accepted


@pytest.mark.parametrize("case", [
    "match", "latest", "stable", "leading_zero", "wrong_tag", "wrong_arch",
    "renamed", "uppercase", "short_pin", "wrong_pin", "missing", "extra",
    "relative", "repeated_slash", "dot", "parent", "symlink", "ancestor",
    "hardlink", "directory", "fifo", "empty", "not_gzip", "too_large",
    "truncated", "appended", "recompressed", "hash_failure",
])
def test_archive_identity_only(tmp_path, case):
    import gzip

    tag = "v4.2.1-rc.3"
    name = "nt-v4-4.2.1-rc.3-online-linux-amd64.tar.gz"
    data = gzip.compress(b"synthetic profile" * 100, mtime=0)
    if case == "empty":
        data = b""
    elif case == "not_gzip":
        data = b"not a compressed archive" * 10
    elif case == "too_large":
        data += bytes(17 * 1024 * 1024 + 1 - len(data))
    pin = sha(data)
    if case == "truncated":
        data = data[:-1]
    elif case == "appended":
        data += b"\0"
    elif case == "recompressed":
        data = gzip.compress(gzip.decompress(data), compresslevel=1, mtime=0)
        assert sha(data) != pin
    directory = tmp_path / "input"
    directory.mkdir()
    archive = directory / {"wrong_arch": name.replace("amd64", "arm64"), "renamed": "other"}.get(case, name)
    if case == "directory":
        archive.mkdir()
    elif case == "fifo":
        os.mkfifo(archive)
    else:
        archive.write_bytes(data)
    if case == "hardlink":
        (tmp_path / "alias").hardlink_to(archive)
    if case == "symlink":
        alias = tmp_path / name
        alias.symlink_to(archive)
        archive = alias
    if case == "ancestor":
        alias = tmp_path / "alias"
        alias.symlink_to(directory)
        archive = alias / name
    tag = {
        "latest": "latest", "stable": "v4.2.1", "leading_zero": "v4.02.1-rc.3",
        "wrong_tag": "v4.2.1-rc.4",
    }.get(case, tag)
    pin = {"uppercase": pin.upper(), "short_pin": pin[:-1], "wrong_pin": "1" * 64}.get(case, pin)
    path = {
        "relative": os.path.relpath(archive), "repeated_slash": f"{directory}//{name}",
        "dot": f"{directory}/./{name}", "parent": f"{directory}/../input/{name}",
    }.get(case, str(archive))
    args = ["--archive-identity-only", tag, pin, path]
    if case == "extra":
        args.append("unexpected")
    if case == "missing":
        args.pop()
    if case == "hash_failure":
        result = invoke(
            'source "$1"; shift; sha256sum() { command sha256sum; return 1; }; nt_preflight "$@"',
            INSTALL, *args,
        )
    else:
        result = invoke('bash -p "$@"', INSTALL, *args)
    if case == "match":
        assert result.returncode == 0 and not result.stderr
        assert result.stdout == "ARCHIVE_MATCH installed=false release_eligible=false\n"
    else:
        assert result.returncode == 2 and not result.stdout
        assert result.stderr == "PREFLIGHT_DENIED ARCHIVE\n"


def test_no_install_by_default():
    assert INSTALL.is_file(), "source-free preflight missing"
    result = invoke('bash "$1"', INSTALL)
    assert result.returncode == 2 and not result.stdout


def test_source_free_public_vector(tmp_path):
    assert INSTALL.is_file(), "source-free preflight missing"
    message = tmp_path / "vector"
    message.write_bytes(b"r")
    signature, public = tmp_path / "signature", tmp_path / "public"
    signature.write_bytes(SIGNATURE)
    public.write_bytes(PUBLIC)
    script = 'source "$1"; nt_verify_signature "$2" "$3" "$4" "$5"'
    args = (INSTALL, message, signature, public)
    assert invoke(script, *args, sha(PUBLIC)).returncode == 0
    assert invoke(script, *args, "0" * 64).returncode != 0
    message.write_bytes(b"R")
    assert invoke(script, *args, sha(PUBLIC)).returncode != 0


@pytest.mark.parametrize(
    "case,reason",
    [
        ("ok", None),
        ("bad-signature", "SIGNATURE"),
        ("bad-pin", "MANIFEST"),
        ("bad-tag", "TAG"),
        ("malformed", "MANIFEST"),
        ("duplicate", "MANIFEST"),
        ("os", "HOST"),
        ("architecture", "HOST"),
        ("wrong-host", "HOST"),
        ("disk", "SPACE"),
        ("larger", "SPACE"),
        ("bad-space", "SPACE"),
        ("missing-compose", "CLIENT"),
        ("empty-docker-version", "CLIENT"),
        ("empty-compose-version", "CLIENT"),
        ("nul-docker", "CLIENT"), ("nul-compose", "CLIENT"),
        ("error-docker", "CLIENT"), ("error-compose", "CLIENT"),
        ("enabled", "PROFILE"),
        ("adoption", "PROFILE"),
        ("missing", "PAYLOAD"),
        ("extra", "PAYLOAD"),
        ("wrong-hash", "PAYLOAD"),
        ("symlink", "PAYLOAD"),
        ("traversal", "PROFILE"),
        ("config", "CONFIG"),
        ("mutable-image", "PROFILE"),
        ("omitted-wheel", "PROFILE"),
        ("omitted-image", "PROFILE"),
        ("declared-extra", "PROFILE"),
        ("architecture-digest", "PROFILE"),
        ("patch-identity", "PROFILE"),
        ("signed-enabled", "PROFILE"),
        ("no-adoption", "CONFIG"),
        ("compose-substitution", "CONFIG"),
        ("untrusted-template", "CONFIG"),
        ("conflicting", "CONFIG"),
        ("duplicate-adoption", "CONFIG"),
        ("null-sources", "CONFIG"),
        ("os-failure", "HOST"),
        ("arch-failure", "HOST"),
        ("hash-failure", "PAYLOAD"),
        ("stat-failure", "PAYLOAD"),
        ("same-snapshot", None),
    ],
)
def test_preflight_only(tmp_path, case, reason):
    assert INSTALL.is_file()
    # Only a copy of the trusted preflight is available to the shell.
    trusted = tmp_path / "trusted"
    trusted.write_bytes(INSTALL.read_bytes())
    payload = tmp_path / "payload"
    payload.mkdir()
    data = FIXTURES["sample"](payload)
    if case == "larger":
        data["host"]["minimum_free_bytes"] = 60_000_000_000
    if case == "wrong-host":
        data["host"]["os"] = "unsupported"
    if case == "enabled":
        data["strategies"] = ["enabled"]
    if case == "adoption":
        data["allow_downgrade"] = True
    if case == "mutable-image":
        data["images"]["runner"]["digest"] = "latest"
    if case == "traversal":
        data["files"]["../outside"] = "0" * 64
    if case == "missing":
        (payload / "installer").unlink()
    if case == "extra":
        (payload / "unlisted").write_bytes(b"untrusted")
    if case == "wrong-hash":
        (payload / "installer").write_bytes(b"wrong")
    if case == "symlink":
        (payload / "installer").unlink()
        (payload / "installer").symlink_to("toolchain.json")
        data["files"]["installer"] = data["files"]["toolchain.json"]
    if case == "config":
        config = payload / "synthetic-config.json"
        config.write_bytes(b'{"desired_state":"RUNNING"}')
        data["files"][config.name] = sha(config.read_bytes())
    if case.startswith("omitted-"):
        suffix = ".whl" if case == "omitted-wheel" else ".index.json"
        item = next(payload.glob("*" + suffix))
        del data["files"][item.name]
        item.unlink()
    if case == "declared-extra":
        (payload / "unlisted").write_bytes(b"untrusted")
        data["files"]["unlisted"] = sha(b"untrusted")
    if case == "architecture-digest":
        del data["images"]["runner"]["platforms"]["linux/amd64"]
    if case == "patch-identity":
        data["core"]["patch_delta_sha256"] = "0" * 64
    if case == "signed-enabled":
        data["release_eligible"] = True
    if case == "no-adoption":
        document = payload / "migration-compatibility.json"
        document.write_bytes(b'{"allowed_adoption_states":["fresh"]}')
        data["files"][document.name] = sha(document.read_bytes())
    if case == "compose-substitution":
        document = payload / "compose.pinned.yml"
        document.write_bytes(
            document.read_bytes().replace(b"@sha256:", b":latest@sha256:")
        )
        data["files"][document.name] = sha(document.read_bytes())
    if case in {"conflicting", "duplicate-adoption", "null-sources"}:
        document = payload / "migration-compatibility.json"
        raw = document.read_bytes()
        if case == "conflicting":
            raw = b'{"allowed_adoption_states":["fresh"]}\n' + raw
        elif case == "duplicate-adoption":
            raw = b'{"allowed_adoption_states":["fresh"],' + raw[1:]
        else:
            import json

            raw = canonical_json_bytes({**json.loads(raw), "sources": [None]})
        document.write_bytes(raw)
        data["files"][document.name] = sha(raw)
    if case == "untrusted-template":
        for name in ("compose.release.yml", "compose.pinned.yml"):
            document = payload / name
            changed = document.read_bytes().replace(
                b"--desired-state=DISABLED", b"--desired-state=RUNNING"
            )
            document.write_bytes(changed)
            data["files"][name] = sha(changed)
    raw = canonical_json_bytes(data)
    if case == "duplicate":
        raw = b'{"scope":"other",' + raw[1:]
    if case == "malformed":
        raw = b"{not json}"
    path = tmp_path / "manifest"
    path.write_bytes(raw)
    tag = "v4.0.0-rc.2" if case == "bad-tag" else "v4.0.0-rc.1"
    pin = "0" * 64 if case == "bad-pin" else sha(raw)
    assert_preflight(
        tmp_path, trusted, case, reason, "--preflight-only", tag, path, pin,
        "signature", "public", sha(PUBLIC), payload,
    )


def assert_preflight(tmp_path, trusted, case, reason, *args):
    # Override narrow probes only in a private test shell, not via installer flags.
    script = """
        source "$1"
        scenario=$2
        shift 2
        if [[ $1 == --online-preflight-only ]]; then
            openssl() { [[ $scenario != bad-signature ]]; }
        else
            nt_verify_signature() { [[ $scenario != bad-signature ]]; }
        fi
        nt_os() { [[ $scenario != os ]] && echo ubuntu-24.04 || echo debian; }
        nt_arch() { [[ $scenario != architecture ]] && echo x86_64 || echo i686; }
        docker() {
            case "$scenario:$*" in
                "nul-docker:--version") printf 'Dock\\000er version 27.3.1\\n'; return ;;
                "nul-compose:compose version --short") printf '2.3\\0001.0\\n'; return ;;
                "error-docker:--version"|"error-compose:compose version --short")
                    echo diagnostic >&2; return 1 ;;
            esac
            case "$*" in
                --version) [[ $scenario == empty-docker-version ]] || echo "Docker version 27.3.1" ;;
                "compose version --short")
                    [[ $scenario != missing-compose ]] || return 1
                    [[ $scenario == empty-compose-version ]] || echo "2.31.0"
                    ;;
                *) echo unexpected >&2; return 99 ;;
            esac
        }
        nt_available() {
            case $scenario in
                disk) echo 49999999999 ;;
                bad-space) echo 5e20 ;;
                *) echo 50000000000 ;;
            esac
        }
        if [[ $scenario == os-failure ]]; then nt_os() { echo ubuntu-24.04; return 1; }; fi
        if [[ $scenario == arch-failure ]]; then nt_arch() { echo x86_64; return 1; }; fi
        if [[ $scenario == same-snapshot ]]; then
            source_path=$3
            nt_verify_signature() { [[ $1 != "$source_path" ]] && cmp -s "$1" "$source_path"; }
        fi
        if [[ $scenario == stat-failure ]]; then stat() { return 1; }; fi
        if [[ $scenario == printf-* ]]; then
            row=0
            printf() {
                if [[ $1 == '%s  '* ]]; then
                    ((++row))
                    if [[ $1 == *release-manifest.sig* ]]; then
                        [[ $scenario != printf-before ]] || return 1
                        [[ $scenario != printf-skip ]] || return 0
                    fi
                    builtin printf "$@" || return 1
                    [[ $scenario != "printf-after-$row" ]]
                else
                    builtin printf "$@"
                fi
            }
        fi
        if [[ $scenario == hash-failure ]]; then
            sha256sum() {
                local current
                current=$(readlink /proc/self/fd/0)
                command sha256sum
                [[ $current != */synthetic-config.json ]]
            }
        fi
        nt_preflight "$@"
    """

    def snapshot():
        return {p: sha(p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()}

    before = snapshot()
    result = invoke(script, trusted, case, *args)
    assert before == snapshot()
    if reason:
        assert result.returncode == 2 and not result.stdout
        assert result.stderr == f"PREFLIGHT_DENIED {reason}\n"
    else:
        assert result.returncode == 0 and not result.stderr
        assert (
            result.stdout == "PREFLIGHT_ONLY installed=false release_eligible=false\n"
        )


@pytest.mark.parametrize(
    "count,expected", [(1, False), (3, False), (4, True), (5, False)]
)
def test_disk_probe_coverage(count, expected):
    script = """
        source "$1"
        df() {
            echo Avail
            for ((n=0; n<rows; n++)); do echo 55000000000; done
        }
        rows=$2
        nt_available
    """
    result = invoke(script, INSTALL, str(count))
    assert (result.returncode == 0) == expected


@pytest.mark.parametrize("case,reason", [
    ("ok", None), ("limit", None),
    ("bad-signature", "SIGNATURE"), ("bad-pin", "MANIFEST"), ("bad-tag", "TAG"),
    ("bad-fingerprint", "SIGNATURE"), ("wrong-key", "SIGNATURE"),
    ("bundled-trust", "SIGNATURE"), ("short-sig", "SIGNATURE"),
    ("architecture", "HOST"), ("disk", "SPACE"), ("enabled", "PROFILE"),
    ("empty-docker-version", "CLIENT"), ("empty-compose-version", "CLIENT"),
    ("nul-docker", "CLIENT"), ("nul-compose", "CLIENT"),
    ("error-docker", "CLIENT"), ("error-compose", "CLIENT"),
    ("missing-wheel-entry", "PROFILE"), ("config", "CONFIG"),
    ("compose", "CONFIG"), ("installer", "INSTALLER"), ("sbom", "PAYLOAD"),
    ("shared-installer", "INSTALLER"),
    ("missing", "STAGE"), ("source", "STAGE"), ("hidden", "STAGE"),
    ("nested", "STAGE"), ("extra-dir", "STAGE"), ("link", "STAGE"),
    ("payload-link", "STAGE"), ("stage-link", "STAGE"), ("sums-link", "STAGE"),
    ("alias-dot", "STAGE"), ("alias-parent", "STAGE"), ("alias-stage", "STAGE"),
    ("alias-key", "SIGNATURE"), ("alias-script", "INSTALLER"),
    ("alias-traversal", "STAGE"),
    ("oversized", "STAGE"), ("aggregate", "STAGE"),
    ("order", "CHECKSUMS"), ("path", "CHECKSUMS"), ("spaces", "CHECKSUMS"),
    ("newline", "CHECKSUMS"), ("stale", "CHECKSUMS"), ("duplicate", "CHECKSUMS"),
    ("printf-before", "CHECKSUMS"), ("printf-skip", "CHECKSUMS"),
    # Manifest, signature, public key, then all 18 payload rows.
    *((f"printf-after-{row}", "CHECKSUMS") for row in range(1, 22)),
])
def test_online_preflight_only(tmp_path, case, reason):
    trusted = tmp_path / "trusted"
    trusted.write_bytes(INSTALL.read_bytes())
    full = tmp_path / "full"
    full.mkdir()
    data = FIXTURES["sample"](full)
    stage = tmp_path / "staged files"
    payload = stage / "payload"
    payload.mkdir(parents=True)
    names = [
        "installer", "compose.release.yml", "compose.pinned.yml", "config.schema.json",
        "synthetic-config.json", "migration-compatibility.json", "release-notes.md",
        *(image + ".spdx.json" for image in data["images"]),
    ]
    for name in names:
        if case == "shared-installer" and name == "installer":
            (payload / name).hardlink_to(trusted)
        else:
            (payload / name).write_bytes((full / name).read_bytes())
    assert (payload / "installer").samefile(trusted) == (case == "shared-installer")
    if case in {"installer", "config", "compose", "limit", "oversized"}:
        name = {"installer": "installer", "config": "synthetic-config.json",
                "compose": "compose.pinned.yml"}.get(case, "release-notes.md")
        raw = b"x" * (1048576 + (case == "oversized"))
        (payload / name).write_bytes(raw)
        data["files"][name] = sha(raw)
    if case == "aggregate":
        for name in names:
            (payload / name).write_bytes(b"x" * 1048576)
    if case == "enabled":
        data["strategies"] = ["enabled"]
    if case == "missing-wheel-entry":
        del data["files"][next(p.name for p in full.glob("*.whl"))]
    if case == "sbom":
        (payload / "runner.spdx.json").write_bytes(b"altered")
    if case == "missing":
        (payload / "manager.spdx.json").unlink()
    if case == "source":
        (payload / "platform.tar").write_bytes(b"unlisted")
    if case == "hidden":
        (stage / ".env").write_bytes(b"unlisted")
    if case == "nested":
        (payload / "..extra").write_bytes(b"unlisted")
    if case == "extra-dir":
        (stage / "other").mkdir()

    raw = canonical_json_bytes(data)
    (stage / "release-manifest.json").write_bytes(raw)
    (stage / "release-manifest.sig").write_bytes(SIGNATURE[:63] if case == "short-sig" else SIGNATURE)
    bundled = stage / "release-verification.pub"
    bundled.write_bytes(b"x" * 32 if case == "wrong-key" else PUBLIC)
    public = tmp_path / "trusted.pub"
    public.write_bytes(PUBLIC)
    if case == "bundled-trust":
        public = bundled
    sums = stage / "SHA256SUMS"
    lines = [
        f"{sha(p.read_bytes())}  {p.relative_to(stage)}\n".encode("ascii")
        for p in sorted(stage.rglob("*")) if p.is_file()
    ]
    content = b"".join(lines)
    if case in {"printf-before", "printf-skip"}:
        content = content.replace(f"{sha(SIGNATURE)}  release-manifest.sig\n".encode(), b"")
        assert len(content.splitlines()) == 20
    sums.write_bytes({
        "order": b"".join(reversed(lines)), "path": content + b"0" * 64 + b"  ../outside\n",
        "spaces": content.replace(b"  ", b" ", 1), "newline": content[:-1],
        "stale": content.replace(sha(SIGNATURE).encode(), b"0" * 64),
        "duplicate": content + lines[-1],
    }.get(case, content))
    if case in {"link", "payload-link", "stage-link", "sums-link"}:
        path = {"link": payload / "installer", "payload-link": payload,
                "stage-link": stage, "sums-link": sums}[case]
        original = path.rename(tmp_path / "original")
        path.symlink_to(original)
    if case in {"alias-dot", "alias-parent"}:
        link = tmp_path / "stage-link"
        link.symlink_to(stage)
        stage = str(link) + ("/." if case == "alias-dot" else "/payload/..")
    if case == "alias-traversal":
        stage = str(stage) + "/payload/.."
    if case in {"alias-stage", "alias-key", "alias-script"}:
        parent = tmp_path / "original"
        parent.mkdir()
        link = tmp_path / "alias"
        link.symlink_to(parent)
        if case == "alias-stage":
            stage = link / stage.rename(parent / stage.name).name
        elif case == "alias-key":
            public = link / public.rename(parent / public.name).name
        else:
            trusted = link / trusted.rename(parent / trusted.name).name
    assert_preflight(
        tmp_path, trusted, case, reason, "--online-preflight-only",
        "v4.0.0-rc.2" if case == "bad-tag" else "v4.0.0-rc.1",
        "0" * 64 if case == "bad-pin" else sha(raw), public,
        "0" * 64 if case == "bad-fingerprint" else sha(PUBLIC), stage,
    )
