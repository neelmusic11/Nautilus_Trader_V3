# nt-v3-backup-scheduler — owns ALL NT-V3 scheduled work.
#
# WS-1 Stage 3g v2.6: replaces host systemd timers AND host crontab entries.
# All schedules (pgBackRest full + diff with auto-escalate, pg_dump tiers,
# disk-watch, backup-freshness probe, logrotate) run from a single
# crontab inside this container.
#
# Crond runs as root (PID 1) so it can su-exec each job to UID 1000:1000
# via the shared scheduler-run.sh wrapper — keeps host bind-mount files
# operator-owned, not root-owned.
#
# Container is on `backup-net` (private, internal-only, with the dedicated
# `nt-v3-backup-socket-proxy`) AND `nautilus-net` (for pg-backup.sh →
# manager API). See docs/STORAGE_TIERING.md §Layer 2 for the full
# architecture diagram and trust-boundary rationale.

FROM alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc

# Package rationale (kept minimal):
#   docker-cli         → `docker exec` to nt-v3-postgres via backup-socket-proxy
#   bash               → pg-backup.sh + cold-archive.sh + diff-escalate shebang
#   curl               → pg-backup.sh + cold-archive.sh auth-fail Telegram alert
#   python3            → pgbackrest-diff-with-escalation.sh JSON parsing
#   coreutils          → GNU date for `date -d 'N days ago'` arithmetic
#   tzdata             → ENV TZ=UTC needs zone files
#   util-linux         → `flock -n --conflict-exit-code 99` (busybox flock lacks both)
#   su-exec            → drop privilege to UID 1000:1000 in scheduler-run.sh
#   logrotate          → weekly log rotation inside this same container
#   postgresql16-client → cold-archive.sh psql COPY + cold_archive_log UPSERT (Stage 4 v3)
#   zstd               → cold-archive.sh `zstd -19 --long=24` compression (Stage 4 v3)
#   jq                 → cold-archive.sh _archive_manifest.json atomic update (Stage 4 v3)
RUN apk add --no-cache \
        docker-cli \
        bash \
        curl \
        python3 \
        coreutils \
        tzdata \
        util-linux \
        su-exec \
        logrotate \
        postgresql16-client \
        zstd \
        jq \
    && mkdir -p /opt/nt-v3/logs/backups /opt/nt-v3/postgres/scheduler /var/spool/cron \
    && chown -R 1000:1000 /opt/nt-v3/logs

# audit-3 F-SEC-2: alpine doesn't auto-create UID 1000 in /etc/passwd. Without
# an entry, su-exec 1000:1000 still drops privilege correctly, but `~`
# expansion is unreliable and a few PG client edge-cases (psql lookup
# of HOME for .psqlrc) misbehave. We don't depend on HOME (P-8 uses
# explicit PGPASSFILE), but having the user defined keeps logs and
# `id` output sane.
RUN adduser -D -u 1000 -g "" -h /opt/nt-v3 -s /sbin/nologin nt-runner

ENV TZ=UTC

# scheduler-run.sh is the shared job wrapper (job-locking + privilege-drop +
# structured logging). Cron lines call it instead of invoking commands
# directly so locking and logging are uniform across all schedules.
COPY entrypoint.sh /opt/scheduler-entrypoint.sh
COPY scheduler-run.sh /opt/scheduler-run.sh
RUN chmod 755 /opt/scheduler-entrypoint.sh /opt/scheduler-run.sh

# The source crontab and logrotate.conf are bind-mounted at runtime (see
# docker-compose.yml) so schedule edits don't require image rebuilds. The
# entrypoint copies the source crontab into BusyBox's spool as root:root 0600;
# crond silently ignores the host bind-mounted operator-owned file otherwise.

# crond -f runs in foreground; -l 8 keeps normal stdout quiet. Per-job output
# is captured by scheduler-run.sh logs, and crontab parsing/execution is
# covered by scripts/validate-scheduler-crontab.sh plus the health heartbeat.
# -L /dev/stdout routes log output to stdout for `docker logs` capture.
ENTRYPOINT ["/opt/scheduler-entrypoint.sh"]
CMD ["crond", "-f", "-l", "8", "-L", "/dev/stdout"]
