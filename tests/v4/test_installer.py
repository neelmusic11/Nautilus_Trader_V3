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
    # Override narrow probes only in a private test shell, not via installer flags.
    script = """
        source "$1"
        scenario=$2
        shift 2
        nt_verify_signature() { [[ $scenario != bad-signature ]]; }
        nt_os() { [[ $scenario != os ]] && echo ubuntu-24.04 || echo debian; }
        nt_arch() { [[ $scenario != architecture ]] && echo x86_64 || echo i686; }
        nt_client() { [[ $scenario != missing-compose ]]; }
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
    result = invoke(
        script,
        trusted,
        case,
        "--preflight-only",
        tag,
        path,
        pin,
        "signature",
        "public",
        sha(PUBLIC),
        payload,
    )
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
