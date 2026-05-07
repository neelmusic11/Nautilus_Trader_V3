from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
SCHEDULER_DOCKERFILE = REPO_ROOT / "postgres" / "scheduler" / "Dockerfile"
SCHEDULER_ENTRYPOINT = REPO_ROOT / "postgres" / "scheduler" / "entrypoint.sh"
SCHEDULER_CRONTAB = REPO_ROOT / "postgres" / "scheduler" / "crontab"
VALIDATOR = REPO_ROOT / "scripts" / "validate-scheduler-crontab.sh"
COLD_ARCHIVE = REPO_ROOT / "scripts" / "cold-archive.sh"


def test_scheduler_crontab_is_not_mounted_directly_into_busybox_spool():
    text = COMPOSE.read_text()

    assert "./postgres/scheduler/crontab:/etc/crontabs/root" not in text
    assert (
        "./postgres/scheduler/crontab:/opt/nt-v3/postgres/scheduler/crontab:ro"
        in text
    )


def test_scheduler_entrypoint_installs_root_owned_runtime_crontab():
    dockerfile = SCHEDULER_DOCKERFILE.read_text()
    entrypoint = SCHEDULER_ENTRYPOINT.read_text()

    assert "ENTRYPOINT [\"/opt/scheduler-entrypoint.sh\"]" in dockerfile
    assert "cp \"$SOURCE\" \"$TARGET\"" in entrypoint
    assert "chown root:root \"$TARGET\"" in entrypoint
    assert "chmod 600 \"$TARGET\"" in entrypoint


def test_scheduler_healthcheck_exits_container_on_stale_heartbeat():
    text = COMPOSE.read_text()

    assert "kill -TERM 1" in text
    assert "stale crond heartbeat" in text


def test_scheduler_crontab_validator_checks_runtime_execution():
    text = VALIDATOR.read_text()

    assert "/mnt/scheduler-crontab:ro" in text
    assert "chown root:root /var/spool/cron/crontabs/root" in text
    assert "chmod 600 /var/spool/cron/crontabs/root" in text
    assert "scheduler-crontab-validator.alive" in text


def test_scheduler_crontab_commands_carry_required_network_env():
    text = SCHEDULER_CRONTAB.read_text()

    assert (
        "NUI_HOST=nt-v3-manager NUI_PORT=8095 /opt/scheduler-run.sh pg-backup-hourly"
        in text
    )
    assert (
        "DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375 /opt/scheduler-run.sh pgbackrest-full"
        in text
    )
    assert (
        "DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375 DISK_WATCH_MOUNT=/opt/nt-v3 /opt/scheduler-run.sh disk-watch"
        in text
    )


def test_cold_archive_fails_fast_on_non_writable_existing_archive_dirs():
    text = COLD_ARCHIVE.read_text()

    assert "validate_existing_archive_dirs_writable" in text
    assert 'find "$COLD_ROOT" -type d -print' in text
    assert "cold-archive directory not writable as uid=" in text
    assert "existing cold-archive directories are not writable" in text
    assert "exit 4" in text
