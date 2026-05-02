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

FROM alpine:3.20

# Package rationale (kept minimal):
#   docker-cli  → `docker exec` to nt-v3-postgres via backup-socket-proxy
#   bash        → pg-backup.sh + pgbackrest-diff-with-escalation.sh shebang
#   curl        → pg-backup.sh hits manager API
#   python3     → pgbackrest-diff-with-escalation.sh JSON parsing
#   coreutils   → GNU date for `date -d 'N days ago'` arithmetic
#   tzdata      → ENV TZ=UTC needs zone files
#   util-linux  → `flock -n` (busybox flock lacks reliable -n behaviour)
#   su-exec     → drop privilege to UID 1000:1000 in scheduler-run.sh
#   logrotate   → weekly log rotation inside this same container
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
    && mkdir -p /opt/nt-v3/logs/backups /var/spool/cron \
    && chown -R 1000:1000 /opt/nt-v3/logs

ENV TZ=UTC

# scheduler-run.sh is the shared job wrapper (job-locking + privilege-drop +
# structured logging). Cron lines call it instead of invoking commands
# directly so locking and logging are uniform across all schedules.
COPY scheduler-run.sh /opt/scheduler-run.sh
RUN chmod 755 /opt/scheduler-run.sh

# Crontab and logrotate.conf are bind-mounted at runtime (see
# docker-compose.yml) so schedule edits don't require image rebuilds.

# crond -f runs in foreground; -l 5 = log notice and above (skips noisy
# "cron job started" lines but keeps "cron job exited" and parse errors);
# -L /dev/stdout routes log output to stdout for `docker logs` capture.
CMD ["crond", "-f", "-l", "5", "-L", "/dev/stdout"]
