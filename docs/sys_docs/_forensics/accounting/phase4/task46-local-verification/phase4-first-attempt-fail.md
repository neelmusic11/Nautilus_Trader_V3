# Accounting release evidence — phase4

- NT-V3 commit: `0cc25df3c09706ef8dc39ac6a21017c5a33afefb`
- Strategies initial reference commit: `ce0fbe1493e8d48c902c8fb8a63047376f696900` (not yet tested)
- UTC run time: `2026-11-18T15:38:40Z`
- Exact command: `bash scripts/test-accounting-release.sh phase4`
- Build input tree SHA-256: `f30ad77d15bd9abc3099a2e515731b035b941350ac2dcbc1f82e09643fb13c9f`
- Runner build mode: `NT_CORE_BUILD_MODE=release-wheel`
- Phase 4 Task 4.1 immutable reservation lane: `COLLECTED`
- Phase 4 Task 4.2 fixed capital/reservations: `COLLECTED`
- Phase 4 Task 4.3P lease validation interface: `COLLECTED`
- Phase 4 Task 4.3A reservation SDK: `COLLECTED`
- Phase 4 Task 4.3B compiled Binance fence: `COLLECTED`
- Phase 4 Task 4.3C wheel/image proof: `COLLECTED`
- Phase 4 Task 4.4 entry/lifecycle/release integration: `COLLECTED`
- Phase 4 Task 4.5 manager/NUI/Telegram controls: `COLLECTED`
- Phase 4 Task 4.6 exact-head release artifacts: `COLLECTED`

## Output

```text

== phase4-settings ==
  python3 -m pytest -q tests/test_sdk_settings.py tests/accounting/test_release_lane.py 
........................................................................ [ 52%]
.................................................................        [100%]
137 passed in 14.31s

== phase4-compose ==
  docker compose config 
name: nt-v3
services:
  accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-futures-usdt
      ACCOUNTING_POOL_KIND: futures
      ACCOUNTING_SPOT_MARKETS: ""
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  backup-scheduler:
    restart: unless-stopped
    container_name: nt-v3-backup-scheduler
    environment:
      DISK_WATCH_MOUNT: /opt/nt-v3
      DOCKER_HOST: tcp://nt-v3-backup-socket-proxy:2375
      TZ: UTC
    image: nt-v3-backup-scheduler:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      backup-net: null
      nautilus-net: null
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/crontab
        target: /opt/nt-v3/postgres/scheduler/crontab
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/logrotate.conf
        target: /etc/logrotate.conf
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/scripts
        target: /opt/nt-v3/scripts
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
        target: /opt/nt-v3/secrets/nautilus_ui_password.secret
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/.pgpass.cold-archive
        target: /opt/nt-v3/secrets/.pgpass.cold-archive
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /opt/nt-v3/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/backups
        target: /opt/nt-v3/logs/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /opt/nt-v3/postgres/init
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/cold-archive
        target: /opt/nt-v3/cold-archive
        bind: {}
    working_dir: /opt/nt-v3
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler
      dockerfile: Dockerfile
    depends_on:
      backup-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - find /tmp/crond.alive -mmin -10 | grep -q . || { echo 'stale crond heartbeat';
          kill -TERM 1; exit 1; }
      timeout: 5s
      interval: 1m0s
      retries: 3
      start_period: 5m0s
  backup-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-backup-socket-proxy
    environment:
      ALLOW_RESTARTS: "0"
      ALLOW_START: "0"
      ALLOW_STOP: "0"
      AUTH: "0"
      BUILD: "0"
      COMMIT: "0"
      CONFIGS: "0"
      CONTAINERS: "1"
      DISTRIBUTION: "0"
      EVENTS: "1"
      EXEC: "1"
      IMAGES: "0"
      INFO: "0"
      LOG_LEVEL: warning
      NETWORKS: "0"
      NODES: "0"
      PING: "1"
      PLUGINS: "0"
      POST: "1"
      SECRETS: "0"
      SERVICES: "0"
      SESSION: "0"
      SWARM: "0"
      SYSTEM: "0"
      TASKS: "0"
      VERSION: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      backup-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  binance-data-updater:
    restart: unless-stopped
    container_name: nt-v3-binance-data-updater
    cap_drop:
      - ALL
    environment:
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_marketdata_dsn
    image: nt-v3-binance-data-updater:latest
    logging:
      driver: json-file
      options:
        max-file: "5"
        max-size: 20m
    mem_limit: "1073741824"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: pg_marketdata_dsn
        target: /run/secrets/pg_marketdata_dsn
      - source: cmc_api_key
        target: /run/secrets/cmc_api_key
      - source: cg_api_key
        target: /run/secrets/cg_api_key
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=20m,mode=1777
      - /app/data:size=32m,mode=0755
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/binance-data-updater
        target: /app/logs
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/binance-data-updater
      dockerfile: Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
  docker-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-docker-socket-proxy
    environment:
      ALLOW_RESTARTS: "1"
      ALLOW_START: "1"
      ALLOW_STOP: "1"
      BUILD: "0"
      COMMIT: "0"
      CONTAINERS: "1"
      EVENTS: "1"
      EXEC: "0"
      IMAGES: "0"
      INFO: "1"
      NETWORKS: "0"
      POST: "1"
      SWARM: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      nautilus-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  health-monitor:
    restart: unless-stopped
    container_name: nt-v3-health-monitor
    cap_drop:
      - ALL
    environment:
      CHECK_INTERVAL_SECS: "30"
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      HEALTH_MONITOR_CONTAINERS: nt-v3-postgres,nt-v3-manager,nt-v3-accounting-coordinator,nt-v3-spot-accounting-coordinator,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-backup-scheduler
      POSTGRES_DSN_FILE: /run/secrets/pg_reader_dsn
      REDIS_MEM_CRIT_BYTES: "1932735283"
      REDIS_MEM_WARN_BYTES: "1610612736"
      TELEGRAM_BOT_TOKEN: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID: /run/secrets/telegram_chat_id
    image: nt-v3-health-monitor:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/health-monitor
      dockerfile: Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      manager:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python3 -c "import time,pathlib; f=pathlib.Path('/tmp/health_monitor_alive');
          assert f.exists() and (time.time()-float(f.read_text().strip()))<90" ||
          exit 1
      timeout: 10s
      interval: 1m0s
      retries: 3
      start_period: 30s
  instrument-provider:
    restart: unless-stopped
    container_name: nt-v3-instrument-provider
    environment:
      BINANCE_API_BASE: https://demo-fapi.binance.com
      BINANCE_SPOT_API_BASE: https://api.binance.com
      HTTP_TIMEOUT_S: "10"
      REFRESH_INTERVAL_S: "3600"
      SIDECAR_HEALTHCHECK_URL: https://instrument-provider:8765/health
      SIDECAR_SSL_CA_CERTS: /secrets/sidecar/sidecar_ca.crt
      SIDECAR_SSL_CERTFILE: /secrets/sidecar/sidecar_server.crt
      SIDECAR_SSL_KEYFILE: /secrets/sidecar/sidecar_server.key
    image: nt-v3-instrument-provider:latest
    labels:
      nautilus.component: instrument-provider
      nautilus.role: sidecar
    networks:
      nautilus-net: null
    read_only: true
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_ca.crt
        target: /secrets/sidecar/sidecar_ca.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.crt
        target: /secrets/sidecar/sidecar_server.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.key
        target: /secrets/sidecar/sidecar_server.key
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.crt
        target: /secrets/sidecar/sidecar_healthcheck.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.key
        target: /secrets/sidecar/sidecar_healthcheck.key
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/instrument_provider
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD
        - python
        - /app/healthcheck.py
      timeout: 10s
      interval: 30s
      retries: 3
      start_period: 10s
  manager:
    restart: unless-stopped
    container_name: nt-v3-manager
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MANAGER_DSN_FILE: /run/secrets/accounting_manager_dsn
      ACCOUNTING_MODE: 'off'
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      IDENTITY_REPAIR_MANAGER_DSN_FILE: /run/secrets/identity_repair_manager_dsn
      NAUTILUS_UI_HOST: 0.0.0.0
      NAUTILUS_UI_PASSWORD_FILE: /run/secrets/nautilus_ui_password
      NAUTILUS_UI_PORT: "8095"
      NAUTILUS_UI_SECRET_FILE: /run/secrets/nautilus_ui_secret
      NAUTILUS_UI_UPNL_SSE_HZ: "1"
      NAUTILUS_UI_UPNL_STREAM_ENABLED: "true"
      ORDER_RECONCILE_ACCOUNT_TYPE: futures
      ORDER_RECONCILE_CANCEL_ENABLED: "true"
      ORDER_RECONCILE_INTERVAL_SECS: "300"
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_dsn
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
      REDIS_REVOKE_DB: "1"
      RISK_TIMEZONE: ""
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_TOKEN_FILE: /run/secrets/telegram_bot_token
      TRADING_OPS_DSN_FILE: /run/secrets/trading_ops_dsn
    image: nt-v3-manager:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      nautilus-net: null
      strategy-net: null
    read_only: true
    secrets:
      - source: nautilus_ui_password
        target: /run/secrets/nautilus_ui_password
      - source: nautilus_ui_secret
        target: /run/secrets/nautilus_ui_secret
      - source: pg_dsn
        target: /run/secrets/pg_dsn
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: trading_ops_dsn
        target: /run/secrets/trading_ops_dsn
      - source: identity_repair_manager_dsn
        target: /run/secrets/identity_repair_manager_dsn
      - source: accounting_manager_dsn
        target: /run/secrets/accounting_manager_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs
        target: /app/logs
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/strategies.d
        target: /app/strategies.d
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: nui/manager/Dockerfile
      args:
        NTV3_BUILD_BRANCH: unknown
        NTV3_BUILD_COMMIT: unknown
        NTV3_BUILD_DATE: unknown
        NTV3_BUILD_SOURCE: local
    depends_on:
      postgres:
        condition: service_healthy
        required: true
      redis:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - curl
        - -sf
        - http://localhost:8095/api/v1/healthz
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 30s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 8095
        published: "8095"
        protocol: tcp
  postgres:
    restart: unless-stopped
    container_name: nt-v3-postgres
    command:
      - postgres
      - -c
      - wal_level=replica
      - -c
      - max_wal_senders=3
    environment:
      PGDATA: /var/lib/postgresql/data/pgdata
      POSTGRES_DB: nt_trading
      POSTGRES_PASSWORD_FILE: /run/secrets/pg_password
      POSTGRES_USER: nt_trading_ops
    image: nt-v3-postgres:16-pgbr
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    secrets:
      - source: pg_password
        target: /run/secrets/pg_password
    shm_size: "268435456"
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/postgres
        target: /var/lib/postgresql/data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /docker-entrypoint-initdb.d
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-repo
        target: /var/lib/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-spool
        target: /var/spool/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/pgbackrest
        target: /var/log/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/pgbackrest.conf
        target: /etc/pgbackrest/pgbackrest.conf
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD-SHELL
        - pg_isready -U nt_trading_ops -d nt_trading
      timeout: 5s
      interval: 10s
      retries: 5
      start_period: 20s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 5432
        published: "5433"
        protocol: tcp
  redis:
    deploy:
      resources:
        limits:
          cpus: 1
          memory: "1342177280"
    restart: unless-stopped
    container_name: nt-v3-redis
    cap_drop:
      - ALL
    command:
      - redis-server
      - --appendonly
      - 'yes'
      - --appendfsync
      - everysec
      - --aof-load-truncated
      - 'yes'
      - --aof-rewrite-incremental-fsync
      - 'yes'
      - --aof-use-rdb-preamble
      - 'yes'
      - --maxmemory
      - 2gb
      - --maxmemory-policy
      - noeviction
      - --save
      - ""
    entrypoint:
      - /usr/local/bin/nt-v3-redis-safe-start
    environment:
      REDIS_AOF_AUTO_REPAIR_MAX_BYTES: "1048576"
      REDIS_AOF_FAILURE_MODE: hold
    image: redis:7-alpine@sha256:7aec734b2bb298a1d769fd8729f13b8514a41bf90fcdd1f38ec52267fbaa8ee6
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    security_opt:
      - no-new-privileges:true
    stop_grace_period: 1m0s
    user: 1000:1000
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/redis
        target: /data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/redis/redis-safe-start.sh
        target: /usr/local/bin/nt-v3-redis-safe-start
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD
        - redis-cli
        - ping
      timeout: 3s
      interval: 10s
      retries: 5
      start_period: 5s
  spot-accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-spot-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-spot-usdt
      ACCOUNTING_POOL_KIND: spot
      ACCOUNTING_SPOT_MARKETS: BTCUSDT:BTC:USDT
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  telegram-relay:
    restart: unless-stopped
    container_name: nt-v3-telegram-relay
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_MODE: 'off'
      CAPITAL_RESERVATION_MODE: 'off'
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_reader_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_relay_dsn
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      TELEGRAM_BOT_TOKEN_FILE: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_CHAT_ID_WRITE_PATH: /relay_state/telegram_chat_id.secret
      TRADING_OPS_DSN_FILE: /run/secrets/pg_relay_dsn
    image: nt-v3-telegram-relay:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "268435456"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_relay_dsn
        target: /run/secrets/pg_relay_dsn
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/relay_state
        target: /relay_state
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/telegram-relay/Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
networks:
  backup-net:
    name: nt-v3-backup-net
    driver: bridge
    internal: true
  nautilus-net:
    name: nt-v3-nautilus-net
    driver: bridge
  strategy-net:
    name: strategy-net
    external: true
secrets:
  accounting_binance_api_key:
    name: nt-v3_accounting_binance_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_key.secret
  accounting_binance_api_secret:
    name: nt-v3_accounting_binance_api_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_secret.secret
  accounting_dsn:
    name: nt-v3_accounting_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_dsn.secret
  accounting_manager_dsn:
    name: nt-v3_accounting_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_manager_dsn.secret
  cg_api_key:
    name: nt-v3_cg_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cg_api_key.secret
  cmc_api_key:
    name: nt-v3_cmc_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cmc_api_key.secret
  identity_repair_manager_dsn:
    name: nt-v3_identity_repair_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/identity_repair_manager_dsn.secret
  nautilus_ui_password:
    name: nt-v3_nautilus_ui_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
  nautilus_ui_secret:
    name: nt-v3_nautilus_ui_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_secret.secret
  pg_dsn:
    name: nt-v3_pg_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_dsn.secret
  pg_marketdata_dsn:
    name: nt-v3_pg_marketdata_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_marketdata_dsn.secret
  pg_password:
    name: nt-v3_pg_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_password.secret
  pg_reader_dsn:
    name: nt-v3_pg_reader_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_reader_dsn.secret
  pg_relay_dsn:
    name: nt-v3_pg_relay_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_relay_dsn.secret
  telegram_bot_token:
    name: nt-v3_telegram_bot_token
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_bot_token.secret
  telegram_chat_id:
    name: nt-v3_telegram_chat_id
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_chat_id.secret
  trading_ops_dsn:
    name: nt-v3_trading_ops_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/trading_ops_dsn.secret

== phase4-compose-tracked-s11 ==
  env STRATEGIES_DIR=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration docker compose -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml config 
name: nt-v3
services:
  accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-futures-usdt
      ACCOUNTING_POOL_KIND: futures
      ACCOUNTING_SPOT_MARKETS: ""
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  backup-scheduler:
    restart: unless-stopped
    container_name: nt-v3-backup-scheduler
    environment:
      DISK_WATCH_MOUNT: /opt/nt-v3
      DOCKER_HOST: tcp://nt-v3-backup-socket-proxy:2375
      TZ: UTC
    image: nt-v3-backup-scheduler:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      backup-net: null
      nautilus-net: null
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/crontab
        target: /opt/nt-v3/postgres/scheduler/crontab
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/logrotate.conf
        target: /etc/logrotate.conf
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/scripts
        target: /opt/nt-v3/scripts
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
        target: /opt/nt-v3/secrets/nautilus_ui_password.secret
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/.pgpass.cold-archive
        target: /opt/nt-v3/secrets/.pgpass.cold-archive
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /opt/nt-v3/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/backups
        target: /opt/nt-v3/logs/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /opt/nt-v3/postgres/init
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/cold-archive
        target: /opt/nt-v3/cold-archive
        bind: {}
    working_dir: /opt/nt-v3
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler
      dockerfile: Dockerfile
    depends_on:
      backup-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - find /tmp/crond.alive -mmin -10 | grep -q . || { echo 'stale crond heartbeat';
          kill -TERM 1; exit 1; }
      timeout: 5s
      interval: 1m0s
      retries: 3
      start_period: 5m0s
  backup-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-backup-socket-proxy
    environment:
      ALLOW_RESTARTS: "0"
      ALLOW_START: "0"
      ALLOW_STOP: "0"
      AUTH: "0"
      BUILD: "0"
      COMMIT: "0"
      CONFIGS: "0"
      CONTAINERS: "1"
      DISTRIBUTION: "0"
      EVENTS: "1"
      EXEC: "1"
      IMAGES: "0"
      INFO: "0"
      LOG_LEVEL: warning
      NETWORKS: "0"
      NODES: "0"
      PING: "1"
      PLUGINS: "0"
      POST: "1"
      SECRETS: "0"
      SERVICES: "0"
      SESSION: "0"
      SWARM: "0"
      SYSTEM: "0"
      TASKS: "0"
      VERSION: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      backup-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  binance-data-updater:
    restart: unless-stopped
    container_name: nt-v3-binance-data-updater
    cap_drop:
      - ALL
    environment:
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_marketdata_dsn
    image: nt-v3-binance-data-updater:latest
    logging:
      driver: json-file
      options:
        max-file: "5"
        max-size: 20m
    mem_limit: "1073741824"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: pg_marketdata_dsn
        target: /run/secrets/pg_marketdata_dsn
      - source: cmc_api_key
        target: /run/secrets/cmc_api_key
      - source: cg_api_key
        target: /run/secrets/cg_api_key
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=20m,mode=1777
      - /app/data:size=32m,mode=0755
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/binance-data-updater
        target: /app/logs
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/binance-data-updater
      dockerfile: Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
  docker-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-docker-socket-proxy
    environment:
      ALLOW_RESTARTS: "1"
      ALLOW_START: "1"
      ALLOW_STOP: "1"
      BUILD: "0"
      COMMIT: "0"
      CONTAINERS: "1"
      EVENTS: "1"
      EXEC: "0"
      IMAGES: "0"
      INFO: "1"
      NETWORKS: "0"
      POST: "1"
      SWARM: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      nautilus-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  health-monitor:
    restart: unless-stopped
    container_name: nt-v3-health-monitor
    cap_drop:
      - ALL
    environment:
      CHECK_INTERVAL_SECS: "30"
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      HEALTH_MONITOR_CONTAINERS: nt-v3-postgres,nt-v3-manager,nt-v3-accounting-coordinator,nt-v3-spot-accounting-coordinator,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-backup-scheduler
      POSTGRES_DSN_FILE: /run/secrets/pg_reader_dsn
      REDIS_MEM_CRIT_BYTES: "1932735283"
      REDIS_MEM_WARN_BYTES: "1610612736"
      TELEGRAM_BOT_TOKEN: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID: /run/secrets/telegram_chat_id
    image: nt-v3-health-monitor:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/health-monitor
      dockerfile: Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      manager:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python3 -c "import time,pathlib; f=pathlib.Path('/tmp/health_monitor_alive');
          assert f.exists() and (time.time()-float(f.read_text().strip()))<90" ||
          exit 1
      timeout: 10s
      interval: 1m0s
      retries: 3
      start_period: 30s
  instrument-provider:
    restart: unless-stopped
    container_name: nt-v3-instrument-provider
    environment:
      BINANCE_API_BASE: https://demo-fapi.binance.com
      BINANCE_SPOT_API_BASE: https://api.binance.com
      HTTP_TIMEOUT_S: "10"
      REFRESH_INTERVAL_S: "3600"
      SIDECAR_HEALTHCHECK_URL: https://instrument-provider:8765/health
      SIDECAR_SSL_CA_CERTS: /secrets/sidecar/sidecar_ca.crt
      SIDECAR_SSL_CERTFILE: /secrets/sidecar/sidecar_server.crt
      SIDECAR_SSL_KEYFILE: /secrets/sidecar/sidecar_server.key
    image: nt-v3-instrument-provider:latest
    labels:
      nautilus.component: instrument-provider
      nautilus.role: sidecar
    networks:
      nautilus-net: null
    read_only: true
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_ca.crt
        target: /secrets/sidecar/sidecar_ca.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.crt
        target: /secrets/sidecar/sidecar_server.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.key
        target: /secrets/sidecar/sidecar_server.key
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.crt
        target: /secrets/sidecar/sidecar_healthcheck.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.key
        target: /secrets/sidecar/sidecar_healthcheck.key
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/instrument_provider
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD
        - python
        - /app/healthcheck.py
      timeout: 10s
      interval: 30s
      retries: 3
      start_period: 10s
  manager:
    restart: unless-stopped
    container_name: nt-v3-manager
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MANAGER_DSN_FILE: /run/secrets/accounting_manager_dsn
      ACCOUNTING_MODE: 'off'
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      IDENTITY_REPAIR_MANAGER_DSN_FILE: /run/secrets/identity_repair_manager_dsn
      NAUTILUS_UI_HOST: 0.0.0.0
      NAUTILUS_UI_PASSWORD_FILE: /run/secrets/nautilus_ui_password
      NAUTILUS_UI_PORT: "8095"
      NAUTILUS_UI_SECRET_FILE: /run/secrets/nautilus_ui_secret
      NAUTILUS_UI_UPNL_SSE_HZ: "1"
      NAUTILUS_UI_UPNL_STREAM_ENABLED: "true"
      ORDER_RECONCILE_ACCOUNT_TYPE: futures
      ORDER_RECONCILE_CANCEL_ENABLED: "true"
      ORDER_RECONCILE_INTERVAL_SECS: "300"
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_dsn
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
      REDIS_REVOKE_DB: "1"
      RISK_TIMEZONE: ""
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_TOKEN_FILE: /run/secrets/telegram_bot_token
      TRADING_OPS_DSN_FILE: /run/secrets/trading_ops_dsn
    image: nt-v3-manager:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      nautilus-net: null
      strategy-net: null
    read_only: true
    secrets:
      - source: nautilus_ui_password
        target: /run/secrets/nautilus_ui_password
      - source: nautilus_ui_secret
        target: /run/secrets/nautilus_ui_secret
      - source: pg_dsn
        target: /run/secrets/pg_dsn
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: trading_ops_dsn
        target: /run/secrets/trading_ops_dsn
      - source: identity_repair_manager_dsn
        target: /run/secrets/identity_repair_manager_dsn
      - source: accounting_manager_dsn
        target: /run/secrets/accounting_manager_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs
        target: /app/logs
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/strategies.d
        target: /app/strategies.d
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: nui/manager/Dockerfile
      args:
        NTV3_BUILD_BRANCH: unknown
        NTV3_BUILD_COMMIT: unknown
        NTV3_BUILD_DATE: unknown
        NTV3_BUILD_SOURCE: local
    depends_on:
      postgres:
        condition: service_healthy
        required: true
      redis:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - curl
        - -sf
        - http://localhost:8095/api/v1/healthz
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 30s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 8095
        published: "8095"
        protocol: tcp
  ns4dca-ctl:
    deploy:
      resources:
        limits:
          cpus: 1.5
          memory: "2147483648"
    restart: unless-stopped
    container_name: nt-v3-ns4dca-ctl
    cap_drop:
      - ALL
    command:
      - python
      - /app/strategies/run.py
      - --demo
      - --config
      - /app/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml
    environment:
      CAPITAL_RESERVATION_MODE: 'off'
      INSTRUMENT_PROVIDER_URL: https://nt-v3-instrument-provider:8765
      NAUTILUS_UI_STRATEGY_ID: ns4dca_ctl_binance_nt
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_marketdata_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_strategy_dsn
      PYTHONDONTWRITEBYTECODE: "1"
      PYTHONPATH: /app
      PYTHONUNBUFFERED: "1"
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
      SIDECAR_CA_BUNDLE: /secrets/sidecar/sidecar_ca.crt
      SIDECAR_CLIENT_CERT: /secrets/sidecar/sidecar_client.crt
      SIDECAR_CLIENT_KEY: /secrets/sidecar/sidecar_client.key
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
      TRADING_OPS_DSN_FILE: /run/secrets/pg_strategy_dsn
    image: nt-v3-nautilus-runner:latest
    labels:
      nautilus.engine: nautilus_trader
      nautilus.monitor: "true"
      nautilus.strategy_id: ns4dca_ctl_binance_nt
      nautilus.venue: BINANCE
    logging:
      driver: json-file
      options:
        max-file: "5"
        max-size: 20m
    networks:
      nautilus-net: null
      strategy-net: null
    read_only: true
    secrets:
      - source: binance_demo_api_key
        target: binance_api_key
      - source: binance_demo_api_secret
        target: binance_api_secret
      - source: pg_strategy_dsn
        target: /run/secrets/pg_strategy_dsn
      - source: pg_marketdata_dsn
        target: /run/secrets/pg_marketdata_dsn
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=64m
      - /app/nui_db:size=16m
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration
        target: /app/strategies
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/nui/sdk
        target: /app/sdk
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/ns4dca-ctl
        target: /app/logs
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_ca.crt
        target: /secrets/sidecar/sidecar_ca.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_client.crt
        target: /secrets/sidecar/sidecar_client.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_client.key
        target: /secrets/sidecar/sidecar_client.key
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops
        target: /app/ops
        read_only: true
        bind: {}
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python3 -c "import time,pathlib; f=pathlib.Path('/tmp/ns4dca_ctl_nt_health');
          assert f.exists() and (time.time()-float(f.read_text().strip()))<7200"
      timeout: 10s
      interval: 15m0s
      retries: 3
      start_period: 15m0s
  postgres:
    restart: unless-stopped
    container_name: nt-v3-postgres
    command:
      - postgres
      - -c
      - wal_level=replica
      - -c
      - max_wal_senders=3
    environment:
      PGDATA: /var/lib/postgresql/data/pgdata
      POSTGRES_DB: nt_trading
      POSTGRES_PASSWORD_FILE: /run/secrets/pg_password
      POSTGRES_USER: nt_trading_ops
    image: nt-v3-postgres:16-pgbr
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    secrets:
      - source: pg_password
        target: /run/secrets/pg_password
    shm_size: "268435456"
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/postgres
        target: /var/lib/postgresql/data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /docker-entrypoint-initdb.d
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-repo
        target: /var/lib/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-spool
        target: /var/spool/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/pgbackrest
        target: /var/log/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/pgbackrest.conf
        target: /etc/pgbackrest/pgbackrest.conf
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD-SHELL
        - pg_isready -U nt_trading_ops -d nt_trading
      timeout: 5s
      interval: 10s
      retries: 5
      start_period: 20s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 5432
        published: "5433"
        protocol: tcp
  redis:
    deploy:
      resources:
        limits:
          cpus: 1
          memory: "1342177280"
    restart: unless-stopped
    container_name: nt-v3-redis
    cap_drop:
      - ALL
    command:
      - redis-server
      - --appendonly
      - 'yes'
      - --appendfsync
      - everysec
      - --aof-load-truncated
      - 'yes'
      - --aof-rewrite-incremental-fsync
      - 'yes'
      - --aof-use-rdb-preamble
      - 'yes'
      - --maxmemory
      - 2gb
      - --maxmemory-policy
      - noeviction
      - --save
      - ""
    entrypoint:
      - /usr/local/bin/nt-v3-redis-safe-start
    environment:
      REDIS_AOF_AUTO_REPAIR_MAX_BYTES: "1048576"
      REDIS_AOF_FAILURE_MODE: hold
    image: redis:7-alpine@sha256:7aec734b2bb298a1d769fd8729f13b8514a41bf90fcdd1f38ec52267fbaa8ee6
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    security_opt:
      - no-new-privileges:true
    stop_grace_period: 1m0s
    user: 1000:1000
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/redis
        target: /data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/redis/redis-safe-start.sh
        target: /usr/local/bin/nt-v3-redis-safe-start
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD
        - redis-cli
        - ping
      timeout: 3s
      interval: 10s
      retries: 5
      start_period: 5s
  spot-accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-spot-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-spot-usdt
      ACCOUNTING_POOL_KIND: spot
      ACCOUNTING_SPOT_MARKETS: BTCUSDT:BTC:USDT
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  telegram-relay:
    restart: unless-stopped
    container_name: nt-v3-telegram-relay
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_MODE: 'off'
      CAPITAL_RESERVATION_MODE: 'off'
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_reader_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_relay_dsn
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      TELEGRAM_BOT_TOKEN_FILE: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_CHAT_ID_WRITE_PATH: /relay_state/telegram_chat_id.secret
      TRADING_OPS_DSN_FILE: /run/secrets/pg_relay_dsn
    image: nt-v3-telegram-relay:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "268435456"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_relay_dsn
        target: /run/secrets/pg_relay_dsn
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/relay_state
        target: /relay_state
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/telegram-relay/Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
networks:
  backup-net:
    name: nt-v3-backup-net
    driver: bridge
    internal: true
  nautilus-net:
    name: nt-v3-nautilus-net
    driver: bridge
  strategy-net:
    name: strategy-net
    external: true
secrets:
  accounting_binance_api_key:
    name: nt-v3_accounting_binance_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_key.secret
  accounting_binance_api_secret:
    name: nt-v3_accounting_binance_api_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_secret.secret
  accounting_dsn:
    name: nt-v3_accounting_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_dsn.secret
  accounting_manager_dsn:
    name: nt-v3_accounting_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_manager_dsn.secret
  binance_demo_api_key:
    name: nt-v3_binance_demo_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_key.secret
  binance_demo_api_secret:
    name: nt-v3_binance_demo_api_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_secret.secret
  cg_api_key:
    name: nt-v3_cg_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cg_api_key.secret
  cmc_api_key:
    name: nt-v3_cmc_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cmc_api_key.secret
  identity_repair_manager_dsn:
    name: nt-v3_identity_repair_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/identity_repair_manager_dsn.secret
  nautilus_ui_password:
    name: nt-v3_nautilus_ui_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
  nautilus_ui_secret:
    name: nt-v3_nautilus_ui_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_secret.secret
  pg_dsn:
    name: nt-v3_pg_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_dsn.secret
  pg_marketdata_dsn:
    name: nt-v3_pg_marketdata_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_marketdata_dsn.secret
  pg_password:
    name: nt-v3_pg_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_password.secret
  pg_reader_dsn:
    name: nt-v3_pg_reader_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_reader_dsn.secret
  pg_relay_dsn:
    name: nt-v3_pg_relay_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_relay_dsn.secret
  pg_strategy_dsn:
    name: nt-v3_pg_strategy_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_strategy_dsn.secret
  telegram_bot_token:
    name: nt-v3_telegram_bot_token
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_bot_token.secret
  telegram_chat_id:
    name: nt-v3_telegram_chat_id
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_chat_id.secret
  trading_ops_dsn:
    name: nt-v3_trading_ops_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/trading_ops_dsn.secret

== phase4-compose-runner-template ==
  env STRATEGIES_DIR=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration docker compose -f docker-compose.yml -f strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example config 
name: nt-v3
services:
  REPLACE_ME_strategy_name:
    deploy:
      resources:
        limits:
          cpus: 1.5
          memory: "2147483648"
    restart: unless-stopped
    container_name: nt-v3-REPLACE_ME_strategy_name
    cap_drop:
      - ALL
    command:
      - python
      - /app/strategies/run.py
      - --demo
      - --config
      - /app/strategies/REPLACE_ME/path/to/your_strategy_config.yaml
    environment:
      CAPITAL_RESERVATION_MODE: 'off'
      INSTRUMENT_PROVIDER_URL: https://nt-v3-instrument-provider:8765
      NAUTILUS_UI_STRATEGY_ID: REPLACE_ME_strategy_id
      POSTGRES_DSN_FILE: /run/secrets/pg_dsn
      PYTHONDONTWRITEBYTECODE: "1"
      PYTHONPATH: /app
      PYTHONUNBUFFERED: "1"
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
      SIDECAR_CA_BUNDLE: /secrets/sidecar/sidecar_ca.crt
      SIDECAR_CLIENT_CERT: /secrets/sidecar/sidecar_client.crt
      SIDECAR_CLIENT_KEY: /secrets/sidecar/sidecar_client.key
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
      TRADING_OPS_DSN_FILE: /run/secrets/trading_ops_dsn
    image: nt-v3-nautilus-runner:latest
    labels:
      nautilus.engine: nautilus_trader
      nautilus.monitor: "true"
      nautilus.strategy_id: REPLACE_ME_strategy_id
      nautilus.venue: BINANCE
    logging:
      driver: json-file
      options:
        max-file: "5"
        max-size: 20m
    networks:
      nautilus-net: null
      strategy-net: null
    read_only: true
    secrets:
      - source: binance_demo_api_key
        target: binance_api_key
      - source: binance_demo_api_secret
        target: binance_api_secret
      - source: pg_dsn
        target: pg_strategy_dsn
      - source: pg_dsn
        target: /run/secrets/pg_dsn
      - source: trading_ops_dsn
        target: /run/secrets/trading_ops_dsn
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=64m
      - /app/nui_db:size=16m
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration
        target: /app/strategies
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/nui/sdk
        target: /app/sdk
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/REPLACE_ME_strategy_name
        target: /app/logs
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_ca.crt
        target: /secrets/sidecar/sidecar_ca.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_client.crt
        target: /secrets/sidecar/sidecar_client.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_client.key
        target: /secrets/sidecar/sidecar_client.key
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops
        target: /app/ops
        read_only: true
        bind: {}
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python3 -c "import time,pathlib; f=pathlib.Path('/tmp/REPLACE_ME_strategy_id_health');
          assert f.exists() and (time.time()-float(f.read_text().strip()))<7200"
      timeout: 10s
      interval: 15m0s
      retries: 3
      start_period: 15m0s
  accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-futures-usdt
      ACCOUNTING_POOL_KIND: futures
      ACCOUNTING_SPOT_MARKETS: ""
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  backup-scheduler:
    restart: unless-stopped
    container_name: nt-v3-backup-scheduler
    environment:
      DISK_WATCH_MOUNT: /opt/nt-v3
      DOCKER_HOST: tcp://nt-v3-backup-socket-proxy:2375
      TZ: UTC
    image: nt-v3-backup-scheduler:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      backup-net: null
      nautilus-net: null
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/crontab
        target: /opt/nt-v3/postgres/scheduler/crontab
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler/logrotate.conf
        target: /etc/logrotate.conf
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/scripts
        target: /opt/nt-v3/scripts
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
        target: /opt/nt-v3/secrets/nautilus_ui_password.secret
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/.pgpass.cold-archive
        target: /opt/nt-v3/secrets/.pgpass.cold-archive
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /opt/nt-v3/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/backups
        target: /opt/nt-v3/logs/backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /opt/nt-v3/postgres/init
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/cold-archive
        target: /opt/nt-v3/cold-archive
        bind: {}
    working_dir: /opt/nt-v3
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/scheduler
      dockerfile: Dockerfile
    depends_on:
      backup-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - find /tmp/crond.alive -mmin -10 | grep -q . || { echo 'stale crond heartbeat';
          kill -TERM 1; exit 1; }
      timeout: 5s
      interval: 1m0s
      retries: 3
      start_period: 5m0s
  backup-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-backup-socket-proxy
    environment:
      ALLOW_RESTARTS: "0"
      ALLOW_START: "0"
      ALLOW_STOP: "0"
      AUTH: "0"
      BUILD: "0"
      COMMIT: "0"
      CONFIGS: "0"
      CONTAINERS: "1"
      DISTRIBUTION: "0"
      EVENTS: "1"
      EXEC: "1"
      IMAGES: "0"
      INFO: "0"
      LOG_LEVEL: warning
      NETWORKS: "0"
      NODES: "0"
      PING: "1"
      PLUGINS: "0"
      POST: "1"
      SECRETS: "0"
      SERVICES: "0"
      SESSION: "0"
      SWARM: "0"
      SYSTEM: "0"
      TASKS: "0"
      VERSION: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      backup-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  binance-data-updater:
    restart: unless-stopped
    container_name: nt-v3-binance-data-updater
    cap_drop:
      - ALL
    environment:
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_marketdata_dsn
    image: nt-v3-binance-data-updater:latest
    logging:
      driver: json-file
      options:
        max-file: "5"
        max-size: 20m
    mem_limit: "1073741824"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: pg_marketdata_dsn
        target: /run/secrets/pg_marketdata_dsn
      - source: cmc_api_key
        target: /run/secrets/cmc_api_key
      - source: cg_api_key
        target: /run/secrets/cg_api_key
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=20m,mode=1777
      - /app/data:size=32m,mode=0755
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/binance-data-updater
        target: /app/logs
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/binance-data-updater
      dockerfile: Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
  docker-socket-proxy:
    restart: unless-stopped
    container_name: nt-v3-docker-socket-proxy
    environment:
      ALLOW_RESTARTS: "1"
      ALLOW_START: "1"
      ALLOW_STOP: "1"
      BUILD: "0"
      COMMIT: "0"
      CONTAINERS: "1"
      EVENTS: "1"
      EXEC: "0"
      IMAGES: "0"
      INFO: "1"
      NETWORKS: "0"
      POST: "1"
      SWARM: "0"
      VOLUMES: "0"
    image: tecnativa/docker-socket-proxy:0.3@sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2
    logging:
      driver: json-file
      options:
        max-file: "2"
        max-size: 5m
    mem_limit: "67108864"
    networks:
      nautilus-net: null
    tmpfs:
      - /run
    volumes:
      - type: bind
        source: /var/run/docker.sock
        target: /var/run/docker.sock
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD-SHELL
        - wget -q --spider http://localhost:2375/_ping || exit 1
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 10s
  health-monitor:
    restart: unless-stopped
    container_name: nt-v3-health-monitor
    cap_drop:
      - ALL
    environment:
      CHECK_INTERVAL_SECS: "30"
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      HEALTH_MONITOR_CONTAINERS: nt-v3-postgres,nt-v3-manager,nt-v3-accounting-coordinator,nt-v3-spot-accounting-coordinator,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-backup-scheduler
      POSTGRES_DSN_FILE: /run/secrets/pg_reader_dsn
      REDIS_MEM_CRIT_BYTES: "1932735283"
      REDIS_MEM_WARN_BYTES: "1610612736"
      TELEGRAM_BOT_TOKEN: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID: /run/secrets/telegram_chat_id
    image: nt-v3-health-monitor:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/health-monitor
      dockerfile: Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      manager:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python3 -c "import time,pathlib; f=pathlib.Path('/tmp/health_monitor_alive');
          assert f.exists() and (time.time()-float(f.read_text().strip()))<90" ||
          exit 1
      timeout: 10s
      interval: 1m0s
      retries: 3
      start_period: 30s
  instrument-provider:
    restart: unless-stopped
    container_name: nt-v3-instrument-provider
    environment:
      BINANCE_API_BASE: https://demo-fapi.binance.com
      BINANCE_SPOT_API_BASE: https://api.binance.com
      HTTP_TIMEOUT_S: "10"
      REFRESH_INTERVAL_S: "3600"
      SIDECAR_HEALTHCHECK_URL: https://instrument-provider:8765/health
      SIDECAR_SSL_CA_CERTS: /secrets/sidecar/sidecar_ca.crt
      SIDECAR_SSL_CERTFILE: /secrets/sidecar/sidecar_server.crt
      SIDECAR_SSL_KEYFILE: /secrets/sidecar/sidecar_server.key
    image: nt-v3-instrument-provider:latest
    labels:
      nautilus.component: instrument-provider
      nautilus.role: sidecar
    networks:
      nautilus-net: null
    read_only: true
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_ca.crt
        target: /secrets/sidecar/sidecar_ca.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.crt
        target: /secrets/sidecar/sidecar_server.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_server.key
        target: /secrets/sidecar/sidecar_server.key
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.crt
        target: /secrets/sidecar/sidecar_healthcheck.crt
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/sidecar/sidecar_healthcheck.key
        target: /secrets/sidecar/sidecar_healthcheck.key
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/instrument_provider
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD
        - python
        - /app/healthcheck.py
      timeout: 10s
      interval: 30s
      retries: 3
      start_period: 10s
  manager:
    restart: unless-stopped
    container_name: nt-v3-manager
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MANAGER_DSN_FILE: /run/secrets/accounting_manager_dsn
      ACCOUNTING_MODE: 'off'
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      IDENTITY_REPAIR_MANAGER_DSN_FILE: /run/secrets/identity_repair_manager_dsn
      NAUTILUS_UI_HOST: 0.0.0.0
      NAUTILUS_UI_PASSWORD_FILE: /run/secrets/nautilus_ui_password
      NAUTILUS_UI_PORT: "8095"
      NAUTILUS_UI_SECRET_FILE: /run/secrets/nautilus_ui_secret
      NAUTILUS_UI_UPNL_SSE_HZ: "1"
      NAUTILUS_UI_UPNL_STREAM_ENABLED: "true"
      ORDER_RECONCILE_ACCOUNT_TYPE: futures
      ORDER_RECONCILE_CANCEL_ENABLED: "true"
      ORDER_RECONCILE_INTERVAL_SECS: "300"
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_dsn
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
      REDIS_REVOKE_DB: "1"
      RISK_TIMEZONE: ""
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_TOKEN_FILE: /run/secrets/telegram_bot_token
      TRADING_OPS_DSN_FILE: /run/secrets/trading_ops_dsn
    image: nt-v3-manager:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "536870912"
    networks:
      nautilus-net: null
      strategy-net: null
    read_only: true
    secrets:
      - source: nautilus_ui_password
        target: /run/secrets/nautilus_ui_password
      - source: nautilus_ui_secret
        target: /run/secrets/nautilus_ui_secret
      - source: pg_dsn
        target: /run/secrets/pg_dsn
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: trading_ops_dsn
        target: /run/secrets/trading_ops_dsn
      - source: identity_repair_manager_dsn
        target: /run/secrets/identity_repair_manager_dsn
      - source: accounting_manager_dsn
        target: /run/secrets/accounting_manager_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/backups
        target: /backups
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs
        target: /app/logs
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/strategies.d
        target: /app/strategies.d
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: nui/manager/Dockerfile
      args:
        NTV3_BUILD_BRANCH: unknown
        NTV3_BUILD_COMMIT: unknown
        NTV3_BUILD_DATE: unknown
        NTV3_BUILD_SOURCE: local
    depends_on:
      postgres:
        condition: service_healthy
        required: true
      redis:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - curl
        - -sf
        - http://localhost:8095/api/v1/healthz
      timeout: 5s
      interval: 30s
      retries: 3
      start_period: 30s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 8095
        published: "8095"
        protocol: tcp
  postgres:
    restart: unless-stopped
    container_name: nt-v3-postgres
    command:
      - postgres
      - -c
      - wal_level=replica
      - -c
      - max_wal_senders=3
    environment:
      PGDATA: /var/lib/postgresql/data/pgdata
      POSTGRES_DB: nt_trading
      POSTGRES_PASSWORD_FILE: /run/secrets/pg_password
      POSTGRES_USER: nt_trading_ops
    image: nt-v3-postgres:16-pgbr
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    secrets:
      - source: pg_password
        target: /run/secrets/pg_password
    shm_size: "268435456"
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/postgres
        target: /var/lib/postgresql/data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/init
        target: /docker-entrypoint-initdb.d
        read_only: true
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-repo
        target: /var/lib/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/pgbackrest-spool
        target: /var/spool/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/logs/pgbackrest
        target: /var/log/pgbackrest
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres/pgbackrest.conf
        target: /etc/pgbackrest/pgbackrest.conf
        read_only: true
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/postgres
      dockerfile: Dockerfile
    healthcheck:
      test:
        - CMD-SHELL
        - pg_isready -U nt_trading_ops -d nt_trading
      timeout: 5s
      interval: 10s
      retries: 5
      start_period: 20s
    ports:
      - mode: ingress
        host_ip: 127.0.0.1
        target: 5432
        published: "5433"
        protocol: tcp
  redis:
    deploy:
      resources:
        limits:
          cpus: 1
          memory: "1342177280"
    restart: unless-stopped
    container_name: nt-v3-redis
    cap_drop:
      - ALL
    command:
      - redis-server
      - --appendonly
      - 'yes'
      - --appendfsync
      - everysec
      - --aof-load-truncated
      - 'yes'
      - --aof-rewrite-incremental-fsync
      - 'yes'
      - --aof-use-rdb-preamble
      - 'yes'
      - --maxmemory
      - 2gb
      - --maxmemory-policy
      - noeviction
      - --save
      - ""
    entrypoint:
      - /usr/local/bin/nt-v3-redis-safe-start
    environment:
      REDIS_AOF_AUTO_REPAIR_MAX_BYTES: "1048576"
      REDIS_AOF_FAILURE_MODE: hold
    image: redis:7-alpine@sha256:7aec734b2bb298a1d769fd8729f13b8514a41bf90fcdd1f38ec52267fbaa8ee6
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    networks:
      nautilus-net: null
    security_opt:
      - no-new-privileges:true
    stop_grace_period: 1m0s
    user: 1000:1000
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/data/redis
        target: /data
        bind: {}
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/redis/redis-safe-start.sh
        target: /usr/local/bin/nt-v3-redis-safe-start
        read_only: true
        bind: {}
    healthcheck:
      test:
        - CMD
        - redis-cli
        - ping
      timeout: 3s
      interval: 10s
      retries: 5
      start_period: 5s
  spot-accounting-coordinator:
    restart: unless-stopped
    container_name: nt-v3-spot-accounting-coordinator
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_ACCOUNT_NAMESPACE: ""
      ACCOUNTING_BINANCE_MODE: demo
      ACCOUNTING_DSN_FILE: /run/secrets/accounting_dsn
      ACCOUNTING_LEDGER_MODE: shadow
      ACCOUNTING_MODE: 'off'
      ACCOUNTING_POOL_KEY: binance-spot-usdt
      ACCOUNTING_POOL_KIND: spot
      ACCOUNTING_SPOT_MARKETS: BTCUSDT:BTC:USDT
      BINANCE_FAPI_BASE_URL: https://demo-fapi.binance.com
      BINANCE_SPOT_BASE_URL: https://demo-api.binance.com
      CAPITAL_RESERVATION_MODE: 'off'
      LOG_LEVEL: INFO
      NTV3_BUILD_REVISION: unknown
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      STRATEGY_MODE: demo
    image: nt-v3-accounting-coordinator:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "134217728"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: accounting_dsn
        target: /run/secrets/accounting_dsn
      - source: accounting_binance_api_key
        target: binance_api_key
      - source: accounting_binance_api_secret
        target: binance_api_secret
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=16m,mode=1777
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/accounting-coordinator/Dockerfile
    depends_on:
      postgres:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD
        - python
        - /app/main.py
        - --healthcheck
      timeout: 5s
      interval: 10s
      retries: 3
      start_period: 15s
  telegram-relay:
    restart: unless-stopped
    container_name: nt-v3-telegram-relay
    cap_drop:
      - ALL
    environment:
      ACCOUNTING_MODE: 'off'
      CAPITAL_RESERVATION_MODE: 'off'
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_reader_dsn
      POSTGRES_DSN_FILE: /run/secrets/pg_relay_dsn
      RISK_TIMEZONE: UTC
      STRATEGY_ACCOUNTING_MODE: 'off'
      TELEGRAM_BOT_TOKEN_FILE: /run/secrets/telegram_bot_token
      TELEGRAM_CHAT_ID_FILE: /run/secrets/telegram_chat_id
      TELEGRAM_CHAT_ID_WRITE_PATH: /relay_state/telegram_chat_id.secret
      TRADING_OPS_DSN_FILE: /run/secrets/pg_relay_dsn
    image: nt-v3-telegram-relay:latest
    logging:
      driver: json-file
      options:
        max-file: "3"
        max-size: 10m
    mem_limit: "268435456"
    networks:
      nautilus-net: null
    read_only: true
    secrets:
      - source: telegram_bot_token
        target: /run/secrets/telegram_bot_token
      - source: telegram_chat_id
        target: /run/secrets/telegram_chat_id
      - source: pg_relay_dsn
        target: /run/secrets/pg_relay_dsn
      - source: pg_reader_dsn
        target: /run/secrets/pg_reader_dsn
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:size=32m,mode=1777
    volumes:
      - type: bind
        source: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/relay_state
        target: /relay_state
        bind: {}
    build:
      context: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration
      dockerfile: ops/telegram-relay/Dockerfile
    depends_on:
      docker-socket-proxy:
        condition: service_healthy
        required: true
      postgres:
        condition: service_healthy
        required: true
networks:
  backup-net:
    name: nt-v3-backup-net
    driver: bridge
    internal: true
  nautilus-net:
    name: nt-v3-nautilus-net
    driver: bridge
  strategy-net:
    name: strategy-net
    external: true
secrets:
  accounting_binance_api_key:
    name: nt-v3_accounting_binance_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_key.secret
  accounting_binance_api_secret:
    name: nt-v3_accounting_binance_api_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_secret.secret
  accounting_dsn:
    name: nt-v3_accounting_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_dsn.secret
  accounting_manager_dsn:
    name: nt-v3_accounting_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/accounting_manager_dsn.secret
  binance_demo_api_key:
    name: nt-v3_binance_demo_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_key.secret
  binance_demo_api_secret:
    name: nt-v3_binance_demo_api_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/binance_demo_api_secret.secret
  cg_api_key:
    name: nt-v3_cg_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cg_api_key.secret
  cmc_api_key:
    name: nt-v3_cmc_api_key
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/cmc_api_key.secret
  identity_repair_manager_dsn:
    name: nt-v3_identity_repair_manager_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/identity_repair_manager_dsn.secret
  nautilus_ui_password:
    name: nt-v3_nautilus_ui_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_password.secret
  nautilus_ui_secret:
    name: nt-v3_nautilus_ui_secret
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/nautilus_ui_secret.secret
  pg_dsn:
    name: nt-v3_pg_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_dsn.secret
  pg_marketdata_dsn:
    name: nt-v3_pg_marketdata_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_marketdata_dsn.secret
  pg_password:
    name: nt-v3_pg_password
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_password.secret
  pg_reader_dsn:
    name: nt-v3_pg_reader_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_reader_dsn.secret
  pg_relay_dsn:
    name: nt-v3_pg_relay_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/pg_relay_dsn.secret
  telegram_bot_token:
    name: nt-v3_telegram_bot_token
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_bot_token.secret
  telegram_chat_id:
    name: nt-v3_telegram_chat_id
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/telegram_chat_id.secret
  trading_ops_dsn:
    name: nt-v3_trading_ops_dsn
    file: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/secrets/trading_ops_dsn.secret

== phase4-reuse-do-not-create ==
  python3 -m pytest -q tests/accounting/test_release_lane.py::test_phase4_reuses_existing_capabilities_without_parallel_owners 
.                                                                        [100%]
1 passed in 5.93s

== phase4-fixed-capital-reservations ==
  python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py tests/accounting/test_capital_transfers_atomic.py tests/accounting/test_reservation_concurrency_pg.py tests/accounting/test_capital_adjustment_api.py tests/test_p1_05_role_separation_grants.py 
........................................................................ [ 44%]
........................................................................ [ 88%]
...................                                                      [100%]
163 passed in 393.71s (0:06:33)

== phase4-task43-sdk ==
  python3 -m pytest -q tests/accounting/test_strategy_accounting_client.py 
........................................................................ [ 42%]
........................................................................ [ 85%]
........................                                                 [100%]
168 passed in 0.28s

== phase4-task45-manager-backend ==
  python3 -m pytest -q tests/accounting/test_capital_adjustment_api.py tests/accounting/test_strategy_wallet_api.py tests/test_capital_summary_core_projection.py tests/test_sdk_settings.py tests/test_p1_05_role_separation_grants.py 
........................................................................ [ 53%]
...............................................................          [100%]
=============================== warnings summary ===============================
tests/accounting/test_strategy_wallet_api.py::test_daily_summary_marks_cross_pool_strategy_unavailable
  /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/ops/telegram-relay/daily_summary.py:47: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
135 passed, 1 warning in 0.78s

== phase4-task45-frontend-build ==
  npm --prefix nui/manager/static/v3 run build 

> nautilus-ui-v3@3.0.0 build
> babel components --out-dir dist --presets=@babel/preset-react --source-maps=false --retain-lines

Successfully compiled 2 files with Babel (614ms).

== phase4-task45-frontend-contract ==
  python3 -m pytest -q tests/test_frontend_build.py tests/test_capital_summary_core_projection.py tests/test_sdk_settings.py 
..........s............................................................. [ 62%]
............................................                             [100%]
115 passed, 1 skipped in 0.52s

== phase4-task45-ui ==
  npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_strategy_wallets_manager.spec.js 
Error: Cannot find module '@playwright/test'
Require stack:
- /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/tests/ui/accounting_strategy_wallets_manager.spec.js
- /home/neelesh/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/lib/common/index.js
- /home/neelesh/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/lib/program.js
- /home/neelesh/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/cli.js

   at accounting_strategy_wallets_manager.spec.js:1

> 1 | const { test, expect } = require("@playwright/test");
    |                          ^
  2 | const { spawn, spawnSync } = require("child_process");
  3 | const crypto = require("crypto");
  4 | const fs = require("fs");
    at Object.<anonymous> (/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/tests/ui/accounting_strategy_wallets_manager.spec.js:1:26)

Error: No tests found.
Make sure that arguments are regular expressions matching test files.
You may need to escape symbols like "$" or "*" and quote the arguments.

```

- Result: `FAIL (exit 1)`
- Strategies tested commit: `not-exercised`
- Strategy section: `NOT EXERCISED (lane ended before section)`
- Wheel artifact: `not-participating`
- Wheel SHA-256: `not-participating`
- Build input tree SHA-256: `f30ad77d15bd9abc3099a2e515731b035b941350ac2dcbc1f82e09643fb13c9f`
- Build materials SHA-256: `not-participating`
- Image source label: `not-participating`
- Manager image: `not-participating`
- Manager image ID: `not-participating`
- Telegram relay image: `not-participating`
- Telegram relay image ID: `not-participating`
- Core release provenance: `not-participating`
- Image revision: `not-participating`
