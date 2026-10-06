"""Regression coverage for bounded Redis AOF tail recovery."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

import pytest


ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "ops" / "redis" / "redis-safe-start.sh"
COMPOSE = ROOT / "docker-compose.yml"
REDIS_IMAGE = (
    "redis:7-alpine@sha256:"
    "7aec734b2bb298a1d769fd8729f13b8514a41bf90fcdd1f38ec52267fbaa8ee6"
)


def _docker() -> str:
    executable = shutil.which("docker")
    if executable is None:
        pytest.skip("docker is required for Redis AOF recovery integration coverage")
    return executable


def _synthetic_multipart_aof(data_dir: Path, corrupt_tail: bytes) -> tuple[Path, bytes]:
    append_dir = data_dir / "appendonlydir"
    append_dir.mkdir(parents=True)
    valid = (
        b"*3\r\n$3\r\nSET\r\n"
        b"$8\r\nsentinel\r\n"
        b"$9\r\nrecovered\r\n"
    )
    incr = append_dir / "appendonly.aof.1.incr.aof"
    incr.write_bytes(valid + corrupt_tail)
    (append_dir / "appendonly.aof.manifest").write_text(
        "file appendonly.aof.1.incr.aof seq 1 type i\n",
        encoding="utf-8",
    )
    return incr, valid


def _run_guard(data_dir: Path, max_repair_bytes: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            _docker(),
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "-e",
            f"REDIS_AOF_AUTO_REPAIR_MAX_BYTES={max_repair_bytes}",
            "-e",
            "REDIS_AOF_FAILURE_MODE=exit",
            "-v",
            f"{data_dir}:/data:rw",
            "-v",
            f"{GUARD}:/usr/local/bin/nt-v3-redis-safe-start:ro",
            REDIS_IMAGE,
            "/usr/local/bin/nt-v3-redis-safe-start",
            "/bin/true",
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def test_compose_bounds_restarts_and_runs_aof_guard() -> None:
    compose = COMPOSE.read_text(encoding="utf-8")
    redis_section = compose.split("  redis:\n", 1)[1].split("\n  postgres:\n", 1)[0]
    assert "restart: unless-stopped" in redis_section
    assert "stop_grace_period: 60s" in redis_section
    assert "./ops/redis/redis-safe-start.sh:/usr/local/bin/nt-v3-redis-safe-start:ro" in redis_section
    assert 'entrypoint: ["/usr/local/bin/nt-v3-redis-safe-start"]' in redis_section
    assert 'REDIS_AOF_FAILURE_MODE: "hold"' in redis_section
    assert "--aof-load-truncated" in redis_section


@pytest.mark.parametrize(
    "corrupt_tail",
    [
        pytest.param(b"*3\r\n$3\r\nSET\r\n$6\r\nbroken", id="truncated-resp"),
        pytest.param(b"not-resp-at-all", id="format-error"),
    ],
)
def test_guard_repairs_only_small_invalid_tail_after_preserving_copy(
    tmp_path: Path,
    corrupt_tail: bytes,
) -> None:
    assert GUARD.is_file(), "the Redis AOF startup guard must be installed"
    incr, valid = _synthetic_multipart_aof(tmp_path, corrupt_tail)
    original = incr.read_bytes()

    result = _run_guard(tmp_path, max_repair_bytes=1024)

    assert result.returncode == 0, result.stdout + result.stderr
    assert incr.read_bytes() == valid
    recovery_dirs = [path for path in (tmp_path / "aof-recovery").iterdir() if path.is_dir()]
    assert len(recovery_dirs) == 1
    preserved = recovery_dirs[0] / "appendonly.aof.1.incr.aof"
    assert preserved.read_bytes() == original
    checksums = (recovery_dirs[0] / "SHA256SUMS").read_text(encoding="utf-8")
    assert hashlib.sha256(original).hexdigest() in checksums
    assert f"repaired_bytes={len(corrupt_tail)}" in result.stdout


def test_guard_refuses_oversized_tail_without_mutating_aof(tmp_path: Path) -> None:
    assert GUARD.is_file(), "the Redis AOF startup guard must be installed"
    incr, _ = _synthetic_multipart_aof(tmp_path, b"x" * 512)
    original_digest = hashlib.sha256(incr.read_bytes()).hexdigest()

    result = _run_guard(tmp_path, max_repair_bytes=128)

    assert result.returncode != 0
    assert hashlib.sha256(incr.read_bytes()).hexdigest() == original_digest
    assert "refusing automatic repair" in (result.stdout + result.stderr).lower()


def test_guard_holds_unhealthy_process_instead_of_crash_looping(tmp_path: Path) -> None:
    assert GUARD.is_file(), "the Redis AOF startup guard must be installed"
    _synthetic_multipart_aof(tmp_path, b"x" * 512)
    name = f"nt-v3-redis-aof-hold-{uuid.uuid4().hex[:12]}"
    run = subprocess.run(
        [
            _docker(),
            "run",
            "-d",
            "--name",
            name,
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "-e",
            "REDIS_AOF_AUTO_REPAIR_MAX_BYTES=128",
            "-e",
            "REDIS_AOF_FAILURE_MODE=hold",
            "-v",
            f"{tmp_path}:/data:rw",
            "-v",
            f"{GUARD}:/usr/local/bin/nt-v3-redis-safe-start:ro",
            REDIS_IMAGE,
            "/usr/local/bin/nt-v3-redis-safe-start",
            "/bin/true",
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    try:
        time.sleep(1)
        status = subprocess.run(
            [_docker(), "inspect", name, "--format", "{{.State.Status}}"],
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
        )
        assert status.stdout.strip() == "running"
        logs = subprocess.run(
            [_docker(), "logs", name],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert "holding container unhealthy for operator recovery" in (
            logs.stdout + logs.stderr
        ).lower()
    finally:
        subprocess.run(
            [_docker(), "rm", "-f", name],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
