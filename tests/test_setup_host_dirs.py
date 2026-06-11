"""Regression gates for host bind-mount directory provisioning.

Plan context: `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`
LD-43/W1.T2 and FM-14 require read-only non-root containers to get
writable host log dirs from `setup-host-dirs.sh`, not from Docker's
auto-created bind-mount defaults.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_HOST_DIRS = REPO_ROOT / "scripts" / "setup-host-dirs.sh"
COMPOSE_YML = REPO_ROOT / "docker-compose.yml"


def test_setup_host_dirs_provisions_data_updater_logs_as_uid_1000() -> None:
    text = SETUP_HOST_DIRS.read_text(encoding="utf-8")

    assert "_create_owned ./logs/binance-data-updater" in text
    assert '_create_owned ./logs/binance-data-updater "$MGR_UID" "$MGR_GID" 755' in text
    assert "LD-43 / W1.T2 / FM-14" in text


def test_setup_host_dirs_provisions_redis_data_dir() -> None:
    # RC-006 sibling: redis runs as 1000:1000 and writes ./data/redis.
    text = SETUP_HOST_DIRS.read_text(encoding="utf-8")
    assert '_create_owned ./data/redis' in text
    assert re.search(r'_create_owned ./data/redis\s+"\$MGR_UID" "\$MGR_GID"', text)


# --- cross-check the SCRIPT against the actual compose mount sources -------
# The prior gate was source-only (string-match the line). It could not catch
# a non-root writer whose host bind-mount is NOT provisioned, nor a mount
# path that drifts from what the script creates. These tests parse
# docker-compose.yml and assert every non-root service that writes a host
# bind-mount has that exact host path provisioned in setup-host-dirs.sh.

_NONROOT_HOST_WRITERS = {
    # service name : host path it bind-mounts and must write
    "binance-data-updater": "./logs/binance-data-updater",
    "redis": "./data/redis",
    # backup-scheduler runs crond as root but su-execs jobs to UID 1000
    # before writing ./logs/backups — the su-exec drop is invisible to a
    # `user:`-based scan, which is why the compose-derived guard below exists.
    "backup-scheduler": "./logs/backups",
}


def _compose_text() -> str:
    return COMPOSE_YML.read_text(encoding="utf-8")


@pytest.mark.parametrize("service,host_path", sorted(_NONROOT_HOST_WRITERS.items()))
def test_nonroot_writer_bind_mount_is_provisioned(service: str, host_path: str) -> None:
    """Each known non-root host-writer's bind-mount source is created+owned
    by setup-host-dirs.sh (FM-14 class guard).

    Catches the bug RC-006's sibling sweep found: a `user: "1000:1000"`
    service writing a host bind-mount that Docker would otherwise auto-create
    as root → permission-denied crash-loop on a fresh host.
    """
    compose = _compose_text()
    # The service must actually bind-mount this host path (sanity: keep the
    # map honest if compose changes).
    assert host_path in compose, (
        f"{service}: expected host bind-mount {host_path} not found in "
        f"docker-compose.yml — update _NONROOT_HOST_WRITERS if the mount moved"
    )
    setup = SETUP_HOST_DIRS.read_text(encoding="utf-8")
    assert f"_create_owned {host_path}" in setup, (
        f"{service} writes {host_path} as non-root but setup-host-dirs.sh does "
        f"not provision it → fresh-host FM-14 crash-loop. Add "
        f'`_create_owned {host_path} "$MGR_UID" "$MGR_GID" <mode>`.'
    )


# Host bind-mounts that are intentionally NOT provisioned by
# setup-host-dirs.sh (root-owned by design, or written by a root process
# that creates them itself). Adding a path here is a CONSCIOUS decision —
# the completeness guard forces that decision instead of letting a new
# host write-mount slip in unprovisioned (the FM-14 class). Keep empty
# unless a genuine root-only writer is added.
_ROOT_WRITER_OK: set[str] = set()

# Host bind-mount sources provisioned indirectly (via a shell variable in
# the script, so a literal `_create_owned ./path` match won't find them).
_PROVISIONED_VIA_VARIABLE: set[str] = {
    "./data/cold-archive",  # _create_owned "$COLD_ARCHIVE_PATH" (default ./data/cold-archive)
}

_HOST_MOUNT_RE = re.compile(r'^\s*-\s+(\./[^:\s]+):[^:\s]+(?::([a-z,]+))?\s*$', re.MULTILINE)


def _compose_host_rw_mounts() -> set[str]:
    """All `./<path>` host bind-mount sources in docker-compose.yml that are
    writable (not `:ro`). Strategy overlays live in strategies.d/ and are
    covered separately by test_log_dirs_match_strategies.py."""
    out: set[str] = set()
    for src, mode in _HOST_MOUNT_RE.findall(_compose_text()):
        if mode and "ro" in mode.split(","):
            continue
        out.add(src)
    return out


def test_every_compose_host_write_mount_is_classified() -> None:
    """Compose-derived completeness guard (RC-006 structural fix).

    Every writable `./` host bind-mount in docker-compose.yml must be either
    (a) provisioned in setup-host-dirs.sh (`_create_owned <path>` or via a
    known variable), or (b) explicitly listed in _ROOT_WRITER_OK. A new
    host write-mount added to compose without doing one of those FAILS here —
    so the FM-14 class can't silently regrow. This is drift-proof where the
    hand-maintained _NONROOT_HOST_WRITERS map (which missed backup-scheduler's
    su-exec writer) was not.
    """
    setup = SETUP_HOST_DIRS.read_text(encoding="utf-8")
    unclassified: list[str] = []
    for src in sorted(_compose_host_rw_mounts()):
        if f"_create_owned {src}" in setup:
            continue
        if src in _PROVISIONED_VIA_VARIABLE or src in _ROOT_WRITER_OK:
            continue
        unclassified.append(src)
    assert not unclassified, (
        "compose host write-mounts neither provisioned in setup-host-dirs.sh "
        f"nor classified root-OK: {unclassified}. Each is a potential fresh-host "
        "FM-14 crash-loop — add `_create_owned <path>` or justify in "
        "_ROOT_WRITER_OK."
    )
